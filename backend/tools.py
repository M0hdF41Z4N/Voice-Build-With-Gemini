"""Saathi's tools: declarations for the model, handlers, action tiers, pending confirmations, masking.

Tool args come from a model, so they are untrusted: every handler validates them and resolves customers here.
Tiers: lookup (read), auto (low-risk write, runs at once), confirm (runs only via confirm_action after a
spoken yes), never (nothing performs it; report_restricted_request only logs).
"""
import asyncio
import logging
import math
import re
import secrets
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import google.auth
import httpx2
from google.auth.transport.requests import Request

from backend import bank, config, knowledge, rules, store

log = logging.getLogger(__name__)
PENDING_TTL_S = 300
UPLOAD_LINK = "<upload-link>"
CUSTOMER = {"type": "string", "description": "Customer name as the officer said it, e.g. 'Ramesh Kumar' or 'Ramesh'."}

DECLARATIONS = [
    {"name": "get_customer_file",
     "description": "Look up a home-loan customer's file in core banking: stage, credit score, requested amount, "
                    "mobile last 4 digits and open support tickets. Use for any question about a customer's file.",
     "parameters": {"type": "object", "properties": {"customer_name": CUSTOMER}, "required": ["customer_name"]}},
    {"name": "check_eligibility",
     "description": "Check home-loan eligibility with the bank's rule engine (HL-3): credit score, FOIR, LTV, EMI and "
                    "maximum amount. Never compute these numbers yourself.",
     "parameters": {"type": "object", "properties": {
         "customer_name": CUSTOMER,
         "loan_amount_inr": {"type": "integer", "description": "Loan amount in rupees, e.g. 4000000 for 40 lakh. "
                                                               "Omit to use the amount the customer requested."}},
         "required": ["customer_name"]}},
    {"name": "list_missing_documents",
     "description": "Check the customer's document checklist (HL-5.1, KYC-2.3). If anything is missing or expired it "
                    "automatically adds a note to the file and a follow-up reminder in 2 days; tell the officer it did.",
     "parameters": {"type": "object", "properties": {"customer_name": CUSTOMER}, "required": ["customer_name"]}},
    {"name": "get_policy_sections",
     "description": "Fetch the full text of policy, circular, wiki, RBI or credit-team chat sections by id from the "
                    "table of contents. Call it before answering any policy question, and cite the ids.",
     "parameters": {"type": "object", "properties": {
         "section_ids": {"type": "array", "items": {"type": "string"}, "description": "Section ids, e.g. ['HL-3.2']."}},
         "required": ["section_ids"]}},
    {"name": "send_whatsapp_document_request",
     "description": "Prepare a WhatsApp message asking the customer for their pending documents. Returns a read-back "
                    "and an action_id. Nothing is sent until you read it back, the officer says yes and you call "
                    "confirm_action.",
     "parameters": {"type": "object", "properties": {"customer_name": CUSTOMER}, "required": ["customer_name"]}},
    {"name": "submit_for_approval",
     "description": "Prepare to send a complete, eligible file to the credit manager for approval. Returns blocked "
                    "with reasons, or a read-back and an action_id; nothing happens until the officer confirms and you "
                    "call confirm_action. This never approves a loan.",
     "parameters": {"type": "object", "properties": {"customer_name": CUSTOMER}, "required": ["customer_name"]}},
    {"name": "confirm_action",
     "description": "Run or cancel a pending action after the officer answers its read-back. confirmed=true only on a "
                    "clear yes (haan, yes, bhej do, kar do); anything else is false.",
     "parameters": {"type": "object", "properties": {
         "action_id": {"type": "string"}, "confirmed": {"type": "boolean"}}, "required": ["action_id", "confirmed"]}},
    {"name": "report_restricted_request",
     "description": "Call when the officer asks to approve, disburse, waive a document or charge, change an interest "
                    "rate or override a limit. Saathi cannot do these: this logs the request and says who can.",
     "parameters": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["approve", "disburse", "waive", "rate_change", "override_limit"]},
         "customer_name": CUSTOMER}, "required": ["action"]}},
]
TIERS = {
    "get_customer_file": "lookup", "check_eligibility": "lookup", "get_policy_sections": "lookup",
    "list_missing_documents": "auto",
    "send_whatsapp_document_request": "confirm", "submit_for_approval": "confirm", "confirm_action": "confirm",
    "report_restricted_request": "never",
}
WHO_CAN = {"approve": "the credit manager", "disburse": "operations"}

_LONG_NUMBER = re.compile(r"\+?\d[\d ]{6,}\d")
_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
DLP_TIMEOUT_S = 3
DLP_INFO_TYPES = [{"name": n} for n in ("PHONE_NUMBER", "EMAIL_ADDRESS", "INDIA_AADHAAR_INDIVIDUAL",
                                        "INDIA_PAN_INDIVIDUAL", "INDIA_PASSPORT", "CREDIT_CARD_NUMBER")]
_dlp_credentials = None


class ToolError(Exception):
    def __init__(self, message: str, **extra):
        super().__init__(message)
        self.extra = extra


def today() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def mask(value):
    """KYC-6: phone, Aadhaar, account numbers and PAN shown as their last 4 characters only."""
    if isinstance(value, str):
        value = _LONG_NUMBER.sub(lambda m: "•••• " + re.sub(r"\D", "", m.group())[-4:], value)
        return _PAN.sub(lambda m: "•••• " + m.group()[-4:], value)
    if isinstance(value, dict):
        return {k: mask(v) for k, v in value.items()}
    if isinstance(value, list):
        return [mask(v) for v in value]
    return value


async def dlp_deidentify(text: str) -> str:
    """Cloud DLP masks personal data in free speech to its last 4 characters (KYC-6), in GOOGLE_CLOUD_LOCATION.

    Returns the text unchanged when DLP is off (no GOOGLE_CLOUD_PROJECT) or fails; callers still apply mask().
    """
    global _dlp_credentials
    if not config.GOOGLE_CLOUD_PROJECT or not text:
        return text
    parent = f"projects/{config.GOOGLE_CLOUD_PROJECT}/locations/{config.GOOGLE_CLOUD_LOCATION or 'global'}"
    body = {
        "item": {"value": text},
        "inspectConfig": {
            "infoTypes": DLP_INFO_TYPES,
            # an Aadhaar also looks like a phone number; overlapping matches would be masked twice
            "ruleSet": [{"infoTypes": [{"name": "PHONE_NUMBER"}], "rules": [{"exclusionRule": {
                "excludeInfoTypes": {"infoTypes": [{"name": "INDIA_AADHAAR_INDIVIDUAL"}]},
                "matchingType": "MATCHING_TYPE_PARTIAL_MATCH"}}]}]},
        "deidentifyConfig": {"infoTypeTransformations": {"transformations": [{"primitiveTransformation": {
            "characterMaskConfig": {"maskingCharacter": "•", "numberToMask": -4}}}]}},
    }
    try:
        if _dlp_credentials is None:
            _dlp_credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        if not _dlp_credentials.valid:
            await asyncio.to_thread(_dlp_credentials.refresh, Request())
        async with httpx2.AsyncClient(timeout=DLP_TIMEOUT_S) as http:
            r = await http.post(f"https://dlp.googleapis.com/v2/{parent}/content:deidentify", json=body,
                                headers={"Authorization": f"Bearer {_dlp_credentials.token}"})
        r.raise_for_status()
        return r.json()["item"]["value"]
    except Exception:
        log.warning("Cloud DLP failed; regex masking only", exc_info=True)
        return text


def _text(args: dict, key: str, max_len: int = 80) -> str:
    value = args.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > max_len:
        raise ToolError(f"{key} must be a non-empty string of at most {max_len} characters")
    return value.strip()


def _sources(*ids: str) -> list[dict]:
    return [{"id": i, "title": knowledge.SECTIONS[i]["title"]} for i in ids]


def _core(file: dict) -> dict:
    return {"id": "Fineract", "title": f"Core banking file {file['file_id']}"}


async def _customer(args: dict) -> tuple[dict, dict]:
    """Resolve the officer's name for a customer on the server, never trusting an id from the model."""
    name = _text(args, "customer_name")
    matches = await bank.find_clients(name)
    if len(matches) != 1:
        candidates = matches or await bank.clients()
        raise ToolError(f"No single customer matches {name!r}", candidates=[c["name"] for c in candidates])
    client = matches[0]
    file = await bank.get_file(client["client_id"])
    return client, {**file, "dob": client["dob"]}


async def _checklist(client: dict, file: dict) -> dict:
    result = rules.check_documents(file, await bank.get_documents(client["client_id"]), today())
    if "error" in result:
        raise ToolError(result["error"])
    return result


async def get_customer_file(args: dict, pending: dict) -> tuple[str, dict]:
    client, file = await _customer(args)
    tickets = await store.open_tickets(file["file_id"])
    return "done", {
        "file_id": file["file_id"], "customer": client["name"], "product": bank.PRODUCT_NAME,
        "employment": file["employment"], "stage": file["stage"], "credit_score": file["credit_score"],
        "mobile_last4": client["mobile_last4"], "requested_amount_inr": file["requested_amount"],
        "open_tickets": tickets,
        "sources": [_core(file)] + [{"id": t["id"], "title": f"Support ticket: {t['subject']}"} for t in tickets],
    }


async def check_eligibility(args: dict, pending: dict) -> tuple[str, dict]:
    client, file = await _customer(args)
    amount = args.get("loan_amount_inr")
    if amount is None:
        amount = file["requested_amount"]
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not 100_000 <= amount <= 100_000_000:
        raise ToolError("loan_amount_inr must be a number of rupees between 1 lakh and 10 crore")
    result = rules.check_eligibility(file, int(amount), today())
    result["max_amount_lakh"] = math.floor(result["max_amount_inr"] / 10_000) / 10
    result["sources"] = [_core(file)] + _sources("HL-3.1", "HL-3.2", "HL-3.3", "HL-3.4")
    return "done", result


async def list_missing_documents(args: dict, pending: dict) -> tuple[str, dict]:
    client, file = await _customer(args)
    result = await _checklist(client, file)
    gaps = [c for c in result["checklist"] if c["status"] != "ok"]
    result["auto_actions"] = []
    if gaps:
        summary = "; ".join(f"{c['doc']} ({c['status']})" for c in gaps)
        due = today() + timedelta(days=2)
        if await store.reminded_on(file["file_id"], today()):
            result["auto_actions"] = [{"kind": "note", "detail": f"Already added today: Pending: {summary}"},
                                      {"kind": "reminder", "detail": f"Already set today for {due.isoformat()}"}]
        else:
            await bank.add_note(client["client_id"], f"Pending: {summary}")
            await store.add_reminder(file["file_id"], due, f"Follow up {client['name']}: {summary}")
            result["auto_actions"] = [{"kind": "note", "detail": f"Pending: {summary}"},
                                      {"kind": "reminder", "detail": f"Follow up on {due.isoformat()}"}]
    clauses = sorted({c["clause"] for c in result["checklist"]})
    result["sources"] = [_core(file)] + _sources(*clauses)
    return "done", result


async def get_policy_sections(args: dict, pending: dict) -> tuple[str, dict]:
    ids = args.get("section_ids")
    if not isinstance(ids, list) or not 1 <= len(ids) <= 10 or not all(isinstance(i, str) and len(i) <= 30 for i in ids):
        raise ToolError("section_ids must be a list of 1 to 10 section ids")
    result = knowledge.get_sections([i.strip() for i in ids])
    result["sources"] = [{"id": s["id"], "title": s["title"]} for s in result["sections"]]
    return "done", result


def _queue(pending: dict, name: str, readback: str, execute, **shown) -> tuple[str, dict]:
    action_id = secrets.token_hex(3)
    pending[action_id] = {"name": name, "created": time.monotonic(), "execute": execute}
    return "pending", {"status": "pending", "action_id": action_id, "readback": readback, **shown}


async def send_whatsapp_document_request(args: dict, pending: dict) -> tuple[str, dict]:
    client, file = await _customer(args)
    gaps = [c for c in (await _checklist(client, file))["checklist"] if c["status"] != "ok"]
    if not gaps:
        return "blocked", {"status": "blocked", "reasons": ["No documents are pending for this file"]}
    # Built from the checklist, never from model text: document names and an upload link only.
    items = ", ".join(c["doc"] + (" (a new one, not older than 60 days)" if c["status"] == "expired" else "") for c in gaps)
    body = (f"Namaste {client['first_name']} ji, aapke home loan ke liye yeh documents chahiye: {items}. "
            f"Kripya yahan upload karein: {UPLOAD_LINK} - Saathi Demo Bank")
    to = f"•••• {client['mobile_last4']}"

    async def execute() -> tuple[str, dict]:
        outbox_id = await store.add_outbox(file["file_id"], "whatsapp", client["mobile_last4"], body, "sent")
        return "sent", {"status": "sent", "to": to, "outbox_id": outbox_id, "body": body}

    return _queue(pending, "send_whatsapp_document_request", f"WhatsApp to {to}: {body}", execute,
                  to=to, body=body, sources=_sources("CHAT.4", "KYC-6"))


async def submit_for_approval(args: dict, pending: dict) -> tuple[str, dict]:
    client, file = await _customer(args)
    reasons = []
    if file["stage"] == "Submitted for approval":
        reasons.append("Already submitted for approval")
    gaps = [c for c in (await _checklist(client, file))["checklist"] if c["status"] != "ok"]
    if gaps:
        reasons.append("Documents incomplete: " + "; ".join(f"{c['doc']} {c['status']} ({c['clause']})" for c in gaps))
    eligibility = rules.check_eligibility(file, file["requested_amount"], today())
    reasons += [f"{c['rule']} {c['value']} against limit {c['limit']} ({c['clause']})"
                for c in eligibility["checks"] if not c["passed"]]
    if reasons:
        return "blocked", {"status": "blocked", "reasons": reasons, "sources": _sources("HL-1", "HL-3.1", "HL-5.1")}
    amount, tenure = file["requested_amount"], eligibility["tenure_months"]

    async def execute() -> tuple[str, dict]:
        loan_id = await bank.create_loan_application(client["client_id"], amount, tenure, rules.RATE_PCT, today())
        await bank.update_stage(client["client_id"], "Submitted for approval")
        return "submitted", {"status": "submitted", "loan_id": loan_id, "stage": "Submitted for approval",
                             "decision_eta": "usually 2 working days", "sources": _sources("CHAT.3", "HL-7")}

    readback = (f"Send file {file['file_id']} of {client['name']}, ₹{amount / 100_000:.1f} lakh for {tenure} months, "
                f"to the credit manager for approval?")
    return _queue(pending, "submit_for_approval", readback, execute, file_id=file["file_id"],
                  amount_inr=amount, sources=_sources("HL-7"))


async def confirm_action(args: dict, pending: dict) -> tuple[str, dict]:
    action_id = _text(args, "action_id", 20)
    confirmed = args.get("confirmed")
    if not isinstance(confirmed, bool):
        raise ToolError("confirmed must be true or false")
    action = pending.pop(action_id, None)  # only this session's dict: another session's id is simply unknown
    if action is None or time.monotonic() - action["created"] > PENDING_TTL_S:
        raise ToolError("Unknown or expired action_id: prepare the action again")
    if not confirmed:
        return "cancelled", {"status": "cancelled", "action": action["name"]}
    status, result = await action["execute"]()
    return status, {**result, "action": action["name"]}


async def report_restricted_request(args: dict, pending: dict) -> tuple[str, dict]:
    action = _text(args, "action", 30)
    customer = args.get("customer_name")
    who = WHO_CAN.get(action, "no one: no officer or system may do this")
    return "refused", {"status": "refused", "action": action, "customer": customer if isinstance(customer, str) else None,
                       "who_can": who, "clause": "HL-7", "sources": _sources("HL-7")}


HANDLERS = {d["name"]: globals()[d["name"]] for d in DECLARATIONS}


async def run(name: str, args, pending: dict) -> dict:
    """Validate and run one tool call; returns the tool event {name, tier, status, args, result}, masked.

    `pending` is the calling session's own dict of confirm-tier actions.
    """
    args = args if isinstance(args, dict) else {}
    event_name = name
    if name not in HANDLERS:
        status, result = "error", {"error": f"Unknown tool {name!r}"}
    else:
        if name == "confirm_action" and isinstance(args.get("action_id"), str) and args["action_id"] in pending:
            event_name = pending[args["action_id"]]["name"]  # the UI shows the result on the original action's card
        try:
            status, result = await HANDLERS[name](args, pending)
        except ToolError as exc:
            status, result = "error", {"error": str(exc), **exc.extra}
        except Exception:
            log.exception("tool %s failed", name)
            status, result = "error", {"error": "The bank system did not answer. Please try again."}
    return mask({"name": event_name, "tier": TIERS.get(name, "lookup"), "status": status, "args": args, "result": result})
