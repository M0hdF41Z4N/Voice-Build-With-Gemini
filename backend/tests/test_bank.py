"""Integration test against the local compose (deploy/docker-compose.yml) after scripts/seed.py. Skips if Fineract is down."""
import asyncio
from datetime import date

import pytest

from backend import bank
from backend.bank import FineractError


def run(coro):
    return asyncio.run(coro)


@pytest.fixture(scope="module", autouse=True)
def fineract_up():
    try:
        run(bank.request("GET", "/offices", auth=bank.ADMIN))
    except FineractError as exc:
        if exc.status == 0:
            pytest.skip("Fineract not reachable: docker compose up -d db fineract && python scripts/seed.py")
        raise


def client_id(name: str) -> int:
    [c] = run(bank.find_clients(name))
    return c["client_id"]


def test_search_ramesh():
    [c] = run(bank.find_clients("RAMESH"))
    assert c["mobile_last4"] == "4821" and c["dob"] == "1987-06-15"
    f = run(bank.get_file(c["client_id"]))
    assert (f["file_id"], f["credit_score"], f["address_differs"]) == ("HL-2026-0412", 762, True)
    assert run(bank.get_file(client_id("Fatima")))["address_differs"] is False  # not the truthy string "false"
    assert run(bank.find_clients("ramesh kumar")) == [c]
    assert run(bank.find_clients("kumar")) == []
    docs = run(bank.get_documents(c["client_id"]))
    assert {"doc_type": "electricity_bill", "period": None, "doc_date": "2026-09-20"} in docs


def test_note_add_and_remove():
    cid = client_id("ramesh")
    note_id = run(bank.add_note(cid, "integration test"))
    assert any(n["id"] == note_id and n["note"] == "[Saathi] integration test" for n in run(bank.notes(cid)))
    run(bank.delete_note(cid, note_id))
    assert all(n["id"] != note_id for n in run(bank.notes(cid)))


def test_fatima_application_created_officer_cannot_approve_then_deleted():
    cid = client_id("fatima")
    loan_id = run(bank.create_loan_application(cid, 5_000_000, 240, 8.75, date.today()))
    try:
        assert loan_id in run(bank.pending_loans(cid))
        with pytest.raises(FineractError) as refused:
            run(bank.request("POST", f"/loans/{loan_id}", params={"command": "approve"},
                             json={"approvedOnDate": date.today().isoformat(), "locale": "en", "dateFormat": "yyyy-MM-dd"}))
        assert refused.value.status == 403
    finally:
        run(bank.delete_loan(loan_id))
    assert loan_id not in run(bank.pending_loans(cid))
