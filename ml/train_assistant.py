import sys, joblib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline, make_union
from ml.questions_train import TRAIN as BASE_TRAIN
from ml.questions_tanglish import MORE
from app import rag

TRAIN = {k: BASE_TRAIN.get(k, []) + MORE.get(k, []) for k in {**BASE_TRAIN, **MORE}}

def data():
    """Training phrases plus the tuning half of the independently written questions."""
    X = [q for qs in TRAIN.values() for q in qs]; y = [k for k, qs in TRAIN.items() for _ in qs]
    for line in (Path(__file__).parent / "blind_tune.tsv").read_text().strip().splitlines():
        q, label = line.split("\t"); X.append(q); y.append(label)
    return X, y

def build(c=80, chars=(3, 5)):
    return make_pipeline(make_union(TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True),
                                    TfidfVectorizer(analyzer="char_wb", ngram_range=chars, sublinear_tf=True)),
                         LogisticRegression(C=c, class_weight="balanced", max_iter=3000))

def train():
    X, y = data()
    model = build()
    model.fit(X, y)
    rag.MODEL_PATH.parent.mkdir(exist_ok=True)
    joblib.dump(model, rag.MODEL_PATH, compress=3)

def evaluate():
    rows = [l.split("\t") for l in (Path(__file__).parent / "questions_test.tsv").read_text().strip().splitlines()]
    hit = wrong = refused_ok = leak = 0; misses = []
    for q, want in rows:
        r = rag.ask(q); got = r["citations"][0]["id"] if r["answered"] else "none"
        if want == "none": refused_ok += got == "none"; leak += got != "none"
        else: hit += got == want; wrong += got not in (want, "none")
        if got != want: misses.append(f"  {q!r}: expected {want}, got {got}")
    n_in = sum(w != "none" for _, w in rows)
    print(f"in scope {hit}/{n_in} correct, {wrong} wrong rule; off topic {refused_ok}/{len(rows)-n_in} refused")
    print("\n".join(misses))

if __name__ == "__main__":
    rag.MODEL_PATH.unlink(missing_ok=True); rag._clf = None
    print("BEFORE (similarity floor only)"); evaluate()
    train(); rag._clf = None
    print("AFTER (floor + trained classifier)"); evaluate()
