"""Extra training pairs from real Indian given names.
Names: hf://datasets/swami93/indian-names-1.5M (MIT licence), a 180 KB sample saved as hf_names.txt.
Labels are made by rule, not by a person: names whose consonants differ are treated as different people."""
import random, re
from collections import defaultdict
from pathlib import Path
from app import matching

NAMES = (Path(__file__).parent / "hf_names.txt").read_text().split()

def skeleton(w):
    """Consonants only, with common romanisation habits removed (TH=T, W=V, doubles)."""
    w = w.replace("W", "V").replace("Z", "S")
    w = re.sub(r"[AEIOUYH]", "", w)
    return re.sub(r"(.)\1+", r"\1", w)

def lookalikes():
    """Pairs that are one or two letters apart but have different consonants, e.g. MANOJ and MANO."""
    groups = defaultdict(list)
    for n in NAMES: groups[n[:3]].append(n)
    out = []
    for g in groups.values():
        for i, a in enumerate(g):
            for b in g[i + 1:]:
                if abs(len(a) - len(b)) <= 3 and skeleton(a) != skeleton(b) and matching.levenshtein_ratio(a, b) >= 0.6:
                    out.append((a, b))
    return out

def vary(w, rng):
    """A different spelling of the same name: vowels, H and doubled letters change, consonants do not."""
    swaps = [("TH", "T"), ("T", "TH"), ("SH", "S"), ("DH", "D"), ("EE", "I"), ("I", "EE"), ("OO", "U"), ("U", "OO"), ("V", "W"),
             ("A", "AA"), ("AA", "A"), ("Y", "I"), ("I", "Y")]
    opts = [w[:1] + w[1:].replace(a, b, 1) for a, b in swaps if a in w[1:]]
    i = rng.randrange(1, len(w))
    opts += [w[:i] + w[i] + w[i:]] + ([w[:i] + w[i + 1:]] if w[i] in "AEIOUH" else [])
    opts = [o for o in opts if o != w and skeleton(o) == skeleton(w)]
    return rng.choice(opts) if opts else w + w[-1]

def pairs(n_each, seed):
    rng = random.Random(seed)
    near = lookalikes(); rng.shuffle(near)
    out = []
    for a, b in near[:n_each]:
        other = rng.choice(NAMES)
        tail = rng.choice([[], [other], [other[0]]])
        x, y = " ".join([a] + tail), " ".join([b] + tail)
        out.append((x, y, "DIFFERENT") if rng.random() < .5 else (y, x, "DIFFERENT"))
    for _ in range(n_each):
        a, b = rng.sample(NAMES, 2)
        tail = [b] if rng.random() < .6 else []
        x, y = " ".join([a] + tail), " ".join([vary(a, rng)] + tail)
        out.append((x, y, "SPELLING_VARIATION"))
    return out
