import pytest, requests
from app import parsers, rag
from tests.test_e2e import BASE, login, upload

def test_every_guide_entry_is_complete():
    for g in rag.GUIDE:
        assert g["law"] and g["steps"] and g["carry"] and g["do"] and g["dont"] and g["links"], g["id"]
        assert all(l["url"].startswith("https://") and l["kind"] for l in g["links"])

@pytest.mark.parametrize("q,doc", [("how do I correct my name in voter id", "voter"), ("wrong name on ration card", "ration"),
    ("how to apply for legal heir certificate", "heir"), ("digilocker name mismatch how to fix", "digilocker")])
def test_assistant_answers_from_guide(q, doc):
    r = rag.ask(q); assert r["answered"] and r["citations"][0]["id"] == doc

@pytest.mark.parametrize("q", ["how to open a bank account", "driving licence renewal fee", "how to apply for a ration card"])
def test_assistant_still_refuses(q):
    assert not rag.ask(q)["answered"]

def test_guide_is_public_and_new_scans_read():
    assert len(requests.get(BASE + "/api/v1/guide").json()["entries"]) == len(rag.GUIDE)
    h, _ = login("newdocs")
    for kind in ("voter", "dl", "birth"):
        r = upload(h, kind + ".png"); assert r.status_code == 201, r.text
        d = r.json(); assert d["type"] == kind and d["fields"]["dob"] == "2004-07-05", d
        assert d["fields"]["full_name"].startswith("KAMESH") and d["fields"]["father_name"] == "GURUSAMY R", d

@pytest.mark.parametrize("q,chunk", [("delayed registration of birth", "birth-late"), ("add name to birth certificate", "birth-name"),
    ("first appeal under rti", "rti-appeal"), ("lost my voter id card", "voter-replace"),
    ("how to register a marriage in Tamil Nadu", "marriage-tn"), ("documents for EPFO joint declaration", "epfo-docs")])
def test_assistant_answers_new_rules_with_a_source(q, chunk):
    r = rag.ask(q)
    assert r["answered"] and r["citations"][0]["id"] == chunk and r["citations"][0]["source"].startswith("https://")

@pytest.mark.parametrize("q", ["how to get a voter id", "pan card lost what to do"])
def test_new_rules_do_not_answer_other_questions(q):
    assert not rag.ask(q)["answered"]
