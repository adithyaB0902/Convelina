"""Features and runtime use of the trained name-pair classifier (see ml/train_names.py)."""
import re
from . import config, matching

CLASSES = ["FORMATTING", "WORD_ORDER", "INITIAL_EXPANSION", "SPELLING_VARIATION", "DIFFERENT"]
PATH = config.ROOT / "app" / "models" / "names.joblib"

def _sound(t):
    t = re.sub(r"(?<=[BCDGKPST])H", "", t).replace("EE", "I").replace("OO", "U").replace("W", "V").replace("Z", "S")
    return re.sub(r"(.)\1+", r"\1", t)

def features(a, b):
    x, y = matching.tokens(a), matching.tokens(b)
    s = matching.scores(a, b)
    jx, jy = "".join(x), "".join(y)
    common = set(x) & set(y)
    rx, ry = [t for t in x if t not in common], [t for t in y if t not in common]
    full_x, full_y = [t for t in rx if len(t) > 1], [t for t in ry if len(t) > 1]
    pair = [matching.levenshtein_ratio(p, q) for p in full_x for q in full_y]
    sound = [matching.levenshtein_ratio(_sound(p), _sound(q)) for p in full_x for q in full_y]
    return [s["jaro_winkler"], s["levenshtein"], s["token_sort"], len(x), len(y), len(common), len(rx), len(ry),
            sum(len(t) == 1 for t in x), sum(len(t) == 1 for t in y), jx == jy, sorted(x) == sorted(y),
            matching.is_initial_variant(a, b), matching.levenshtein_ratio(_sound(jx), _sound(jy)),
            max(pair, default=-1), max(sound, default=-1),
            any(p[0] == q[0] for p in rx for q in ry), abs(len(jx) - len(jy))]

_model = None
def probability_different(a, b):
    """None when no model is installed. Only used to make the rules MORE cautious."""
    global _model
    if _model is None:
        if not PATH.exists(): return None
        import joblib
        _model = joblib.load(PATH)          # trusted file produced by ml/train_names.py
    return float(_model.predict_proba([features(a, b)])[0][list(_model.classes_).index("DIFFERENT")])
