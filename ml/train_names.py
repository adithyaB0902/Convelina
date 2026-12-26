import sys, joblib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report, accuracy_score
from app import matching, namemodel
from ml.name_data import TRAIN, TEST, dataset
from ml import name_data_hf

def rule_class(a, b):
    r = matching.compare_names(a, b)
    if r is None: return "FORMATTING"
    return "DIFFERENT" if r[1] in ("DIFFERENT_NAME", "POSSIBLY_DIFFERENT_NAME") else r[1]

def report_formula_ok(a, b, label):
    """The report's thresholds alone: does the severity match what the label implies?"""
    c = matching.scores(a, b)["composite"]
    sev = "HIGH" if c < 0.70 else "MEDIUM" if c < 0.95 else "LOW"
    want = {"FORMATTING": "LOW", "WORD_ORDER": "LOW", "INITIAL_EXPANSION": "MEDIUM", "SPELLING_VARIATION": "MEDIUM", "DIFFERENT": "HIGH"}
    return sev == want[label]

def evaluate(title, data, model):
    X = [namemodel.features(a, b) for a, b, _ in data]; y = [c for *_, c in data]
    pred = model.predict(X); rules = [rule_class(a, b) for a, b, _ in data]
    diff = [i for i, c in enumerate(y) if c == "DIFFERENT"]
    caught_rules = sum(rules[i] == "DIFFERENT" for i in diff)
    caught_both = sum(rules[i] == "DIFFERENT" or pred[i] == "DIFFERENT" for i in diff)
    print(f"\n== {title} (n={len(y)}) ==")
    print(f"report formula, severity right : {sum(report_formula_ok(*d) for d in data)/len(y):.1%}")
    print(f"hand-written rules, class right: {accuracy_score(y, rules):.1%}")
    print(f"trained model, class right     : {accuracy_score(y, pred):.1%}")
    print(f"different people flagged: rules {caught_rules}/{len(diff)}, rules+model {caught_both}/{len(diff)}")
    return pred

if __name__ == "__main__":
    train = list(dict.fromkeys(dataset(TRAIN, 2500, 1) + name_data_hf.pairs(1500, 3)))   # no duplicates
    model = RandomForestClassifier(n_estimators=120, min_samples_leaf=3, random_state=0, n_jobs=1)
    model.fit([namemodel.features(a, b) for a, b, _ in train], [c for *_, c in train])
    test = dataset(TEST, 500, 2)
    pred = evaluate("synthetic test, unseen names", test, model)
    print(classification_report([c for *_, c in test], pred, digits=2))
    rows = [tuple(l.split("\t")) for l in (Path(__file__).parent / "challenge_names.tsv").read_text().strip().splitlines()]
    cp = evaluate("hand-written challenge pairs (not from the generator)", rows, model)
    for (a, b, c), p in zip(rows, cp):
        if p != c: print(f"  model miss: {a} | {b}  expected {c}, got {p}")
    namemodel.PATH.parent.mkdir(exist_ok=True)
    joblib.dump(model, namemodel.PATH, compress=3)
    print("saved", namemodel.PATH, namemodel.PATH.stat().st_size // 1024, "KB")
