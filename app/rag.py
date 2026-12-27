"""Grounded retrieval with a hard similarity floor.

The vector index is in process (exact cosine). The default embedding is a 1024-d hashing
vectoriser: lexical, not semantic. Each chunk is indexed under its title, text and sample
questions, and the best view counts. Below the floor nothing is generated."""
import json, re, urllib.request
import numpy as np
from sklearn.feature_extraction.text import HashingVectorizer
from . import config, retriever, voice
from .masking import mask_aadhaar

FALLBACK = "Assistant service is not currently available. Please try again later."
OUT_OF_SCOPE = "I could not find a checked rule for that, so I will not guess. Please ask the issuing authority or submit the case for officer review."
_STOP = r"\b(a|an|the|i|my|me|do|does|is|are|to|in|of|for|on|can|how|what|which|please|and|with)\b"

def _norm(t): return re.sub(r"\s+", " ", re.sub(_STOP, " ", t.lower().replace("'s", "")))
_word = HashingVectorizer(n_features=1024, ngram_range=(1, 1), alternate_sign=False, norm="l2", preprocessor=_norm)
_char = HashingVectorizer(n_features=1024, analyzer="char_wb", ngram_range=(3, 4), alternate_sign=False, norm="l2", preprocessor=_norm)

def embed(texts):
    m = (_word.transform(texts) + _char.transform(texts)).toarray()
    return m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-12)

CHUNKS = json.loads((config.ROOT / "app" / "kb.json").read_text())
_views = [(i, v) for i, c in enumerate(CHUNKS) for v in [c["title"], c["text"], *c["questions"]]]
_matrix = embed([v for _, v in _views])

# A lexical embedding scores "change name on ration card" close to other name-change rules, so a
# question that names a document may only be answered by a rule about that document.
_DOCS = {"uidai": r"aadhaar|aadhar|uidai", "pan": r"\bpan\b", "epfo": r"\bepf\b|\bepfo\b|\bpf\b|\buan\b|provident",
         "passport": r"passport", "draft": r"affidavit|notari|signature|draft",
         "tn": r"gazette", "cbse": r"cbse|marksheet|mark sheet|10th certificate", "bsa63": r"evidence|court|section 63",
         "dpdp": r"dpdp|data protection|personal data|my data",
         "birth": r"birth (certificate|record|registr)|birth (was )?not registered|register.*birth|born",
         "rti": r"\brti\b|right to information|information (officer|commission)", "voter": r"voter|\bepic\b",
         "marriage": r"marriage"}
_UNCOVERED = r"\bration\b|driving|licen[cs]e(?! .*passport)|visa\b|ration card|bank account|community certificate"

_guide = json.loads((config.ROOT / "app" / "guide.json").read_text())
GUIDE, GUIDE_CHECKED = _guide["entries"], _guide["checked"]
GUIDE_BY_ID = {g["id"]: g for g in GUIDE}
# Documents with no detailed rule in kb.json are answered from the guide.
_GUIDE_ONLY = ("voter", "dl", "ration", "birth", "marriage", "community", "heir", "bank", "patta", "deed", "digilocker")

# requests to fake a record or get into someone else's are never answered
_HARMFUL = r"\bfake\b|forg(e|ing|ery)\b|\bhack|bypass|someone else|somebody else|neighbou?r"

def from_guide(question):
    q = question.lower()
    if re.search(r"fee|cost|price|charge|how long|how many days|renew|status of my|visa\b|loan|balance", q): return None
    wants_fix = re.search(r"chang|correct|fix|wrong|mismatch|spell|misspel|updat|rectif", q)
    # entry order matters: "birth certificate for community certificate" goes to the service being asked for
    hits = [GUIDE_BY_ID[i] for i in _GUIDE_ONLY if re.search(GUIDE_BY_ID[i]["match"], q)]
    if len(hits) != 1: return None
    g = hits[0]
    # these two guides explain how to apply; the others explain corrections only
    if not (wants_fix or (g["id"] in ("community", "heir") and re.search(r"apply|get|document|need", q))): return None
    if any(re.search(e["match"], q) for e in GUIDE if e["id"] in ("pan", "passport", "epfo")): return None
    if g["id"] != "digilocker" and re.search(_DOCS["uidai"] + "|" + _DOCS["epfo"], q): return None
    text = f"{g['name']}. " + " ".join(f"{n}. {s}" for n, s in enumerate(g["steps"], 1)) + " Carry: " + "; ".join(g["carry"]) + "."
    return {"answered": True, "guidance": text, "mode": "guide", "confidence": 1,
            "citations": [{"id": g["id"], "title": l["title"], "source": l["url"], "source_type": l["kind"], "checked": GUIDE_CHECKED if g["sourced"] else "not yet"} for l in g["links"]]}

# never answered from the guide: money, timing and tracking are not in it
_NOT_GUIDE = r"\bfees?\b|\bcost|price|charge|how long|how many|status|\bloan|balance|appointment|slot|\botp\b.*(not|never) (come|receiv)"
ASPECT_FLOOR = 0.5
# Precautions and law have no rule of their own, so plain wording for them goes straight to the guide.
_ASKS = {"dont": r"not (to )?do|don'?ts?\b|avoid|careful|precaution|common mistake|koodadhu|\btips\b",
         "law": r"\blaws?\b|\bact\b|legal (rule|basis)|sattam|government order"}
# Guide fallback only for correction questions, never for getting a new document or account.
_FIXING = r"chang|correct|fix|wrong|mistake|mismatch|spell|updat|rectif|thapp?u|\bmaath|\bmath"

# rules that answer one situation only
_NEEDS = {"voter-replace": r"lost|misplac|damag|torn|replace|duplicate|form ?8"}

def fits(question, chunk):
    return bool(re.search(_NEEDS.get(chunk["id"], ""), question.lower()))

def right_document(question, chunk):
    """A question that names documents can only be answered by a rule about one of them."""
    named = {k for k, rx in _DOCS.items() if re.search(rx, question.lower())}
    return not named or chunk["id"].split("-")[0] in named

def on_topic(question, chunk):
    q = question.lower()
    if re.search(_UNCOVERED, q) or not fits(q, chunk): return False
    if chunk["id"] in _NEEDS: return bool(re.search(_DOCS["voter"], q))
    # The knowledge base only covers corrections, proofs and draft validity.
    if not re.search(r"chang|correct|fix|wrong|mismatch|updat|proof|spell|misspel|initial|name|birth|dob|gazette|notari|valid|accept|form|evidence|court|certificate|consent|protect|dpdp|publish|fee|limit|times|regist|appeal|rti|delete|erase", q):
        return False
    named = {k for k, rx in _DOCS.items() if re.search(rx, q)}
    # "aadhaar gazette" may use either the Aadhaar rule or the gazette rule
    return not named or chunk["id"].split("-")[0] in named

def search(query, limit=3):
    sims = _matrix @ embed([query])[0]
    best = {}
    for (i, _), s in zip(_views, sims):
        best[i] = max(best.get(i, 0.0), float(s))
    return [(CHUNKS[i], round(s, 4)) for i, s in sorted(best.items(), key=lambda kv: -kv[1])[:limit]]

def gemini(prompt):
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{config.GEMINI_MODEL}:generateContent",
        data=json.dumps({"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0}}).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": config.GEMINI_API_KEY})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)["candidates"][0]["content"]["parts"][0]["text"]

def grounded(answer, chunk, cid):
    """Accept an LLM answer only if it cites the chunk and adds no number or link absent from it."""
    body = answer.replace(f"[{cid}]", "")
    nums = lambda s: set(re.findall(r"\d+", s))
    return f"[{cid}]" in answer and nums(body) <= nums(chunk["text"] + " " + chunk["title"]) and "http" not in body

MODEL_PATH = config.ROOT / "app" / "models" / "assistant.joblib"
CLASSIFIER_FLOOR = 0.55      # same value as the similarity floor, fixed in advance
_clf = None

def classify(question):
    """(chunk or None, probability). The classifier picks among stored rules or 'none'; it writes no text."""
    global _clf
    if _clf is None:
        if not MODEL_PATH.exists(): return None
        import joblib
        _clf = joblib.load(MODEL_PATH)      # trusted file produced by ml/train_assistant.py
    p = _clf.predict_proba([question])[0]
    best = p.argmax(); label = _clf.classes_[best]
    return next((c for c in CHUNKS if c["id"] == label), None), float(p[best])

def ask(question, llm=None):
    question = mask_aadhaar(question.strip())[:500]
    english = voice.to_english(question)
    if english is None:
        return {"answered": False, "guidance": "Name the document and what is wrong, for example your name in Aadhaar.",
                "citations": [], "confidence": 0}
    question = english
    if re.search(_HARMFUL, question.lower()):
        return {"answered": False, "guidance": "I cannot help with making a false record or getting into someone else's. "
                "For your own record, ask about the correction you need.", "citations": [], "confidence": 0}
    # What to carry, what to avoid and which law: answered from the guide passage for that document.
    kind, sure = retriever.intent(question)
    if kind in _ASKS and re.search(_ASKS[kind], question.lower()) and not re.search(_NOT_GUIDE, question.lower()):
        found = retriever.answer(question, kind)
        if found: return found
    guided = from_guide(question)
    if guided: return guided
    hits = [h for h in search(question, limit=len(CHUNKS)) if on_topic(question, h[0])]
    # A confident classifier decides (including 'none'); otherwise the similarity floor applies.
    guess = classify(question)
    if guess and guess[1] >= CLASSIFIER_FLOOR:
        hits = [guess] if guess[0] and fits(question, guess[0]) and right_document(question, guess[0]) and not re.search(_UNCOVERED, question.lower()) else []
    elif hits and hits[0][1] < config.SIMILARITY_FLOOR:
        hits = []
    if not hits:
        # no rule fits: the guide may still say how to correct a named document, or what to carry for it
        q = question.lower()
        if kind in ("steps", "carry") and sure >= ASPECT_FLOOR and re.search(_FIXING, q) and not re.search(_NOT_GUIDE, q):
            found = retriever.answer(question, kind)
            if found: return found
        return {"answered": False, "guidance": OUT_OF_SCOPE, "citations": [], "confidence": 0}
    chunk, score = hits[0]
    text, mode = chunk["text"], "extract"
    llm = llm or (gemini if config.GEMINI_API_KEY and config.GEMINI_MODEL else None)
    if llm:
        try:
            out = llm("Answer only from SOURCE, in plain language. Add no fees, dates, forms or rules that are not in it. "
                      f"End with [{chunk['id']}].\nSOURCE: {chunk['title']}. {chunk['text']}\nQUESTION: {question}")
            if grounded(out, chunk, chunk["id"]): text, mode = out, "llm"
        except Exception:
            pass      # fall back to the verified extract
    return {"answered": True, "guidance": text, "mode": mode, "confidence": score,
            "citations": [{k: chunk[k] for k in ("id", "title", "source", "source_type", "checked")}]}
