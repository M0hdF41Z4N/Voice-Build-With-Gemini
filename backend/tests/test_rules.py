"""Expected results from saathi-tools, as asserts. today = 2026-12-06."""
import json
from datetime import date
from pathlib import Path

from backend import rules

TODAY = date(2026, 12, 6)
DEMO = {c["first_name"]: c for c in json.loads((Path(__file__).parents[2] / "data" / "demo.json").read_text())["customers"]}


def by_clause(result: dict) -> dict:
    return {c["clause"]: c for c in result["checks"]}


def test_ramesh_eligible_for_40_lakh():
    r = rules.check_eligibility(DEMO["Ramesh"], 4_000_000, TODAY)
    checks = by_clause(r)
    assert r["eligible"]
    assert checks["HL-3.1"]["value"] == 762 and checks["HL-3.1"]["passed"]
    assert (checks["HL-3.2"]["value"], checks["HL-3.2"]["limit"]) == (42, 55)
    assert (checks["HL-3.3"]["value"], checks["HL-3.3"]["limit"]) == (77, 80)
    assert abs(r["emi_inr"] - 35_348) <= 1
    assert round((r["emi_inr"] + 15_000) / 120_000 * 100, 2) == 41.96
    assert r["max_amount_inr"] == 4_160_000
    assert (r["rate_pct"], r["tenure_months"]) == (8.75, 240)


def test_ramesh_documents():
    r = rules.check_documents(DEMO["Ramesh"], DEMO["Ramesh"]["documents"], TODAY)
    gaps = {c["doc"]: c for c in r["checklist"] if c["status"] != "ok"}
    assert not r["complete"]
    assert set(gaps) == {"Form 16 FY 2024-25", "Electricity bill (address proof)"}
    assert gaps["Form 16 FY 2024-25"]["status"] == "missing"
    bill = gaps["Electricity bill (address proof)"]
    assert bill["status"] == "expired" and bill["clause"] == "KYC-2.3" and "77 days" in bill["reason"]


def test_priya_fails_only_on_score():
    r = rules.check_eligibility(DEMO["Priya"], DEMO["Priya"]["requested_amount"], TODAY)
    checks = by_clause(r)
    assert not r["eligible"]
    assert [c["clause"] for c in r["checks"] if not c["passed"]] == ["HL-3.1"]
    assert (checks["HL-3.2"]["value"], checks["HL-3.2"]["limit"]) == (38, 50)
    assert (checks["HL-3.3"]["value"], checks["HL-3.3"]["limit"]) == (75, 90)


def test_fatima_eligible_and_complete():
    f = DEMO["Fatima"]
    r = rules.check_eligibility(f, f["requested_amount"], TODAY)
    assert r["eligible"]
    assert (by_clause(r)["HL-3.2"]["value"], by_clause(r)["HL-3.3"]["value"]) == (29, 71)
    assert rules.check_documents(f, f["documents"], TODAY)["complete"]


def test_form16_years_roll_over_on_15_june():
    assert rules.required_form16_years(TODAY) == ["2025-26", "2024-25"]
    assert rules.required_form16_years(date(2026, 6, 14)) == ["2024-25", "2023-24"]
    assert rules.required_form16_years(date(2026, 6, 15)) == ["2025-26", "2024-25"]


def test_bill_valid_up_to_60_days():
    f = DEMO["Ramesh"]
    docs = [d for d in f["documents"] if d["doc_type"] != "electricity_bill"]
    status = lambda day: rules.check_documents(f, docs + [{"doc_type": "electricity_bill", "period": None, "doc_date": day}], TODAY)["checklist"][-1]["status"]
    assert status("2026-10-07") == "ok"  # 60 days
    assert status("2026-10-06") == "expired"  # 61 days


def test_tenure_capped_at_age_60():
    assert rules.max_tenure_months(date(1987, 6, 15), "salaried", TODAY) == 246
    assert rules.max_tenure_months(date(1987, 6, 15), "self_employed", TODAY) == 306
    assert rules.max_tenure_months(date(2000, 1, 1), "salaried", TODAY) == 360


def test_self_employed_checklist_not_supported():
    assert "error" in rules.check_documents({**DEMO["Ramesh"], "employment": "self_employed"}, [], TODAY)
