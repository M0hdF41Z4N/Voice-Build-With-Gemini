"""Apache Fineract REST client: the only module that talks to Fineract.

Saathi calls run as the least-privilege saathi_officer user; only seed and reset use ADMIN.
"""
import logging
import time
from datetime import date

import httpx2

from backend import config

log = logging.getLogger(__name__)
API = f"{config.FINERACT_URL}/fineract-provider/api/v1"
OFFICER = (config.FINERACT_USER, config.FINERACT_PASSWORD)
ADMIN = ("mifos", config.FINERACT_ADMIN_PASSWORD)
PRODUCT_NAME = "Home Loan"
NOTE_PREFIX = "[Saathi] "
FILE_FIELDS = ("file_id", "employment", "credit_score", "net_monthly_income", "existing_emi", "requested_amount",
               "tenure_months", "property_value", "address_differs", "stage")


class FineractError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(f"Fineract {status}: {message}")
        self.status = status


async def request(method: str, path: str, *, auth: tuple = OFFICER, json: dict | None = None,
                  params: dict | None = None, timeout: float = 5) -> dict | list:
    start = time.monotonic()
    # shortcut: a client per call (no keep-alive), so it works across event loops; share one if latency matters
    async with httpx2.AsyncClient(timeout=timeout) as http:
        try:
            resp = await http.request(method, f"{API}{path}", json=json, params=params, auth=auth,
                                      headers={"Fineract-Platform-TenantId": config.FINERACT_TENANT})
        except httpx2.HTTPError as exc:
            raise FineractError(0, f"{type(exc).__name__} on {method} {path}") from exc
    elapsed = time.monotonic() - start
    if elapsed > 1:
        log.warning("slow Fineract call %s %s: %.2fs", method, path, elapsed)
    if resp.status_code >= 400:
        try:
            body = resp.json()
            errors = body.get("errors") or []
            message = "; ".join(e.get("defaultUserMessage", "") for e in errors) or body.get("defaultUserMessage", "")
        except ValueError:
            message = resp.text[:200]
        raise FineractError(resp.status_code, message or resp.reason_phrase)
    return resp.json() if resp.content else {}


def _date(value) -> str | None:
    """Fineract returns dates as [y, m, d]; keep ISO strings everywhere else."""
    if isinstance(value, list):
        return date(*value[:3]).isoformat()
    return value


def _client(c: dict) -> dict:
    mobile = c.get("mobileNo") or ""
    return {
        "client_id": c["id"],
        "file_id": c.get("externalId"),
        "name": c.get("displayName", ""),
        "first_name": c.get("firstname", ""),
        "dob": _date(c.get("dateOfBirth")),
        "mobile_last4": mobile[-4:],  # the full number never leaves this module (KYC-6)
    }


async def clients(auth: tuple = OFFICER) -> list[dict]:
    data = await request("GET", "/clients", auth=auth, params={"limit": 200})
    return [_client(c) for c in data.get("pageItems", [])]


async def find_clients(name: str) -> list[dict]:
    """Case-insensitive match on full or first name."""
    q = " ".join(name.lower().split())
    return [c for c in await clients() if q and q in (c["name"].lower(), c["first_name"].lower())]


async def get_file(client_id: int) -> dict:
    rows = await request("GET", f"/datatables/saathi_file/{client_id}")
    if not rows:
        raise FineractError(404, f"no saathi_file row for client {client_id}")
    file = {k: rows[0].get(k) for k in FILE_FIELDS}
    file["address_differs"] = file["address_differs"] in (True, "true")  # Fineract on Postgres returns "true"/"false"
    return file


async def get_documents(client_id: int) -> list[dict]:
    rows = await request("GET", f"/datatables/saathi_document/{client_id}")
    return [{"doc_type": r["doc_type"], "period": r.get("period"), "doc_date": _date(r.get("doc_date"))} for r in rows]


async def add_note(client_id: int, text: str) -> int:
    data = await request("POST", f"/clients/{client_id}/notes", json={"note": NOTE_PREFIX + text})
    return data["resourceId"]


async def notes(client_id: int, auth: tuple = OFFICER) -> list[dict]:
    return await request("GET", f"/clients/{client_id}/notes", auth=auth)


async def delete_note(client_id: int, note_id: int) -> None:
    await request("DELETE", f"/clients/{client_id}/notes/{note_id}", auth=ADMIN)


async def product_id(auth: tuple = OFFICER) -> int | None:
    products = await request("GET", "/loanproducts", auth=auth)
    return next((p["id"] for p in products if p["name"] == PRODUCT_NAME), None)


async def create_loan_application(client_id: int, amount: int, tenure_months: int, rate_pct: float, today: date) -> int:
    """Lands in Fineract as 'Submitted and pending approval'; saathi_officer has no approve permission."""
    pid = await product_id()
    if pid is None:
        raise FineractError(404, f"loan product {PRODUCT_NAME!r} missing: run scripts/seed.py")
    data = await request("POST", "/loans", json={
        "clientId": client_id, "productId": pid, "loanType": "individual",
        "principal": amount, "loanTermFrequency": tenure_months, "loanTermFrequencyType": 2,
        "numberOfRepayments": tenure_months, "repaymentEvery": 1, "repaymentFrequencyType": 2,
        "interestRatePerPeriod": rate_pct, "amortizationType": 1, "interestType": 0,
        "interestCalculationPeriodType": 1, "transactionProcessingStrategyCode": "mifos-standard-strategy",
        "submittedOnDate": today.isoformat(), "expectedDisbursementDate": today.isoformat(),
        "locale": "en", "dateFormat": "yyyy-MM-dd",
    })
    return data["loanId"]


async def pending_loans(client_id: int, auth: tuple = OFFICER) -> list[int]:
    data = await request("GET", f"/clients/{client_id}/accounts", auth=auth)
    return [a["id"] for a in data.get("loanAccounts", []) if a.get("status", {}).get("pendingApproval")]


async def delete_loan(loan_id: int) -> None:
    await request("DELETE", f"/loans/{loan_id}", auth=ADMIN)


async def update_stage(client_id: int, stage: str) -> None:
    await request("PUT", f"/datatables/saathi_file/{client_id}", json={"stage": stage})


async def reset_demo(customers: list[dict]) -> None:
    """Demo reset, as admin: drop Saathi's notes and pending applications, restore saathi_file from demo.json."""
    by_file = {c["file_id"]: c["client_id"] for c in await clients(auth=ADMIN)}
    for customer in customers:
        client_id = by_file[customer["file_id"]]
        for n in await notes(client_id, auth=ADMIN):
            if n.get("note", "").startswith(NOTE_PREFIX):
                await delete_note(client_id, n["id"])
        for loan_id in await pending_loans(client_id, auth=ADMIN):
            await delete_loan(loan_id)
        await request("PUT", f"/datatables/saathi_file/{client_id}", auth=ADMIN,
                      json={k: customer[k] for k in FILE_FIELDS if k != "file_id"})
