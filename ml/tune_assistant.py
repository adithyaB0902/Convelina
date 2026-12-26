"""Chooses model settings by 5-fold cross-validation on training questions only (never the sealed test)."""
import sys, numpy as np
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sklearn.model_selection import StratifiedKFold
from ml import train_assistant as t

X, y = t.data(); X, y = np.array(X), np.array(y)
for c in (5, 20, 80):
    for chars in ((2, 4), (3, 5), (2, 5)):
        probs, truth, pred = [], [], []
        for tr, te in StratifiedKFold(5, shuffle=True, random_state=1).split(X, y):
            m = t.build(c, chars).fit(X[tr], y[tr]); p = m.predict_proba(X[te])
            probs += list(p.max(1)); pred += list(m.classes_[p.argmax(1)]); truth += list(y[te])
        probs, truth, pred = map(np.array, (probs, truth, pred))
        for floor in (0.35, 0.45, 0.55):
            said = (probs >= floor) & (pred != "none")
            inside = truth != "none"
            right = (said & (pred == truth)).sum() / inside.sum()
            wrong = (said & (pred != truth)).sum() / len(truth)
            print(f"C={c:<3} chars={chars} floor={floor}: right {right:.3f}  wrong answers {wrong:.3f}")
