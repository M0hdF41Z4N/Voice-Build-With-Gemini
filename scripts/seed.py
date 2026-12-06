"""Set up Fineract and the saathi DB for the demo. Safe to run again: it converges to the same state.

    python scripts/seed.py           set up product, datatables, users, demo clients, tickets
    python scripts/seed.py --reset   undo demo writes (notes, pending applications, stages, reminders, outbox)
"""
import asyncio
import json
import re
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import bank, config, store  # noqa: E402
from backend.bank import ADMIN, FineractError, request  # noqa: E402

DEMO = json.loads((Path(__file__).resolve().parent.parent / "data" / "demo.json").read_text())
SLOW = 60  # first-time admin calls (datatables, products) can take a while
DATES = {"locale": "en", "dateFormat": "yyyy-MM-dd"}
DATATABLES = [
    {"datatableName": "saathi_file", "apptableName": "m_client", "entitySubType": "PERSON", "multiRow": False, "columns": [
        {"name": "file_id", "type": "String", "length": 20, "mandatory": True},
        {"name": "employment", "type": "String", "length": 20, "mandatory": True},
        {"name": "credit_score", "type": "Number", "mandatory": True},
        {"name": "net_monthly_income", "type": "Number", "mandatory": True},
        {"name": "existing_emi", "type": "Number", "mandatory": True},
        {"name": "requested_amount", "type": "Number", "mandatory": True},
        {"name": "tenure_months", "type": "Number", "mandatory": True},
        {"name": "property_value", "type": "Number", "mandatory": True},
        {"name": "address_differs", "type": "Boolean", "mandatory": True},
        {"name": "stage", "type": "String", "length": 40, "mandatory": True},
    ]},
    {"datatableName": "saathi_document", "apptableName": "m_client", "entitySubType": "PERSON", "multiRow": True, "columns": [
        {"name": "doc_type", "type": "String", "length": 30, "mandatory": True},
        {"name": "period", "type": "String", "length": 20, "mandatory": False},
        {"name": "doc_date", "type": "Date", "mandatory": True},
    ]},
]
OFFICER_PERMISSIONS = [
    "READ_CLIENT", "READ_LOAN", "READ_LOANPRODUCT", "CREATE_LOAN", "READ_CLIENTNOTE", "CREATE_CLIENTNOTE",
    "READ_saathi_file", "UPDATE_saathi_file", "READ_saathi_document",
]
# Saathi never gets APPROVE_LOAN, DISBURSE_LOAN or any WAIVE_* permission (HL-7).
ROLES = {
    "Saathi Officer": OFFICER_PERMISSIONS,
    "Credit Manager": OFFICER_PERMISSIONS + ["APPROVE_LOAN", "REJECT_LOAN"],
}


def strong_password() -> str:
    """Fineract's policy: upper, lower, digit, symbol, no character twice in a row (squeezed out of the hex)."""
    return "Fx-" + re.sub(r"(.)\1+", r"\1", secrets.token_hex(12)) + "-7q"


async def wait_for_fineract() -> None:
    for _ in range(60):
        try:
            await request("GET", "/offices", auth=ADMIN)
            return
        except FineractError as exc:
            if exc.status:  # answering (401 before the first password change): it is up
                return
        print("waiting for Fineract…")
        await asyncio.sleep(5)
    sys.exit("Fineract did not come up")


async def ensure_admin_password() -> None:
    try:
        await request("GET", "/users", auth=ADMIN)
        return
    except FineractError as exc:
        if exc.status != 401:
            raise
    default = ("mifos", "password")  # Fineract's out-of-the-box admin
    users = await request("GET", "/users", auth=default)
    admin_id = next(u["id"] for u in users if u["username"] == "mifos")
    pw = config.FINERACT_ADMIN_PASSWORD
    await request("PUT", f"/users/{admin_id}", auth=default, json={"password": pw, "repeatPassword": pw})
    print("admin password set from FINERACT_ADMIN_PASSWORD")


async def ensure_product() -> None:
    await request("PUT", "/currencies", auth=ADMIN, json={"currencies": ["INR"]})
    if await bank.product_id(auth=ADMIN):
        return
    await request("POST", "/loanproducts", auth=ADMIN, timeout=SLOW, json={
        "name": bank.PRODUCT_NAME, "shortName": "HL", "description": "Retail home loan (policy HL v4.1)",
        "currencyCode": "INR", "digitsAfterDecimal": 0, "inMultiplesOf": 0,
        "principal": 4_000_000, "minPrincipal": 100_000, "maxPrincipal": 100_000_000,
        "numberOfRepayments": 240, "minNumberOfRepayments": 12, "maxNumberOfRepayments": 360,
        "repaymentEvery": 1, "repaymentFrequencyType": 2,
        "interestRatePerPeriod": 8.75, "interestRateFrequencyType": 3,
        "amortizationType": 1, "interestType": 0, "interestCalculationPeriodType": 1,
        "transactionProcessingStrategyCode": "mifos-standard-strategy", "accountingRule": 1,
        "daysInMonthType": 1, "daysInYearType": 1, "isInterestRecalculationEnabled": False,
        "loanScheduleType": "CUMULATIVE", "loanScheduleProcessingType": "HORIZONTAL", **DATES,
    })
    print("created loan product Home Loan at 8.75%")


async def ensure_datatables() -> None:
    existing = {d["registeredTableName"] for d in await request("GET", "/datatables", auth=ADMIN)}
    for table in DATATABLES:
        if table["datatableName"] not in existing:
            await request("POST", "/datatables", auth=ADMIN, json=table, timeout=SLOW)
            print(f"created datatable {table['datatableName']}")


async def ensure_roles() -> dict[str, int]:
    roles = {r["name"]: r["id"] for r in await request("GET", "/roles", auth=ADMIN)}
    for name, permissions in ROLES.items():
        if name not in roles:
            roles[name] = (await request("POST", "/roles", auth=ADMIN, json={"name": name, "description": name}))["resourceId"]
        await request("PUT", f"/roles/{roles[name]}/permissions", auth=ADMIN,
                      json={"permissions": {p: True for p in permissions}})
    return roles


async def ensure_users(roles: dict[str, int]) -> None:
    users = {u["username"]: u["id"] for u in await request("GET", "/users", auth=ADMIN)}
    for username, role, password in [
        (config.FINERACT_USER, "Saathi Officer", config.FINERACT_PASSWORD),
        # Nobody logs in as credit_manager in the demo; an admin can set its password when a human approves.
        ("credit_manager", "Credit Manager", strong_password()),
    ]:
        if username in users:
            if username == config.FINERACT_USER:  # keep it in step with .env
                await request("PUT", f"/users/{users[username]}", auth=ADMIN,
                              json={"password": password, "repeatPassword": password})
            continue
        first, _, last = username.partition("_")
        await request("POST", "/users", auth=ADMIN, json={
            "username": username, "firstname": first.title(), "lastname": last.title(),
            "email": f"{username}@example.invalid", "officeId": 1, "roles": [roles[role]],
            "sendPasswordToEmail": False, "password": password, "repeatPassword": password,
            "passwordNeverExpires": True,
        })
        print(f"created user {username}")


async def ensure_client(c: dict) -> None:
    existing = {x["file_id"]: x["client_id"] for x in await bank.clients(auth=ADMIN)}
    client_id = existing.get(c["file_id"])
    if client_id is None:
        client_id = (await request("POST", "/clients", auth=ADMIN, json={
            "officeId": 1, "legalFormId": 1, "firstname": c["first_name"], "lastname": c["last_name"],
            "externalId": c["file_id"], "mobileNo": c["mobile"], "dateOfBirth": c["dob"],
            "active": True, "activationDate": "2026-10-01", "submittedOnDate": "2026-10-01", **DATES,
        }))["clientId"]
        print(f"created client {c['first_name']} {c['last_name']}")
    file = {k: c[k] for k in bank.FILE_FIELDS}
    if await request("GET", f"/datatables/saathi_file/{client_id}", auth=ADMIN):
        await request("PUT", f"/datatables/saathi_file/{client_id}", auth=ADMIN, json=file)
    else:
        await request("POST", f"/datatables/saathi_file/{client_id}", auth=ADMIN, json=file)
    await request("DELETE", f"/datatables/saathi_document/{client_id}", auth=ADMIN)
    for doc in c["documents"]:
        await request("POST", f"/datatables/saathi_document/{client_id}", auth=ADMIN, json={**doc, **DATES})


async def seed() -> None:
    await wait_for_fineract()
    await ensure_admin_password()
    await ensure_product()
    await ensure_datatables()
    await ensure_users(await ensure_roles())
    for customer in DEMO["customers"]:
        await ensure_client(customer)
    await store.init_schema()
    await store.upsert_tickets(DEMO["tickets"])
    print("seeded: 3 synthetic clients, ticket T-1042")


async def reset() -> None:
    await bank.reset_demo(DEMO["customers"])
    await store.reset()
    print("reset: demo writes undone")


if __name__ == "__main__":
    asyncio.run(reset() if "--reset" in sys.argv[1:] else seed())
