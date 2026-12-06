"""Eligibility and document rules (policy HL-3, HL-5.1, KYC-2.3). Pure functions: no I/O, `today` is always passed in."""
from datetime import date

RATE_PCT = 8.75
MIN_SCORE = 700
BILL_MAX_AGE_DAYS = 60
UTILITY_BILLS = {"electricity_bill", "water_bill", "piped_gas_bill", "phone_bill"}
DOC_LABELS = {
    "pan": "PAN card",
    "aadhaar": "Aadhaar",
    "salary_slips": "Salary slips, last 3 months",
    "bank_statement": "Bank statement, last 6 months",
    "form16": "Form 16",
    "electricity_bill": "Electricity bill (address proof)",
    "water_bill": "Water bill (address proof)",
    "piped_gas_bill": "Piped gas bill (address proof)",
    "phone_bill": "Phone bill (address proof)",
}


def emi(principal: float, rate_pct: float, months: int) -> float:
    """Monthly reducing-balance EMI (HL-3.4)."""
    r = rate_pct / 1200
    growth = (1 + r) ** months
    return principal * r * growth / (growth - 1)


def max_tenure_months(dob: date, employment: str, today: date) -> int:
    """HL-3.4: at most 30 years, and only until age 60 (salaried) or 65 (self-employed)."""
    end_age = 65 if employment == "self_employed" else 60
    months = (dob.year + end_age - today.year) * 12 + dob.month - today.month - (dob.day < today.day)
    return max(0, min(360, months))


def foir_limit(income: int) -> float:
    """HL-3.2: 50% up to ₹1,00,000 net monthly income, else 55%."""
    return 0.50 if income <= 100_000 else 0.55


def ltv_cap(amount: int) -> float:
    """HL-3.3: 90% up to ₹30 L, 80% up to ₹75 L, 75% above."""
    if amount <= 3_000_000:
        return 0.90
    return 0.80 if amount <= 7_500_000 else 0.75


def max_amount(file: dict, tenure: int) -> int:
    """Smaller of the FOIR maximum and the best LTV band maximum, rounded down to ₹10,000."""
    income, value = file["net_monthly_income"], file["property_value"]
    foir_max = max(0.0, foir_limit(income) * income - file["existing_emi"]) / emi(1, RATE_PCT, tenure)
    # integer maths so 80% of ₹52 L is exactly ₹41.6 L, not 41.59999…
    bands = [min(3_000_000, value * 9 // 10)]
    if value * 8 // 10 > 3_000_000:
        bands.append(min(7_500_000, value * 8 // 10))
    if value * 3 // 4 > 7_500_000:
        bands.append(value * 3 // 4)
    return int(min(foir_max, max(bands)) // 10_000 * 10_000)


def check_eligibility(file: dict, amount: int, today: date) -> dict:
    """HL-3.1 score, HL-3.2 FOIR and HL-3.3 LTV for `amount`. Percentages are shown whole; pass/fail uses exact values."""
    tenure = min(file["tenure_months"], max_tenure_months(date.fromisoformat(file["dob"]), file["employment"], today))
    new_emi = emi(amount, RATE_PCT, tenure)
    income = file["net_monthly_income"]
    foir = (new_emi + file["existing_emi"]) / income
    ltv = amount / file["property_value"]
    checks = [
        {"rule": "Credit score", "value": file["credit_score"], "limit": MIN_SCORE,
         "passed": file["credit_score"] >= MIN_SCORE, "clause": "HL-3.1"},
        {"rule": "FOIR %", "value": round(foir * 100), "limit": round(foir_limit(income) * 100),
         "passed": foir <= foir_limit(income), "clause": "HL-3.2"},
        {"rule": "LTV %", "value": round(ltv * 100), "limit": round(ltv_cap(amount) * 100),
         "passed": ltv <= ltv_cap(amount), "clause": "HL-3.3"},
    ]
    return {
        "eligible": all(c["passed"] for c in checks),
        "loan_amount_inr": amount,
        "checks": checks,
        "max_amount_inr": max_amount(file, tenure),
        "emi_inr": round(new_emi),
        "rate_pct": RATE_PCT,
        "tenure_months": tenure,
    }


def required_form16_years(today: date) -> list[str]:
    """The two latest financial years; the latest is the one that ended before the most recent 15 June."""
    end = today.year if today >= date(today.year, 6, 15) else today.year - 1
    return [f"{y - 1}-{y % 100:02d}" for y in (end, end - 1)]


def check_documents(file: dict, documents: list[dict], today: date) -> dict:
    """HL-5.1 salaried checklist, with KYC-2.3 for utility bills used as address proof."""
    if file["employment"] != "salaried":
        # shortcut: only the salaried checklist (HL-5.1) exists; add HL-5.2 + CIR-2026-07 when a self-employed demo file is added
        return {"error": "self-employed checklist not supported yet"}
    types = {d["doc_type"] for d in documents}
    form16s = {d["period"] for d in documents if d["doc_type"] == "form16"}
    checklist = [
        {"doc": DOC_LABELS[t], "status": "ok" if t in types else "missing",
         "reason": "" if t in types else "Not in file", "clause": "HL-5.1"}
        for t in ("pan", "aadhaar", "salary_slips", "bank_statement")
    ]
    for fy in required_form16_years(today):
        checklist.append({"doc": f"Form 16 FY {fy}", "status": "ok" if fy in form16s else "missing",
                          "reason": "" if fy in form16s else "Not in file", "clause": "HL-5.1"})
    if file["address_differs"]:
        bills = [d for d in documents if d["doc_type"] in UTILITY_BILLS]
        if not bills:
            checklist.append({"doc": "Address proof", "status": "missing",
                              "reason": "Current address differs from Aadhaar", "clause": "HL-5.1"})
        else:
            bill = max(bills, key=lambda d: d["doc_date"])
            age = (today - date.fromisoformat(bill["doc_date"])).days
            fresh = age <= BILL_MAX_AGE_DAYS
            checklist.append({"doc": DOC_LABELS[bill["doc_type"]], "status": "ok" if fresh else "expired",
                              "reason": f"Dated {bill['doc_date']}, {age} days old (limit {BILL_MAX_AGE_DAYS})",
                              "clause": "KYC-2.3"})
    return {"checklist": checklist, "complete": all(c["status"] == "ok" for c in checklist)}
