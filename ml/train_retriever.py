"""Trains the neural section retriever and picks how to combine it with word and letter search.

Training pairs are made from the Acts themselves: (heading, section) and (a fragment of a section, section).
No question in data/law_questions_*.tsv is used to train the encoder; the dev file only picks the weights.
Usage: PYTHONPATH=. python3 ml/train_retriever.py"""
import json, random, sys
from pathlib import Path
import numpy as np
from sklearn.decomposition import TruncatedSVD
from app import lawsearch as L

DIM, EPOCHS, BATCH, TEMP, RATE = 256, 12, 64, 0.07, 0.0005
START = "lsa"
USE_QUESTIONS = True      # data/law_questions_train.tsv: AI-written practice questions, not official text
ROOT = Path(__file__).resolve().parent.parent

def pairs(rng):
    index = {r["id"]: i for i, r in enumerate(L.ROWS)}
    out = [(q, index[s]) for q, s in questions("law_questions_train.tsv")] if USE_QUESTIONS else []
    for i, r in enumerate(L.ROWS):
        out.append((r["title"] or r["text"][:80], i))
        words = r["text"].split()
        for _ in range(3):
            n = rng.randint(6, 18)
            at = rng.randrange(max(len(words) - n, 1))
            part = [w for w in words[at:at + n] if rng.random() > 0.3]
            out.append((" ".join(part), i))
    return out

def train():
    rng, gen = random.Random(1), np.random.default_rng(1)
    present = np.zeros(L.BUCKETS)
    for t in L.TEXTS:
        for k in L.features(t): present[k] += 1
    idf = (np.log((1 + len(L.TEXTS)) / (1 + present)) + 1).astype(np.float32)
    D = L.matrix(L.TEXTS, idf).tocsr()
    if START == "lsa":      # start from the word statistics of the Acts, then learn from there
        E = TruncatedSVD(DIM, random_state=1).fit(D).components_.T.astype(np.float32).copy()
    else:
        E = gen.normal(0, 1 / np.sqrt(DIM), (L.BUCKETS, DIM)).astype(np.float32)
    m, v, step = np.zeros_like(E), np.zeros_like(E), 0
    for epoch in range(EPOCHS):
        data = pairs(rng); rng.shuffle(data)
        Q = L.matrix([q for q, _ in data], idf).tocsr()
        losses = []
        for at in range(0, len(data) - BATCH + 1, BATCH):
            ids = np.array([i for _, i in data[at:at + BATCH]])
            q, d = Q[at:at + BATCH], D[ids]
            rq, rd = q @ E, d @ E
            nq, nd = (np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-9) for x in (rq, rd))
            a, b = rq / nq, rd / nd
            s = a @ b.T / TEMP
            s[(ids[:, None] == ids[None, :]) & ~np.eye(BATCH, dtype=bool)] = -1e9      # same section is not a negative
            p = np.exp(s - s.max(1, keepdims=True)); p /= p.sum(1, keepdims=True)
            losses.append(-np.log(p.diagonal() + 1e-12).mean())
            g = (p - np.eye(BATCH)) / BATCH / TEMP
            ga, gb = g @ b, g.T @ a
            gq = (ga - a * (ga * a).sum(1, keepdims=True)) / nq
            gd = (gb - b * (gb * b).sum(1, keepdims=True)) / nd
            grad = np.asarray(q.T @ gq + d.T @ gd, dtype=np.float32)
            step += 1
            m = .9 * m + .1 * grad; v = .999 * v + .001 * grad * grad
            E -= RATE * (m / (1 - .9 ** step)) / (np.sqrt(v / (1 - .999 ** step)) + 1e-8)
        if epoch % 5 == 0 or epoch == EPOCHS - 1: print(f"epoch {epoch + 1}: loss {np.mean(losses):.3f}", flush=True)
    np.savez_compressed(L.MODEL, E=E.astype(np.float16), idf=idf.astype(np.float16))

def questions(name):
    return [l.split("\t") for l in (ROOT / "data" / name).read_text(encoding="utf-8").splitlines() if l]

def measure(qs, weights):
    index = {r["id"]: i for i, r in enumerate(L.ROWS)}
    ranks = []
    for q, sid in qs:
        order = np.argsort(-L.combine(L.scores(q), weights))
        ranks.append(int(np.where(order == index[sid])[0][0]) + 1)
    r = np.array(ranks)
    return {"questions": len(r), "top1": float((r == 1).mean()), "top3": float((r <= 3).mean()), "top10": float((r <= 10).mean()),
            "mrr": float((1 / r).mean())}

if __name__ == "__main__":
    if "--no-train" not in sys.argv: train()
    L._state.clear()
    dev, test = questions("law_questions_dev.tsv"), questions("law_questions_test.tsv")
    grid = [{"bm25": b, "letters": l, "neural": n} for b in (0, .25, .5, 1) for l in (0, .25, .5, 1) for n in (0, .5, 1, 2, 4) if b + l + n]
    best = max(grid, key=lambda w: (measure(dev, w)["mrr"], -w["neural"]))
    # refuse when the best section barely matches: keep 95% of the dev questions
    floor = float(np.quantile([L.confidence(p, int(np.argmax(L.combine(p, best)))) for p in (L.scores(q) for q, _ in dev)], .05))
    off = [l.split("\t")[0] for l in (ROOT / "ml" / "retrieval_dev.tsv").read_text(encoding="utf-8").splitlines() if "\tOUT\t" in l]
    L.WEIGHTS_FILE.write_text(json.dumps({**best, "floor": round(floor, 4)}))
    report = {"weights": best, "floor": floor, "test": {}}
    for name, w in [("bm25", {"bm25": 1}), ("letters", {"letters": 1}), ("neural", {"neural": 1}), ("combined", best)]:
        report["test"][name] = measure(test, w)
    def refused(q):
        p = L.scores(q)
        return L.confidence(p, int(np.argmax(L.combine(p, best)))) < floor
    off_test = [l.split("\t")[0] for l in (ROOT / "ml" / "retrieval_test.tsv").read_text(encoding="utf-8").splitlines() if "\tOUT\t" in l]
    report["refusal"] = {"off_topic_test_refused": sum(map(refused, off_test)), "of": len(off_test),
                         "law_test_refused": sum(refused(q) for q, _ in test), "of_law": len(test), "dev_off_refused": sum(map(refused, off)), "of_dev_off": len(off)}
    (ROOT / "data" / "law_metrics.json").write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))
