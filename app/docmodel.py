"""Two small trained models that back up the pattern rules when reading a document (ml/train_docs.py):
  * which kind of document the text is from
  * which line holds which detail, for layouts the rules do not know
Both were trained on generated text only. Whatever the line model fills in is marked for the person to check."""
import re
import joblib
from . import config

MODEL = config.ROOT / "app" / "models" / "documents.joblib"
FIELDS = ("full_name", "father_name", "mother_name", "spouse_name", "dob", "address")
_m = None

def load():
    global _m
    if _m is None and MODEL.exists(): _m = joblib.load(MODEL)
    return _m

def shape(line):
    """Digits and letters are generalised so the model learns layouts, not particular people."""
    return re.sub(r"\d", "0", line.lower())

def line_features(lines, i, kind):
    """One string per feature group; the vectoriser adds a prefix so groups stay apart."""
    line = lines[i]
    label = re.split(r"[:\-]", line, maxsplit=1)[0] if re.search(r"[:\-]", line) else ""
    words = line.split()
    caps = sum(w.isupper() or w.istitle() for w in words) / max(len(words), 1)
    flags = [f"doc_{kind}", f"pos_{min(i, 8)}", f"words_{min(len(words), 8)}", f"caps_{round(caps * 4)}",
             "digits" if re.search(r"\d", line) else "nodigits", "colon" if label else "nocolon",
             "pin" if re.search(r"(?<!\d)[1-9]\d{5}(?!\d)", line) else "nopin"]
    return {"line": shape(line), "label": shape(label), "prev": shape(lines[i - 1]) if i else "^",
            "next": shape(lines[i + 1]) if i + 1 < len(lines) else "$", "flags": " ".join(flags)}

def document_type(text):
    """(kind, probability) or (None, 0)."""
    m = load()
    if not m or not text.strip(): return None, 0.0
    p = m["kind"].predict_proba([shape(text)])[0]
    i = int(p.argmax())
    return m["kind"].classes_[i], float(p[i])

def tag(lines, kind):
    """[(tag, probability)] for each line."""
    m = load()
    if not m or not lines: return []
    feats = [line_features(lines, i, kind) for i in range(len(lines))]
    p = m["tagger"].predict_proba(m["vectors"].transform(feats))
    return [(m["tagger"].classes_[j], float(row[j])) for row, j in zip(p, p.argmax(1))]

class Vectors:
    """Hashed letter patterns for each feature group, side by side."""
    def __init__(self):
        from sklearn.feature_extraction.text import HashingVectorizer
        h = lambda n, **kw: HashingVectorizer(n_features=n, alternate_sign=False, **kw)
        self.parts = {"line": h(2 ** 13, analyzer="char_wb", ngram_range=(2, 4)), "label": h(2 ** 11, analyzer="char_wb", ngram_range=(2, 4)),
                      "prev": h(2 ** 11, analyzer="word", ngram_range=(1, 2)), "next": h(2 ** 10, analyzer="word"),
                      "flags": h(2 ** 8, analyzer="word", norm=None, token_pattern=r"\S+")}
    def transform(self, feats):
        from scipy import sparse
        return sparse.hstack([v.transform([f[k] for f in feats]) for k, v in self.parts.items()]).tocsr()

_LABEL = re.compile(r"^[^:]{0,40}:\s*|^(?:s|d|w|c|h)\s*/\s*o\s*[:\-]?\s*", re.I)

def value_of(line):
    return _LABEL.sub("", line).strip(" ,.-")
