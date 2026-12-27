from app import analyze, parsers

def doc(i, kind, **fields): return {"id": str(i), "type": kind, "fields": fields, "needs_review": False}

def test_finds_the_odd_document_and_offers_proof():
    r = analyze.run([doc(1, "marksheet", full_name="KAMESH G", dob="2004-07-05"), doc(2, "aadhaar", full_name="Kamesh G", dob="2004-07-05"),
                     doc(3, "pan", full_name="KAMESH GURUSAMY", dob="2004-05-07")])
    d = {x["type"]: x for x in r["documents"]}
    assert r["to_change"] == ["pan"] and d["pan"]["proof"] == ["marksheet", "aadhaar"] and d["pan"]["steps"]
    assert d["aadhaar"]["status"] == "ok"

def test_even_split_is_left_to_the_person_then_follows_their_choice():
    docs = [doc(1, "pan", spouse_name="MEENA R"), doc(2, "bank", spouse_name="LAKSHMI R")]
    assert analyze.run(docs)["fields"][0]["suggested"] is None and not analyze.run(docs)["to_change"]
    assert analyze.run(docs, {"spouse_name": "MEENA R"})["to_change"] == ["bank"]

def test_old_address_alone_is_not_an_error_and_expiry_is():
    r = analyze.run([doc(1, "aadhaar", address="1 Test Street, Chennai 600001"),
                     doc(2, "dl", address="14 Temple Road, Madurai 625001", expiry="2020-01-01"),
                     doc(3, "voter", address="1 Test St, Chennai 600001")])
    d = {x["type"]: x["status"] for x in r["documents"]}
    assert d == {"aadhaar": "ok", "voter": "check", "dl": "renew"} or d == {"aadhaar": "ok", "voter": "ok", "dl": "renew"}
    assert "old address" in r["fields"][0]["warning"]

def test_extra_details_are_read_and_masked():
    f = parsers.parse("Name: A B\nW/O: C D\nDOB: 01/02/2000\nAddress: 12 Main Road,\n1234 5678 9012 area\nSalem 636001\nMobile: 1", "aadhaar")
    assert f["spouse_name"] == "C D" and f["address"].endswith("636001") and "1234 5678" not in f["address"]
    assert parsers.classify("SAVINGS BANK PASSBOOK\nIFSC: X") == "bank"
