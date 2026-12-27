import json
from app import lawsearch, llm_local

SECTIONS = [{"id": "X-1", "act": "Test Act 2000", "section": "1", "title": "Correction", "text": "A person may apply within 30 days."}]

def test_corpus_rows_have_a_source():
    assert len(lawsearch.ROWS) > 500
    assert all(r["text"] and r["source"].startswith("https://") for r in lawsearch.ROWS)
    assert len({r["id"] for r in lawsearch.ROWS}) == len(lawsearch.ROWS)

def test_finds_the_section_and_refuses_off_topic():
    res = lawsearch.ask("how can I ask the government office for information they hold")
    assert res["answered"] and any(s["act"].lower().startswith("the right to information") or "Information" in s["act"] for s in res["sections"])
    assert not lawsearch.ask("best pizza topping recipe")["answered"]

def test_model_answer_must_be_grounded():
    assert llm_local.grounded("You may apply within 30 days. [X-1]", SECTIONS)
    assert not llm_local.grounded("You may apply within 90 days. [X-1]", SECTIONS)
    assert not llm_local.grounded("You may apply within 30 days.", SECTIONS)
    assert not llm_local.grounded("You may apply. [Y-9]", SECTIONS)

def test_local_model_is_off_by_default_and_fails_safely(monkeypatch):
    assert llm_local.answer("q", SECTIONS) is None
    monkeypatch.setattr(llm_local, "MODEL", "m")
    monkeypatch.setattr(llm_local, "URL", "http://127.0.0.1:1/api/chat")
    assert llm_local.answer("q", SECTIONS) is None

def test_local_model_answer_is_used_when_grounded(monkeypatch):
    class Reply:
        def __init__(self, text): self.text = text
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return json.dumps({"message": {"content": self.text}}).encode()
    monkeypatch.setattr(llm_local, "MODEL", "m")
    monkeypatch.setattr(llm_local.urllib.request, "urlopen", lambda *a, **k: Reply("Apply within 30 days. [X-1]"))
    assert llm_local.answer("q", SECTIONS) == "Apply within 30 days. [X-1]"

def test_added_document_is_split_without_changing_words():
    from scripts.add_document import chunks
    text = " ".join(f"w{i}" for i in range(500)) + "\n\nlast paragraph here"
    parts = chunks(text)
    assert " ".join(parts).split() == text.split() and max(len(p.split()) for p in parts) <= 220

def test_repaired_sections_have_their_text():
    by_id = {r["id"]: r["text"] for r in lawsearch.ROWS}
    assert "shall send to Registrar" in by_id["SMA-48"]
