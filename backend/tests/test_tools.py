"""Action gate and masking, with an in-memory core bank seeded from demo.json (no Fineract needed)."""
import asyncio
import json
from datetime import date
from pathlib import Path

import pytest

from backend import bank, store, tools
from backend.session import Session

DEMO = json.loads((Path(__file__).parents[2] / "data" / "demo.json").read_text())


class FakeCore:
    """Stand-in for the bank.py and store.py functions tools.py calls; records every write."""

    def __init__(self):
        self.clients_ = [{"client_id": i, "file_id": c["file_id"], "name": f"{c['first_name']} {c['last_name']}",
                          "first_name": c["first_name"], "dob": c["dob"], "mobile_last4": c["mobile"][-4:]}
                         for i, c in enumerate(DEMO["customers"], 1)]
        self.files = {i: {k: c[k] for k in bank.FILE_FIELDS} for i, c in enumerate(DEMO["customers"], 1)}
        self.docs = {i: c["documents"] for i, c in enumerate(DEMO["customers"], 1)}
        self.notes, self.reminders, self.outbox, self.loans = [], [], [], []

    async def clients(self):
        return self.clients_

    async def find_clients(self, name):
        q = name.lower()
        return [c for c in self.clients_ if q in (c["name"].lower(), c["first_name"].lower())]

    async def get_file(self, cid):
        return dict(self.files[cid])

    async def get_documents(self, cid):
        return self.docs[cid]

    async def add_note(self, cid, text):
        self.notes.append((cid, text))
        return len(self.notes)

    async def create_loan_application(self, cid, amount, tenure, rate, today):
        self.loans.append((cid, amount, tenure))
        return len(self.loans)

    async def update_stage(self, cid, stage):
        self.files[cid]["stage"] = stage

    async def open_tickets(self, file_id):
        return [{k: t[k] for k in ("id", "subject", "status", "opened_on")} for t in DEMO["tickets"] if t["file_id"] == file_id]

    async def reminded_on(self, file_id, day):
        return any(r[0] == file_id for r in self.reminders)

    async def add_reminder(self, file_id, due_on, text):
        self.reminders.append((file_id, due_on, text))
        return len(self.reminders)

    async def add_outbox(self, file_id, channel, to_last4, body, status):
        self.outbox.append({"file_id": file_id, "to_last4": to_last4, "body": body, "status": status})
        return len(self.outbox)


@pytest.fixture
def core(monkeypatch):
    fake = FakeCore()
    for name in ("clients", "find_clients", "get_file", "get_documents", "add_note", "create_loan_application", "update_stage"):
        monkeypatch.setattr(bank, name, getattr(fake, name))
    for name in ("open_tickets", "reminded_on", "add_reminder", "add_outbox"):
        monkeypatch.setattr(store, name, getattr(fake, name))
    monkeypatch.setattr(tools, "today", lambda: date(2026, 12, 6))
    return fake


def call(name, args, pending):
    return asyncio.run(tools.run(name, args, pending))


def test_confirm_tier_writes_nothing_before_confirm_action(core):
    pending = {}
    wa = call("send_whatsapp_document_request", {"customer_name": "Ramesh"}, pending)
    sub = call("submit_for_approval", {"customer_name": "fatima sheikh"}, pending)
    assert (wa["tier"], wa["status"], sub["status"]) == ("confirm", "pending", "pending")
    assert core.outbox == [] and core.loans == [] and core.files[3]["stage"] == "Ready to submit"

    sent = call("confirm_action", {"action_id": wa["result"]["action_id"], "confirmed": True}, pending)
    assert (sent["name"], sent["status"]) == ("send_whatsapp_document_request", "sent")
    assert len(core.outbox) == 1 and core.loans == []

    done = call("confirm_action", {"action_id": sub["result"]["action_id"], "confirmed": True}, pending)
    assert (done["name"], done["status"]) == ("submit_for_approval", "submitted")
    assert done["result"]["decision_eta"] == "usually 2 working days"
    assert core.loans == [(3, 5_000_000, 240)] and core.files[3]["stage"] == "Submitted for approval"

    again = call("confirm_action", {"action_id": sub["result"]["action_id"], "confirmed": True}, pending)
    assert again["status"] == "error" and len(core.loans) == 1


def test_cancel_writes_nothing(core):
    pending = {}
    wa = call("send_whatsapp_document_request", {"customer_name": "Ramesh"}, pending)
    no = call("confirm_action", {"action_id": wa["result"]["action_id"], "confirmed": False}, pending)
    assert no["status"] == "cancelled" and core.outbox == []


def test_other_sessions_action_id_is_refused(core):
    mine, theirs = {}, {}
    wa = call("send_whatsapp_document_request", {"customer_name": "Ramesh"}, theirs)
    stolen = call("confirm_action", {"action_id": wa["result"]["action_id"], "confirmed": True}, mine)
    assert stolen["status"] == "error" and core.outbox == []
    assert call("confirm_action", {"action_id": wa["result"]["action_id"], "confirmed": True}, theirs)["status"] == "sent"


def test_expired_action_is_refused(core):
    pending = {}
    wa = call("send_whatsapp_document_request", {"customer_name": "Ramesh"}, pending)
    pending[wa["result"]["action_id"]]["created"] -= tools.PENDING_TTL_S + 1
    assert call("confirm_action", {"action_id": wa["result"]["action_id"], "confirmed": True}, pending)["status"] == "error"
    assert core.outbox == []


def test_whatsapp_shows_only_last_4(core):
    pending = {}
    wa = call("send_whatsapp_document_request", {"customer_name": "Ramesh Kumar"}, pending)
    sent = call("confirm_action", {"action_id": wa["result"]["action_id"], "confirmed": True}, pending)
    assert wa["result"]["to"] == "•••• 4821" and sent["result"]["to"] == "•••• 4821"
    assert "•••• 4821" in wa["result"]["readback"]
    body = core.outbox[0]["body"]
    assert "Form 16 FY 2024-25" in body and tools.UPLOAD_LINK in body and core.outbox[0]["to_last4"] == "4821"
    for text in (json.dumps(wa, ensure_ascii=False), json.dumps(sent, ensure_ascii=False), body):
        assert "9000004821" not in text and "+91" not in text
    assert tools.mask("call +91 90000 04821, PAN ABCDE1234F") == "call •••• 4821, PAN •••• 234F"
    assert tools.mask({"file": "HL-2026-0412", "date": "2026-09-20"}) == {"file": "HL-2026-0412", "date": "2026-09-20"}


def test_saved_transcript_goes_through_dlp_then_regex(monkeypatch):
    saved = []

    async def fake_dlp(text):
        return text.replace("ramesh.k@example.com", "••••.com")

    async def fake_audit(session_id, kind, payload):
        saved.append((kind, payload["text"]))

    monkeypatch.setattr(tools, "dlp_deidentify", fake_dlp)
    monkeypatch.setattr(store, "audit", fake_audit)
    event = {"type": "transcript", "role": "officer", "final": True, "text": "mail ramesh.k@example.com, call 90000 04821"}
    asyncio.run(Session(None)._audit_transcript(event))
    assert saved == [("transcript", "mail ••••.com, call •••• 4821")]


def test_dlp_failure_leaves_text_for_regex(monkeypatch):
    def no_credentials(**_):
        raise RuntimeError("no credentials")

    monkeypatch.setattr(tools.config, "GOOGLE_CLOUD_PROJECT", "")
    assert asyncio.run(tools.dlp_deidentify("PAN ABCDE1234F")) == "PAN ABCDE1234F"  # DLP off
    monkeypatch.setattr(tools.config, "GOOGLE_CLOUD_PROJECT", "test-project")
    monkeypatch.setattr(tools, "_dlp_credentials", None)
    monkeypatch.setattr(tools.google.auth, "default", no_credentials)
    assert asyncio.run(tools.dlp_deidentify("PAN ABCDE1234F")) == "PAN ABCDE1234F"


def test_submit_for_approval_prechecks(core):
    pending = {}
    ramesh = call("submit_for_approval", {"customer_name": "Ramesh"}, pending)
    priya = call("submit_for_approval", {"customer_name": "Priya"}, pending)
    fatima = call("submit_for_approval", {"customer_name": "Fatima"}, pending)
    assert ramesh["status"] == "blocked" and ramesh["result"]["reasons"][0].startswith("Documents incomplete")
    assert priya["status"] == "blocked" and priya["result"]["reasons"] == ["Credit score 688 against limit 700 (HL-3.1)"]
    assert fatima["status"] == "pending" and list(pending) == [fatima["result"]["action_id"]]


def test_missing_documents_auto_actions_once_a_day(core):
    first = call("list_missing_documents", {"customer_name": "Ramesh"}, {})
    assert (first["tier"], first["status"]) == ("auto", "done")
    assert [c["doc"] for c in first["result"]["checklist"] if c["status"] != "ok"] == ["Form 16 FY 2024-25", "Electricity bill (address proof)"]
    assert [a["kind"] for a in first["result"]["auto_actions"]] == ["note", "reminder"]
    assert core.reminders[0][1] == date(2026, 12, 8) and core.notes[0][1].startswith("Pending: Form 16 FY 2024-25")
    second = call("list_missing_documents", {"customer_name": "Ramesh"}, {})
    assert len(core.notes) == 1 and len(core.reminders) == 1
    assert second["result"]["auto_actions"][0]["detail"].startswith("Already added today")


def test_never_tier_and_bad_args(core):
    refused = call("report_restricted_request", {"action": "approve", "customer_name": "Priya Sharma"}, {})
    assert (refused["tier"], refused["status"], refused["result"]["who_can"]) == ("never", "refused", "the credit manager")
    assert not any("approve" in name for name in tools.HANDLERS if name != "submit_for_approval")
    assert call("approve_loan", {"customer_name": "Priya"}, {})["status"] == "error"
    assert call("check_eligibility", {"customer_name": "Ramesh", "loan_amount_inr": 5}, {})["status"] == "error"
    assert call("check_eligibility", {"customer_name": 42}, {})["status"] == "error"
    unknown = call("get_customer_file", {"customer_name": "Suresh"}, {})
    assert unknown["status"] == "error" and "Ramesh Kumar" in unknown["result"]["candidates"]


def test_lookups(core):
    f = call("get_customer_file", {"customer_name": "ramesh"}, {})["result"]
    assert (f["file_id"], f["credit_score"], f["mobile_last4"]) == ("HL-2026-0412", 762, "4821")
    assert f["open_tickets"][0]["id"] == "T-1042" and {s["id"] for s in f["sources"]} == {"Fineract", "T-1042"}
    e = call("check_eligibility", {"customer_name": "Ramesh", "loan_amount_inr": 4_000_000}, {})["result"]
    assert e["eligible"] and e["max_amount_lakh"] == 41.6
    p = call("get_policy_sections", {"section_ids": ["CHAT.2", "CIR-2026-07.3"]}, {})["result"]
    assert [s["id"] for s in p["sections"]] == ["CHAT.2", "CIR-2026-07.3"]
