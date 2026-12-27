from app import docmodel, lawsearch, parsers

def test_model_reads_a_layout_the_rules_do_not_know():
    text = "uidai.gov.in\nMy Aadhaar My Identity\nRAVI KUMAR\nBirth Date: 02/03/1999\nFather: SURESH KUMAR"
    before, after = parsers.parse(text, "aadhaar", use_model=False), parsers.parse(text, "aadhaar")
    assert not before["dob"] and after["dob"] == "1999-03-02"
    assert after["by_model"] and any("AI model" in w for w in after["warnings"])

def test_rules_are_not_overwritten_by_the_model():
    f = parsers.parse("Name: A KUMAR\nDate of Birth: 01/01/2000", "pan")
    assert f["full_name"] == "A KUMAR" and f["dob"] == "2000-01-01" and "full_name" not in f.get("by_model", [])

def test_unrelated_text_is_not_called_a_document():
    assert parsers.detect("Grocery list\nmilk eggs rice\nThank you for shopping\nTotal amount payable") is None
    assert parsers.detect("ELECTION COMMISSION OF INDIA\nElector's Name: A\nEPIC ABC1234567") == "voter"

def test_quoted_answer_is_copied_word_for_word():
    r = lawsearch.ask("how can I ask a public authority for information")
    texts = {s["id"]: " ".join(s["text"].split()) for s in r["sections"]}
    assert r["key"] and all(k["sentence"] in texts[k["id"]] for k in r["key"])
