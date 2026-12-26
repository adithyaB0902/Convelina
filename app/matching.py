"""Report Algorithm 4.1 plus naming-convention rules the weighted score alone gets wrong."""
import re, unicodedata
from itertools import combinations

# "Sri" and "Kumari" are left out: they are often part of the name itself, so dropping them could merge two people.
HONORIFICS = {"MR", "MRS", "MS", "SHRI", "SMT", "THIRU", "THIRUMATHI", "DR"}
WEIGHTS = (0.40, 0.30, 0.30)

def jaro(a, b):
    if a == b: return 1.0
    if not a or not b: return 0.0
    win = max(max(len(a), len(b)) // 2 - 1, 0)
    used = [False] * len(b); am = []
    for i, ch in enumerate(a):
        for j in range(max(0, i - win), min(len(b), i + win + 1)):
            if not used[j] and b[j] == ch:
                used[j] = True; am.append(ch); break
    m = len(am)
    if not m: return 0.0
    bm = [b[j] for j in range(len(b)) if used[j]]
    t = sum(x != y for x, y in zip(am, bm)) / 2
    return (m / len(a) + m / len(b) + (m - t) / m) / 3

def jaro_winkler(a, b, p=0.1):
    j = jaro(a, b); l = 0
    for x, y in zip(a[:4], b[:4]):
        if x != y: break
        l += 1
    return j + l * p * (1 - j)

def levenshtein_ratio(a, b):
    if not a and not b: return 1.0
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return 1 - prev[-1] / max(len(a), len(b))

def tokens(s):
    s = unicodedata.normalize("NFKC", s or "").upper()
    return [t for t in re.split(r"[\s.,'\-]+", s) if t and t not in HONORIFICS]

def token_sort_ratio(a, b):
    return levenshtein_ratio(" ".join(sorted(tokens(a))), " ".join(sorted(tokens(b))))

def scores(a, b):
    x, y = " ".join(tokens(a)), " ".join(tokens(b))
    jw, lev, ts = jaro_winkler(x, y), levenshtein_ratio(x, y), token_sort_ratio(x, y)
    return {"jaro_winkler": round(jw, 4), "levenshtein": round(lev, 4), "token_sort": round(ts, 4),
            "composite": round(WEIGHTS[0] * jw + WEIGHTS[1] * lev + WEIGHTS[2] * ts, 4)}

def is_initial_variant(a, b):
    """True when names differ only by initials standing for, or omitted from, full words."""
    x, y = tokens(a), tokens(b)
    rest_y = list(y); rest_x = []
    for t in x:                                   # 1. exact words
        rest_y.remove(t) if t in rest_y else rest_x.append(t)
    if len(rest_x) == len(x): return False        # needs at least one shared word
    expanded = False
    for t in list(rest_x):                        # 2. initial <-> word
        hit = next((u for u in rest_y if (len(t) == 1 or len(u) == 1) and t[0] == u[0]), None)
        if hit: rest_x.remove(t); rest_y.remove(hit); expanded = True
    leftovers = rest_x + rest_y                   # 3. only stray initials may remain
    return (expanded or bool(leftovers)) and all(len(t) == 1 for t in leftovers) and not (rest_x and rest_y)

def compare_names(a, b):
    """Returns None when identical, else (severity, category, scores)."""
    if a.strip() == b.strip(): return None
    s = scores(a, b); x, y = tokens(a), tokens(b)
    if x == y or "".join(x) == "".join(y): return "LOW", "FORMATTING", s
    if sorted(x) == sorted(y): return "LOW", "WORD_ORDER", s
    if is_initial_variant(a, b): return "MEDIUM", "INITIAL_EXPANSION", s
    if s["composite"] < 0.70: return "HIGH", "DIFFERENT_NAME", s
    # any real letter difference is at least MEDIUM, however high the score
    first_letter_changed = len(x) == len(y) and any(p != q and p[0] != q[0] for p, q in zip(x, y))
    return "MEDIUM", "POSSIBLY_DIFFERENT_NAME" if first_letter_changed else "SPELLING_VARIATION", s

def compare_dob(a, b):
    da, db = a.get("dob"), b.get("dob")
    ya = int(da[:4]) if da else a.get("yob"); yb = int(db[:4]) if db else b.get("yob")
    if da and db:
        if da == db: return None
        swapped = da[:4] == db[:4] and da[5:7] == db[8:] and da[8:] == db[5:7]
        return "HIGH", "DAY_MONTH_SWAPPED" if swapped else "DIFFERENT_DATE", da, db
    if not ya or not yb: return None
    if ya != yb: return "HIGH", "DIFFERENT_YEAR", da or str(ya), db or str(yb)
    if bool(da) != bool(db): return "LOW", "YEAR_ONLY_ON_ONE", da or str(ya), db or str(yb)
    return None

def detect(docs):
    """docs: [{id, type, fields}] -> list of conflicts."""
    out = []
    for a, b in combinations(docs, 2):
        fa, fb = a["fields"], b["fields"]
        def add(field, va, vb, sev, cat, score, detail=None):
            out.append({"field": field, "doc_a": a, "doc_b": b, "val_a": va, "val_b": vb,
                        "severity": sev, "category": cat, "score": score, "scores": detail})
        for field in ("full_name", "father_name"):
            if fa.get(field) and fb.get(field):
                r = compare_names(fa[field], fb[field])
                if r:
                    sev, cat = r[0], r[1]
                    # The trained model may only add caution, never remove it.
                    if sev == "MEDIUM" and cat != "POSSIBLY_DIFFERENT_NAME":
                        from . import namemodel
                        if (namemodel.probability_different(fa[field], fb[field]) or 0) > 0.5:
                            cat = "POSSIBLY_DIFFERENT_NAME"
                    add(field, fa[field], fb[field], sev, cat, r[2]["composite"], r[2])
        r = compare_dob(fa, fb)
        if r: add("dob", r[2], r[3], r[0], r[1], 0.0)
        ga, gb = fa.get("gender"), fb.get("gender")
        if ga and gb and ga != gb: add("gender", ga, gb, "HIGH", "DIFFERENT_GENDER", 0.0)
    return out
