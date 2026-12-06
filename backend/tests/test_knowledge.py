from backend import knowledge


def test_section_ids_resolve():
    r = knowledge.get_sections(["HL-3.2", "KYC-2.3", "CIR-2026-07.1", "CHAT.2", "RBI-KYC.1", "NOPE-1"])
    got = {s["id"]: s for s in r["sections"]}
    assert set(got) == {"HL-3.2", "KYC-2.3", "CIR-2026-07.1", "CHAT.2", "RBI-KYC.1"}
    assert r["unknown"] == ["NOPE-1"]
    assert got["HL-3.2"]["title"] == "Fixed obligation to income ratio (FOIR)"
    assert got["CIR-2026-07.1"]["title"] == "Change to HL-5.2" and "3 assessment years" in got["CIR-2026-07.1"]["text"]
    assert "GST" in got["CHAT.2"]["text"]
    assert knowledge.SECTIONS["CIR-2026-07.3"]["title"] == "GST and ITR mismatch"
    assert knowledge.SECTIONS["CHAT.3"]["title"] == "अप्रूवल का समय"
    assert got["RBI-KYC.1"]["source_url"].startswith("https://www.rbi.org.in/")
    assert "two months" in got["RBI-KYC.1"]["text"]
    assert "source_url" not in got["HL-3.2"]


def test_table_of_contents_is_short():
    toc = knowledge.table_of_contents().splitlines()
    assert len(toc) < 40
    assert "HL-3.2 | Home Loan Credit Policy v4.1 (Retail Lending) | Fixed obligation to income ratio (FOIR)" in toc
