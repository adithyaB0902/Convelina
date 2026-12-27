"""Search over the sections of the Acts in data/corpus.jsonl.

Three retrievers are combined: BM25 (words), TF-IDF letter patterns, and a small neural encoder trained for this corpus
(ml/train_retriever.py). Answers are the sections themselves; app/llm_local.py can have a local model word them."""
import json, math, re, zlib
from collections import Counter
import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import TfidfVectorizer
from . import config, llm_local, vectorstore

BUCKETS = 2 ** 15
ROWS = [json.loads(l) for name in ("corpus.jsonl", "corpus_added.jsonl") if (config.ROOT / "data" / name).exists()
        for l in (config.ROOT / "data" / name).read_text(encoding="utf-8").splitlines()]
TEXTS = [f"{r['act']}. {r['title']}. {r['text']}" for r in ROWS]
STOP = set("a an the is are am was be to of in on for and or if it its this that my i me we you your can do does how what which who when where why will would should has have had not with by at as from any".split())

def stem(w):
    for s in ("ations", "ation", "ings", "ing", "ies", "ed", "es", "s"):
        if w.endswith(s) and len(w) - len(s) >= 4: return w[:-len(s)]
    return w

def tokens(t): return [stem(w) for w in re.findall(r"[a-z0-9]+", t.lower()) if w not in STOP]

def features(text):
    """Hashed words and letter trigrams/4-grams."""
    out = []
    for w in tokens(text):
        out.append("w:" + w)
        x = f"<{w}>"
        out += [x[i:i + n] for n in (3, 4) for i in range(len(x) - n + 1)]
    return Counter(zlib.crc32(f.encode()) % BUCKETS for f in out)

def matrix(texts, idf):
    rows, cols, vals = [], [], []
    for i, t in enumerate(texts):
        for k, v in features(t).items(): rows.append(i); cols.append(k); vals.append((1 + math.log(v)) * idf[k])
    m = sparse.csr_matrix((vals, (rows, cols)), shape=(len(texts), BUCKETS), dtype=np.float32)
    norm = np.sqrt(np.asarray(m.multiply(m).sum(1))).ravel()
    return sparse.diags(1 / np.maximum(norm, 1e-9)) @ m

def normalise(a): return a / np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-9)

MODEL = config.ROOT / "app" / "models" / "law_encoder.npz"
_state = {}

def _load():
    if _state: return _state
    docs = [tokens(t) for t in TEXTS]
    _state["tf"] = [Counter(d) for d in docs]
    _state["len"] = np.array([len(d) for d in docs])
    _state["df"] = Counter(w for d in docs for w in set(d))
    _state["grams"] = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
    _state["gm"] = _state["grams"].fit_transform(TEXTS)
    if MODEL.exists():
        z = np.load(MODEL)
        _state["idf"], _state["E"] = z["idf"].astype(np.float32), z["E"].astype(np.float32)
        _state["vectors"] = normalise(matrix(TEXTS, _state["idf"]) @ _state["E"])
    return _state

def scores(query):
    """{retriever name: one score per section}"""
    s, n = _load(), len(ROWS)
    avg = s["len"].mean()
    bm = np.zeros(n)
    for w in set(tokens(query)):
        if w not in s["df"]: continue
        idf = math.log(1 + (n - s["df"][w] + .5) / (s["df"][w] + .5))
        f = np.array([tf[w] for tf in s["tf"]])
        bm += idf * f * 2.2 / (f + 1.2 * (.25 + .75 * s["len"] / avg))
    out = {"bm25": bm, "letters": (s["gm"] @ s["grams"].transform([query]).T).toarray().ravel()}
    if "E" in s: out["neural"] = vectorstore.scores(s["vectors"], normalise(matrix([query], s["idf"]) @ s["E"])[0])[0]
    return out

# Weights of the combination; chosen on data/law_questions_dev.tsv by ml/train_retriever.py.
WEIGHTS_FILE = config.ROOT / "app" / "models" / "law_weights.json"
WEIGHTS = json.loads(WEIGHTS_FILE.read_text()) if WEIGHTS_FILE.exists() else {"bm25": 1.0, "letters": 1.0, "neural": 0.0, "floor": 0.0}

def combine(parts, weights):
    total = 0
    for name, v in parts.items():
        total = total + weights.get(name, 0) * v / max(float(v.max()), 1e-9)
    return total

def confidence(parts, best):
    """How well the chosen section matches, on a scale that does not depend on the other sections."""
    return float(parts["neural" if "neural" in parts else "letters"][best])

def sentences(text):
    parts = re.split(r"(?<=[.;])\s+(?=[\(\[]?[A-Z0-9a-z])", " ".join(text.split()))
    return [s for s in parts if 8 <= len(s.split()) <= 90]

def key_sentences(question, sections, most=3):
    """The sentences of the best sections that are closest to the question, copied as they stand.
    This is the answer when no local language model is running; it cannot say anything the Acts do not."""
    s = _load()
    pool = [(n, i, text) for n, sec in enumerate(sections[:2]) for i, text in enumerate(sentences(sec["text"]))]
    if not pool: return []
    texts = [t for _, _, t in pool]
    score = (s["grams"].transform(texts) @ s["grams"].transform([question]).T).toarray().ravel()
    if "E" in s:
        score = score + normalise(matrix(texts, s["idf"]) @ s["E"]) @ normalise(matrix([question], s["idf"]) @ s["E"])[0]
    best = sorted(np.argsort(-score)[:most], key=lambda j: pool[j][:2])
    return [{"id": sections[pool[j][0]]["id"], "act": sections[pool[j][0]]["act"], "section": sections[pool[j][0]]["section"],
             "sentence": texts[j]} for j in best]

def ask(question):
    """Sections that answer the question, worded by a local model when one is set up."""
    found = search(question)
    if not found or found[0]["score"] < WEIGHTS["floor"]:
        return {"answered": False, "answer": None, "key": [], "sections": []}
    return {"answered": True, "answer": llm_local.answer(question, found), "key": key_sentences(question, found), "sections": found}

def search(query, limit=3):
    parts = scores(query)
    order = np.argsort(-combine(parts, WEIGHTS))[:limit]
    return [{**ROWS[i], "score": round(confidence(parts, i), 3)} for i in order]
