"""Exports every dataset and measures every model. Does not retrain or overwrite the shipped models.
Usage: PYTHONPATH=. python3 ml/evaluate.py OUTDIR"""
import sys, csv, json, time, random, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np, joblib, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from sklearn import metrics as M
from sklearn.base import clone
from sklearn.model_selection import StratifiedKFold, cross_val_predict, learning_curve
from sklearn.preprocessing import label_binarize
from app import rag, matching, namemodel, ingest, parsers
from ml import samples, train_names, name_data_hf
from ml.name_data import TRAIN, TEST, dataset
from ml.train_assistant import TRAIN as PHRASES, data, build

warnings.filterwarnings("ignore")
ML = Path(__file__).parent
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "evaluation")
DS, CH = OUT / "datasets", OUT / "charts"
for d in (DS, CH): d.mkdir(parents=True, exist_ok=True)
CL = namemodel.CLASSES
BLUE, ORANGE, AQUA, INK, MUTED, GRID = "#257de0", "#f47230", "#00b894", "#111111", "#555555", "#e5e7eb"
BLUES = LinearSegmentedColormap.from_list("b", ["#f3f7fd", "#9cc3f0", "#257de0", "#0d3f7a"])
plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED,
                     "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#999999", "figure.dpi": 160})
R = {}

def table(path, head, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(head); w.writerows(rows)

def save(fig, name):
    fig.tight_layout(); fig.savefig(CH / f"{name}.png"); plt.close(fig)

def bars(name, title, labels, series, colors=(BLUE, ORANGE, AQUA), xmax=1.08, pct=True, xlabel=""):
    n = len(series); h = 0.8 / n
    fig, ax = plt.subplots(figsize=(8, max(2.6, 0.34 * len(labels) * n + 1.2)))
    for i, (lab, vals) in enumerate(series.items()):
        y = np.arange(len(labels)) + i * h - 0.4 + h / 2
        ax.barh(y, vals, h * 0.88, label=lab, color=colors[i])
        for yy, v in zip(y, vals): ax.text(v + xmax * 0.008, yy, f"{v:.1%}" if pct else f"{v:.3g}", va="center", fontsize=8)
    ax.set_yticks(range(len(labels)), labels); ax.invert_yaxis(); ax.set_xlim(0, xmax); ax.set_xlabel(xlabel)
    ax.set_title(title, loc="left", fontweight="bold"); ax.xaxis.grid(True, color=GRID); ax.set_axisbelow(True)
    if pct: ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    if n > 1: ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.6 / max(2.6, len(labels) * n * 0.34)), ncol=n)
    save(fig, name)

def confusion(name, title, y, p, labels, size=(6.2, 5.2)):
    c = M.confusion_matrix(y, p, labels=labels); share = c / np.maximum(c.sum(1, keepdims=True), 1)
    fig, ax = plt.subplots(figsize=size)
    ax.imshow(share, cmap=BLUES, vmin=0, vmax=1)
    for i in range(len(labels)):
        for j in range(len(labels)):
            if c[i, j]: ax.text(j, i, c[i, j], ha="center", va="center", color="white" if share[i, j] > .5 else INK, fontsize=8)
    short = [l.replace("_", " ").lower() for l in labels]
    ax.set_xticks(range(len(labels)), short, rotation=45, ha="right"); ax.set_yticks(range(len(labels)), short)
    ax.set_xlabel("Predicted"); ax.set_ylabel("Actual"); ax.set_title(title, loc="left", fontweight="bold")
    save(fig, name)

def scores(y, p, labels):
    rep = M.classification_report(y, p, labels=labels, output_dict=True, zero_division=0)
    return {"n": len(y), "accuracy": M.accuracy_score(y, p), "balanced_accuracy": M.balanced_accuracy_score(y, p),
            "macro_precision": rep["macro avg"]["precision"], "macro_recall": rep["macro avg"]["recall"], "macro_f1": rep["macro avg"]["f1-score"],
            "weighted_f1": rep["weighted avg"]["f1-score"], "mcc": M.matthews_corrcoef(y, p), "cohen_kappa": M.cohen_kappa_score(y, p),
            "per_class": {k: rep[k] for k in labels if k in rep}}

# ---------------- 1. name-pair model ----------------
train, test = list(dict.fromkeys(dataset(TRAIN, 2500, 1) + name_data_hf.pairs(1500, 3))), dataset(TEST, 500, 2)
hard = [tuple(l.split("\t")) for l in (ML / "challenge_names.tsv").read_text().strip().splitlines()]
for fname, rows in (("name_pairs_train", train), ("name_pairs_test", test), ("name_pairs_challenge", hard)):
    table(DS / f"{fname}.csv", ["name_a", "name_b", "label"], rows)
model = joblib.load(namemodel.PATH)
FEATURES = ["jaro_winkler", "levenshtein", "token_sort", "tokens_a", "tokens_b", "common_tokens", "left_over_a", "left_over_b", "initials_a",
            "initials_b", "same_joined", "same_sorted", "initial_variant", "sound_ratio", "best_token_ratio", "best_token_sound", "same_initial", "length_gap"]
feats = lambda rows: np.array([namemodel.features(a, b) for a, b, _ in rows], float)
Xtr, Xte, Xh = feats(train), feats(test), feats(hard)
ytr, yte, yh = ([c for *_, c in r] for r in (train, test, hard))
key = lambda r: frozenset((r[0].upper(), r[1].upper()))
R["leakage"] = {"name_tokens_shared_train_test": len(set(TRAIN) & set(TEST)),
                "test_pairs_also_in_train": len({key(r) for r in test} & {key(r) for r in train}),
                "duplicate_train_rows": len(train) - len(set(train)), "duplicate_test_rows": len(test) - len(set(test))}
for tag, X, y, rows in (("test", Xte, yte, test), ("challenge", Xh, yh, hard)):
    p = model.predict(X); rules = [train_names.rule_class(a, b) for a, b, _ in rows]
    either = ["DIFFERENT" if "DIFFERENT" in (a, b) else a for a, b in zip(rules, p)]
    R[f"names_{tag}_model"], R[f"names_{tag}_rules"] = scores(y, p, CL), scores(y, rules, CL)
    diff = [i for i, c in enumerate(y) if c == "DIFFERENT"]
    R[f"names_{tag}_safety"] = {k: sum(v[i] == "DIFFERENT" for i in diff) / len(diff) for k, v in (("rules", rules), ("model", p), ("rules_or_model", either))}
    R[f"names_{tag}_false_alarm"] = {k: sum(v[i] == "DIFFERENT" for i, c in enumerate(y) if c != "DIFFERENT") / (len(y) - len(diff)) for k, v in (("rules", rules), ("model", p), ("rules_or_model", either))}
    confusion(f"names_confusion_{tag}", f"Name model, {tag} set (n={len(y)})", y, p, CL)
    confusion(f"names_confusion_{tag}_rules", f"Hand-written rules, {tag} set", y, rules, CL)
    table(DS / f"name_{tag}_predictions.csv", ["name_a", "name_b", "label", "model", "rules"], [(*r, a, b) for r, a, b in zip(rows, p, rules)])
    R[f"names_{tag}_misses"] = [(a, b, c, str(q)) for (a, b, c), q in zip(rows, p) if c != q][:12]
R["names_report_formula"] = {t: sum(train_names.report_formula_ok(*d) for d in r) / len(r) for t, r in (("test", test), ("challenge", hard))}
R["names_train_accuracy"] = M.accuracy_score(ytr, model.predict(Xtr))
proba = model.predict_proba(Xte); order = list(model.classes_)
Y = label_binarize(yte, classes=order)
R["names_test_model"] |= {"roc_auc_macro_ovr": M.roc_auc_score(Y, proba, average="macro"), "average_precision_macro": M.average_precision_score(Y, proba, average="macro"),
                          "log_loss": M.log_loss(yte, proba, labels=order), "brier_multiclass": float(((proba - Y) ** 2).sum(1).mean())}
for kind in ("roc", "pr"):
    fig, axes = plt.subplots(1, 5, figsize=(13, 3.1), sharey=True)
    for ax, c in zip(axes, CL):
        i = order.index(c)
        if kind == "roc":
            x, y_, _ = M.roc_curve(Y[:, i], proba[:, i]); v = M.auc(x, y_); ax.plot([0, 1], [0, 1], color="#999999", lw=1, ls="--")
        else:
            y_, x, _ = M.precision_recall_curve(Y[:, i], proba[:, i]); v = M.average_precision_score(Y[:, i], proba[:, i])
        ax.plot(x, y_, color=BLUE, lw=2); ax.set_title(f"{c.replace('_', ' ').lower()}\n{'AUC' if kind == 'roc' else 'AP'} {v:.3f}", fontsize=9)
        ax.set_xlim(0, 1); ax.set_ylim(0, 1.02); ax.set_xlabel("False positive rate" if kind == "roc" else "Recall"); ax.grid(color=GRID)
    axes[0].set_ylabel("True positive rate" if kind == "roc" else "Precision"); save(fig, f"names_{kind}_curves")
bars("names_per_class", "Name model: per-class scores, unseen names", [c.replace("_", " ").lower() for c in CL],
     {m.replace("-score", "").title(): [R["names_test_model"]["per_class"][c][m] for c in CL] for m in ("precision", "recall", "f1-score")})
bars("names_model_vs_rules", "Class accuracy: rules against trained model", ["Unseen-name test", "Hand-written challenge"],
     {"Report's score thresholds": [R["names_report_formula"][t] for t in ("test", "challenge")], "Rules": [R[f"names_{t}_rules"]["accuracy"] for t in ("test", "challenge")],
      "Trained model": [R[f"names_{t}_model"]["accuracy"] for t in ("test", "challenge")]}, colors=(AQUA, ORANGE, BLUE))
imp = sorted(zip(FEATURES, model.feature_importances_), key=lambda t: -t[1])
bars("names_feature_importance", "What the name model relies on", [k for k, _ in imp], {"importance": [float(v) for _, v in imp]}, xmax=float(imp[0][1]) * 1.18)
fig, ax = plt.subplots(figsize=(8, 3.4))
comp = [matching.scores(a, b)["composite"] for a, b, _ in test]
ax.boxplot([[v for v, c in zip(comp, yte) if c == k] for k in CL], vert=False, tick_labels=[c.replace("_", " ").lower() for c in CL], medianprops={"color": BLUE, "lw": 2})
for t in (0.70, 0.95): ax.axvline(t, color="#999999", ls="--", lw=1); ax.text(t, 0.55, f" {t:.2f}", color=MUTED, fontsize=8)
ax.invert_yaxis(); ax.set_xlabel("Combined similarity score"); ax.set_title("Similarity scores overlap between kinds of difference", loc="left", fontweight="bold"); save(fig, "names_similarity_scores")
rng = np.random.RandomState(0); idx = rng.permutation(len(train))
sizes, a, b = learning_curve(clone(model), Xtr[idx], np.array(ytr)[idx], cv=5, train_sizes=[0.02, 0.05, 0.1, 0.25, 0.5, 1.0])
fig, ax = plt.subplots(figsize=(7, 3.4))
for vals, lab, col in ((a, "Training", ORANGE), (b, "Cross-validation", BLUE)): ax.plot(sizes, vals.mean(1), marker="o", lw=2, color=col, label=lab)
ax.set_xlabel("Training pairs"); ax.set_ylabel("Accuracy"); ax.grid(color=GRID); ax.legend(frameon=False); ax.set_title("Name model learning curve", loc="left", fontweight="bold"); save(fig, "names_learning_curve")
cv = StratifiedKFold(5, shuffle=True, random_state=0)
folds = [M.accuracy_score(np.array(ytr)[te], clone(model).fit(Xtr[tr], np.array(ytr)[tr]).predict(Xtr[te])) for tr, te in cv.split(Xtr, ytr)]
R["names_cv5"] = {"mean": float(np.mean(folds)), "std": float(np.std(folds))}

# ---------------- 2. assistant question classifier ----------------
blind = [l.split("\t") for l in (ML / "blind_tune.tsv").read_text().strip().splitlines()]
rows = [(q, l, "written by the developer") for l, qs in PHRASES.items() for q in qs] + [(q, l, "blind_tune (AI-written)") for q, l in blind]
table(DS / "assistant_train.csv", ["question", "rule_id", "source"], rows)
norm = lambda s: " ".join("".join(ch for ch in s.lower() if ch.isalnum() or ch == " ").split())
seen = {norm(q) for q, *_ in rows}
Xa, ya = data(); ya = np.array(ya); Xa = np.array(Xa, object)
pred = cross_val_predict(build(), Xa, ya, cv=StratifiedKFold(5, shuffle=True, random_state=0))
R["assistant_cv5"] = scores(ya, pred, sorted(set(ya))); R["assistant_cv5"]["classes"] = len(set(ya))
ids, counts = np.unique(ya, return_counts=True); o = np.argsort(-counts)
bars("assistant_training_classes", "Assistant training questions per rule", list(ids[o]), {"questions": [int(v) for v in counts[o]]}, xmax=float(counts.max()) * 1.12, pct=False)

SETS = [("sealed", "blind_sealed.tsv", "Independent: never used for training"),
        ("fresh", "questions_fresh.tsv", "Developer set, used while improving: optimistic"),
        ("test", "questions_test.tsv", "Developer set, used while improving: optimistic")]
allpred = []
for tag, fname, note in SETS:
    qs = [l.split("\t") for l in (ML / fname).read_text().strip().splitlines()]
    table(DS / f"assistant_eval_{tag}.csv", ["question", "expected_rule_id"], qs)
    got, conf, ms = [], [], []
    for q, want in qs:
        t = time.perf_counter(); r = rag.ask(q); ms.append((time.perf_counter() - t) * 1000)
        got.append(r["citations"][0]["id"] if r["answered"] else "none"); conf.append(float(r["confidence"]))
        allpred.append((tag, q, want, got[-1], round(conf[-1], 3)))
    want = [w for _, w in qs]; inside = [(w, g) for w, g in zip(want, got) if w != "none"]; off = [g for w, g in zip(want, got) if w == "none"]
    answered = [(w, g) for w, g in zip(want, got) if g != "none"]
    R[f"assistant_{tag}"] = {"note": note, "n": len(qs), "in_scope": len(inside), "correct": sum(w == g for w, g in inside),
        "wrong_rule": sum(g not in (w, "none") for w, g in inside), "missed": sum(g == "none" for _, g in inside),
        "off_topic": len(off), "off_topic_refused": sum(g == "none" for g in off), "precision_when_answering": sum(w == g for w, g in answered) / max(len(answered), 1),
        "coverage_in_scope": sum(g != "none" for _, g in inside) / len(inside), "accuracy": M.accuracy_score(want, got),
        "macro_f1": M.f1_score(want, got, average="macro", zero_division=0), "mcc": M.matthews_corrcoef(want, got),
        "median_ms": float(np.median(ms)), "misses": [(q, w, g) for (q, w), g in zip(qs, got) if w != g], "exact_copies_of_training": sum(norm(q) in seen for q, _ in qs)}
    confusion(f"assistant_confusion_{tag}", f"Assistant, {tag} questions (n={len(qs)})", want, got, sorted(set(want) | set(got)), size=(8.5, 7.5))
table(DS / "assistant_predictions.csv", ["set", "question", "expected", "got", "score"], allpred)
S = [t for t, *_ in SETS]
bars("assistant_outcomes", "Assistant results by question set", ["sealed (independent)", "fresh", "test"],
     {"Correct rule, in scope": [R[f"assistant_{t}"]["correct"] / R[f"assistant_{t}"]["in_scope"] for t in S],
      "Precision when it answers": [R[f"assistant_{t}"]["precision_when_answering"] for t in S],
      "Off-topic refused": [R[f"assistant_{t}"]["off_topic_refused"] / R[f"assistant_{t}"]["off_topic"] for t in S]})

# ---------------- 3. document reading (OCR + field parsing) ----------------
def read_fields(seed=7, people=4):
    rng = random.Random(seed); out = []
    for person_no in range(people):
        p = samples.person(rng)
        for kind in parsers.DOC_TYPES:
            lines, truth = samples.lines_for(kind, p)
            for dmg in samples.DAMAGE:
                img = samples.render(lines, dmg, rng, rng.choice(samples.FONTS))
                if person_no == 0 and kind == "aadhaar": (DS / f"sample_scan_{dmg}.{'jpg' if dmg == 'jpeg' else 'png'}").write_bytes(img)
                t = time.perf_counter(); _, got, conf, review = ingest.process(bytearray(img), kind); secs = time.perf_counter() - t
                for k, v in truth.items():
                    g = str(got.get(k) or "")
                    out.append((person_no, kind, dmg, k, v, g, int(g.upper() == v.upper()), int(review), conf, round(secs, 2)))
    return out
ocr = read_fields()
table(DS / "ocr_field_results.csv", ["person", "document", "damage", "field", "truth", "read", "correct", "sent_to_review", "ocr_confidence", "seconds"], ocr)
def group(col):
    keys = sorted({r[col] for r in ocr})
    return {k: {"fields": len(s), "accuracy": sum(r[6] for r in s) / len(s), "silent_error": sum(not r[6] and not r[7] for r in s) / len(s)} for k in keys for s in [[r for r in ocr if r[col] == k]]}
R["ocr"] = {"overall": sum(r[6] for r in ocr) / len(ocr), "silent_error": sum(not r[6] and not r[7] for r in ocr) / len(ocr), "fields": len(ocr),
            "scans": len({(r[0], r[1], r[2]) for r in ocr}), "median_seconds": float(np.median([r[9] for r in ocr])), "by_damage": group(2), "by_document": group(1), "by_field": group(3)}
for col, name, title in (("by_damage", "ocr_by_damage", "Fields read correctly, by image damage"), ("by_document", "ocr_by_document", "Fields read correctly, by document"), ("by_field", "ocr_by_field", "Fields read correctly, by field")):
    k = list(R["ocr"][col])
    bars(name, title, k, {"Read correctly": [R["ocr"][col][x]["accuracy"] for x in k], "Wrong with no warning": [R["ocr"][col][x]["silent_error"] for x in k]})

t = time.perf_counter()
for a, b, _ in test[:200]: namemodel.probability_different(a, b)
R["latency_name_model_ms"] = (time.perf_counter() - t) * 1000 / 200
(OUT / "metrics.json").write_text(json.dumps(R, indent=1, default=float))
print(json.dumps({k: v for k, v in R.items()}, indent=1, default=float))
