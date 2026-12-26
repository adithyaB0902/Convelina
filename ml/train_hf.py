"""Tries a Hugging Face sentence model for the assistant and compares it with the current one.
Needs internet. Does NOT replace the shipped model; it saves app/models/assistant_hf.joblib for review.
    pip install scikit-learn numpy joblib sentence-transformers
    PYTHONPATH=. python3 ml/train_hf.py"""
import sys, joblib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np
from sentence_transformers import SentenceTransformer
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.pipeline import make_pipeline, make_union
from app import rag
from ml.train_assistant import data, build

NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
_cache = {}

class Embed(BaseEstimator, TransformerMixin):
    def fit(self, X, y=None): return self
    def transform(self, X):
        if NAME not in _cache: _cache[NAME] = SentenceTransformer(NAME)
        return _cache[NAME].encode(list(X), normalize_embeddings=True)

def logreg(c): return LogisticRegression(C=c, class_weight="balanced", max_iter=3000)

def candidates():
    yield "current (words and letters)", build()
    for c in (10, 30, 80):
        yield f"embeddings, C={c}", make_pipeline(Embed(), logreg(c))
        words = build().steps[0][1]
        yield f"both, C={c}", make_pipeline(make_union(words, Embed()), logreg(c))

def sealed(model):
    """The whole assistant with this classifier, on the questions kept out of training."""
    rows = [l.split("\t") for l in (Path(__file__).parent / "blind_sealed.tsv").read_text().strip().splitlines()]
    rag._clf = model
    got = []
    for q, _ in rows:
        r = rag.ask(q); got.append(r["citations"][0]["id"] if r["answered"] else "none")
    inside = [(w, g) for (_, w), g in zip(rows, got) if w != "none"]
    off = [g for (_, w), g in zip(rows, got) if w == "none"]
    return (f"right {sum(w == g for w, g in inside)}/{len(inside)}, wrong {sum(g not in (w, 'none') for w, g in inside)}, "
            f"off-topic refused {off.count('none')}/{len(off)}")

if __name__ == "__main__":
    X, y = data()
    cv = StratifiedKFold(5, shuffle=True, random_state=0)
    # Choose by cross-validation on training data only, so the sealed questions stay a fair test.
    scored = [(cross_val_score(m, X, y, cv=cv, scoring="f1_macro").mean(), n, m) for n, m in candidates()]
    for s, n, _ in scored: print(f"{n:32} cross-validation macro F1 {s:.3f}")
    best_score, best_name, best = max(scored, key=lambda t: t[0])
    print("\nbest:", best_name)
    old = build().fit(X, y); best.fit(X, y)
    print("sealed, current model:", sealed(old))
    if best_name != scored[0][1]:
        print("sealed, best model   :", sealed(best))
        joblib.dump(best, rag.MODEL_PATH.with_name("assistant_hf.joblib"), compress=3)
        print("saved app/models/assistant_hf.joblib. Use it only if the sealed line is better and no worse on off-topic.")
    else:
        print("The current model is still the best. Nothing to change.")
