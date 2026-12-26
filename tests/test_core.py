import json
from app import matching, masking, parsers, rag, precedence, attest, ingest, affidavit
import pytest

def sev(a, b):
    r = matching.compare_names(a, b); return r and (r[0], r[1])

def test_jaro_winkler_reference_values():
    assert round(matching.jaro_winkler("MARTHA", "MARHTA"), 4) == 0.9611
    assert round(matching.jaro_winkler("DIXON", "DICKSONX"), 4) == 0.8133

@pytest.mark.parametrize("a,b,expected", [
    ("Kamesh G", "KAMESH GURUSAMY", ("MEDIUM", "INITIAL_EXPANSION")),
    ("G Kamesh", "Kamesh Gurusamy", ("MEDIUM", "INITIAL_EXPANSION")),
    ("Raman Vikram", "Vikram Raman", ("LOW", "WORD_ORDER")),
    ("K.M. Ajay", "K M AJAY", ("LOW", "FORMATTING")),
    ("Adithya", "Aditya", ("MEDIUM", "SPELLING_VARIATION")),
    ("Ramesh Kumar", "Suresh Kumar", ("MEDIUM", "POSSIBLY_DIFFERENT_NAME")),
    ("Lakshmi Priya", "Mohammed Ali", ("HIGH", "DIFFERENT_NAME")),
])
def test_name_rules(a, b, expected):
    assert sev(a, b) == expected

def test_identical_is_not_a_conflict():
    assert matching.compare_names("Ajay M", "Ajay M") is None

def test_dob():
    assert matching.compare_dob({"dob": "2004-07-05"}, {"dob": "2004-05-07"})[1] == "DAY_MONTH_SWAPPED"
    assert matching.compare_dob({"yob": 2004}, {"dob": "2004-05-07"})[0] == "LOW"
    assert matching.compare_dob({"yob": 2003}, {"dob": "2004-05-07"})[0] == "HIGH"

@pytest.mark.parametrize("raw", ["234567894041", "2345 6789 4041", "2345-6789-4041", "2345.6789.4041", "VID 9123 4567 8901 4041"])
def test_masking(raw):
    out = masking.mask_aadhaar(raw)
    assert "4041" in out and "2345" not in out and "6789" not in out

def test_uan_survives_only_for_epfo():
    assert parsers.parse("Name: A B\nUAN: 100123456789\nDate of Birth: 01/02/2000", "epfo")["document_number"] == "100123456789"
    assert "1001234" not in json.dumps(parsers.parse("Name: A 100123456789\nDOB: 01/02/2000", "aadhaar"))

def test_passport_mrz():
    mrz = ["P<INDKUMAR<<AJAY<<<<<<<<<<<<<<<<<<<<<<<<<<<<<", "L898902C<3UTO6908061F9406236ZE184226B<<<<<14"]
    f = parsers.parse_mrz(mrz)          # ICAO 9303 specimen second line
    assert f["full_name"] == "AJAY KUMAR" and f["dob"] == "1969-08-06" and f["warnings"] == []

def test_magic_bytes():
    with pytest.raises(ingest.UploadError):
        ingest.sniff(b"MZ\x90\x00fake.pdf")

def test_buffer_zeroed_even_on_failure():
    b = bytearray(b"not a document")
    with pytest.raises(ingest.UploadError):
        ingest.process(b, None)
    assert set(b) == {0}

def test_precedence_missing_reference():
    p = precedence.arbitrate("dob", "DIFFERENT_DATE", "HIGH", {"pan", "aadhaar"})
    assert p["reference"] is None and "not been uploaded" in p["note"]

IN_SCOPE = {"How do I expand initials in my Aadhaar name?": "uidai-minor", "how to correct spelling of my name on aadhaar card": "uidai-minor",
            "Do I need a gazette for changing my full name in Aadhaar?": "uidai-major", "which form do I use to correct PAN": "pan-cr01",
            "How can I fix my date of birth in EPFO?": "epfo-self", "Is 10th certificate accepted as DOB proof for passport?": "passport-dob",
            "Do I have to notarise this affidavit?": "draft-status"}
OUT_SCOPE = ["What is the capital of France?", "best biryani in Chennai", "how do I renew my driving licence",
             "how much is the fine for late income tax filing", "write me a poem", "how to apply for a ration card",
             "what is the weather today", "how much does a passport cost", "how to link voter id to mobile"]

@pytest.mark.parametrize("q,chunk", IN_SCOPE.items())
def test_rag_answers_in_scope(q, chunk):
    r = rag.ask(q)
    assert r["answered"] and r["citations"][0]["id"] == chunk, (r["confidence"], rag.search(q))

@pytest.mark.parametrize("q", OUT_SCOPE)
def test_rag_refuses_out_of_scope(q):
    r = rag.ask(q)
    assert not r["answered"], (r["confidence"], r["citations"])

def test_llm_answer_with_invented_fee_is_discarded():
    r = rag.ask("which form do I use to correct PAN", llm=lambda p: "Pay Rs 5000 with form 49A [pan-cr01]")
    assert r["mode"] == "extract"
    r = rag.ask("which form do I use to correct PAN", llm=lambda p: "Use form PAN CR-01 with proof. [pan-cr01]")
    assert r["mode"] == "llm"

def test_signature_tamper():
    kid, pem = attest.new_key()
    p = {"a": "1", "key_id": kid}
    qr = attest.qr_text(p, attest.sign(kid, p))
    assert attest.verify(qr, pem) == p
    assert attest.verify(qr.replace('"a":"1"', '"a":"2"'), pem) is None
    (attest.config.KEY_DIR / f"{kid}.pem").unlink()

def test_one_and_same_blocked_for_different_names():
    c = {"field": "full_name", "severity": "HIGH", "category": "DIFFERENT_NAME", "val_a": "A", "val_b": "B", "type_a": "pan", "type_b": "aadhaar"}
    ans = dict(declarant_name="x", parent_name="y", address="z", place="p", correct_value="A")
    with pytest.raises(affidavit.TemplateError):
        affidavit.build_text("one_and_same", c, ans)

def test_passport_birth_certificate_rule_after_october_2023():
    p = precedence.arbitrate("dob", "DIFFERENT_DATE", "HIGH", {"marksheet"}, "2024-01-05")
    assert p["reference"] is None and "Birth certificate" in p["basis"]

def test_name_model_only_adds_caution():
    d = [{"id": i, "type": t, "fields": {"full_name": n}} for i, (t, n) in enumerate([("pan", "HARINI S"), ("aadhaar", "HARISH S")])]
    assert matching.detect(d)[0]["severity"] in ("MEDIUM", "HIGH")

def test_name_parts_that_look_like_titles_are_kept():
    for a, b in [("Lakshmi Kumari", "Lakshmi"), ("Sri Devi", "Devi"), ("Kumar", "Kumari")]:
        result = matching.compare_names(a, b)
        assert result and result[0] != "LOW", (a, b, result)
