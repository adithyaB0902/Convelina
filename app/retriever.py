"""Retrieval-augmented answers over the document guide and the rule base.

1. The knowledge is cut into passages: each guide entry's steps, papers to carry, precautions and law, and each rule.
2. A small classifier, trained at start-up from intent.tsv, reads what is being asked (or that it is off topic).
3. The document is taken from its name in the question; failing that, from hybrid search (BM25 + letter n-grams).
4. The answer is the retrieved passage itself with its sources. Nothing is written that is not in the knowledge."""
import json, math, re
from collections import Counter
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline, make_union
from . import config

_guide = json.loads((config.ROOT / "app" / "guide.json").read_text())
ENTRIES = {e["id"]: e for e in _guide["entries"]}
RULES = json.loads((config.ROOT / "app" / "kb.json").read_text())
_RULE_DOC = {"uidai": "aadhaar", "pan": "pan", "epfo": "epfo", "passport": "passport", "draft": "affidavit", "tn": "gazette",
             "cbse": "marksheet", "birth": "birth", "voter": "voter", "marriage": "marriage"}
# How people name each document.
ALIASES = {"aadhaar": r"aa?dh?aa?r|uidai|\baathar", "pan": r"\bpan\b", "passport": r"passport", "voter": r"voter|\bepic\b|election card",
    "dl": r"driving|\bdl\b|licen[cs]e", "ration": r"ration|\bsmart card\b|\btnpds\b|family card",
    "birth": r"birth (certificate|cert|record|registration)|pirappu", "marksheet": r"mark ?sheet|marks card|school certificate|\btc\b|transfer certificate|sslc|10th|12th|\bcbse\b",
    "marriage": r"marriage|wedding certificate", "community": r"community|nativity|income certificate|caste certificate",
    "heir": r"legal ?heir|varisu", "bank": r"\bbank\b|\bkyc\b|passbook", "epfo": r"\bepfo?\b|\bpf\b|\buan\b|provident",
    "patta": r"\bpatta\b|chitta|land record", "deed": r"sale deed|\bdeed\b|pathiram|registered document", "gazette": r"gazette",
    "affidavit": r"affidavit|notar", "digilocker": r"digi ?locker"}

def _tokens(t): return re.findall(r"[a-z0-9]+", t.lower())

def _passages():
    out = []
    for e in ENTRIES.values():
        parts = {"steps": " ".join(f"{n}. {s}" for n, s in enumerate(e["steps"], 1)),
                 "carry": "Carry: " + "; ".join(e["carry"]) + ".",
                 "dont": "Do: " + " ".join(e["do"]) + " Do not: " + " ".join(x.removeprefix("Do not ") for x in e["dont"]),
                 "law": e["law"]}
        out += [{"doc": e["id"], "aspect": a, "text": f"{e['name']}. {t}", "rule": None} for a, t in parts.items()]
    for r in RULES:
        doc = _RULE_DOC.get(r["id"].split("-")[0])
        if doc: out.append({"doc": doc, "aspect": "rule", "text": f"{r['title']}. {r['text']}", "rule": r})
    return out

PASSAGES = _passages()
_docs = [_tokens(p["text"]) for p in PASSAGES]
_tf = [Counter(d) for d in _docs]
_avg = sum(map(len, _docs)) / len(_docs)
_df = Counter(w for d in _docs for w in set(d))
_grams = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
_gm = _grams.fit_transform([p["text"] for p in PASSAGES])

def _bm25(query):
    q, n = _tokens(query), len(_docs)
    return np.array([sum(math.log(1 + (n - _df[w] + .5) / (_df[w] + .5)) * f[w] * 2.2 / (f[w] + 1.2 * (.25 + .75 * len(d) / _avg))
                         for w in q if w in f) for d, f in zip(_docs, _tf)])

def search(query, doc=None, limit=3):
    """Passages ranked by reciprocal rank fusion of word and letter-pattern search: [(passage, similarity)]."""
    words, grams = _bm25(query), (_gm @ _grams.transform([query]).T).toarray().ravel()
    fused = sum(1 / (60 + np.argsort(np.argsort(-s))) for s in (words, grams))
    order = [i for i in np.argsort(-fused) if doc is None or PASSAGES[i]["doc"] == doc]
    return [(PASSAGES[i], float(grams[i])) for i in order[:limit]]

def documents(question):
    q = question.lower()
    return [d for d, rx in ALIASES.items() if re.search(rx, q)]

def _mask(text):
    for rx in ALIASES.values(): text = re.sub(rx, "DOC", text.lower())
    return text

_model = None

def intent(question):
    """(steps | carry | dont | law | out, probability)"""
    global _model
    if _model is None:
        rows = [l.split("\t") for l in (config.ROOT / "app" / "intent.tsv").read_text(encoding="utf-8").splitlines() if l]
        _model = make_pipeline(make_union(TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True),
                                          TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)),
                               LogisticRegression(C=10, max_iter=2000, class_weight="balanced"))
        _model.fit([_mask(q) for q, _ in rows], [a for _, a in rows])
    p = _model.predict_proba([_mask(question)])[0]
    return str(_model.classes_[p.argmax()]), float(p.max())

def answer(question, aspect):
    """The guide passage for the document the question is about, or None if that is not clear."""
    named = documents(question)
    # "documents for the gazette to fix aadhaar": the certificate or service asked for wins over the one it feeds
    if len(named) > 1:
        ranked = [p["doc"] for p, _ in search(question, limit=len(PASSAGES)) if p["doc"] in named]
        named = ranked[:1]
    if not named: return None
    e = ENTRIES[named[0]]
    passage = next(p for p in PASSAGES if p["doc"] == e["id"] and p["aspect"] == aspect)
    checked = _guide["checked"] if e["sourced"] else "not yet"
    note = "" if e["sourced"] else " This is general guidance that has not been checked against an official text."
    links = e["links"] or [{"title": f"Document guide: {e['name']}", "url": "", "kind": "general guidance"}]
    return {"answered": True, "guidance": passage["text"] + note, "mode": "retrieved", "confidence": 1,
            "citations": [{"id": e["id"], "title": l["title"], "source": l["url"], "source_type": l["kind"], "checked": checked} for l in links]}
