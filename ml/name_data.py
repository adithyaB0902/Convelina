"""Synthetic labelled name pairs. Train and test use separate name lists."""
import random

TRAIN = ("AJAY ADITHYA KAMESH SURESH RAMESH MAHESH PRIYA DIVYA LAKSHMI KARTHIK VIGNESH MEENA HARISH ANITHA NAVEEN GOKUL "
         "SANDEEP DEEPAK PRADEEP MOHAN ROHAN SWATHI SRIDHAR KEERTHANA VIJAY SANJAY SHALINI MALINI DINESH GANESH RAJESH "
         "MURUGAN SELVARAJ KRISHNAN PALANI SUNDARAM RAJENDRAN BALAJI VENKATESAN SHANMUGAM NATARAJAN GURUSAMY RAMASAMY").split()
TEST = ("ASWIN BHARATHI CHANDRU DHANUSH ESWARI GAYATHRI HEMALATHA INDUMATHI JAGADEESH KAVITHA LOKESH MANIKANDAN NITHYA "
        "PAVITHRA RAGHURAMAN SATHISH THILAGAVATHI UDHAYA YUVARAJ ZAHIRA ANNAMALAI CHIDAMBARAM ELANGOVAN MUTHUKUMAR "
        "PERUMAL SUBRAMANIAN THIRUMALAI VELAYUTHAM ARUMUGAM KALIYAPERUMAL").split()
SWAPS = [("TH","T"),("T","TH"),("SH","S"),("S","SH"),("EE","I"),("I","EE"),("OO","U"),("U","OO"),("V","W"),("A","AA"),
         ("AA","A"),("H",""),("K","KK"),("LL","L"),("N","NN"),("DH","D"),("Y","I")]

def spell(w, rng):
    options = [(a, b) for a, b in SWAPS if a in w[1:]]
    if options and rng.random() < 0.8:
        a, b = rng.choice(options); i = w.index(a, 1); return w[:i] + b + w[i + len(a):]
    i = rng.randrange(1, len(w))
    return rng.choice([w[:i] + w[i + 1:], w[:i] + w[i] + w[i:], w[:i] + rng.choice("AEIOU") + w[i + 1:]])

def pair(names, label, rng):
    a, b, c = rng.sample(names, 3)
    base = rng.choice([[a], [a, b], [a, b]])
    if label == "FORMATTING":
        x = " ".join(base)
        y = rng.choice([x.title(), ". ".join(base), "  ".join(base), "SHRI " + x, x.lower()])
    elif label == "WORD_ORDER":
        base = [a, b]; x, y = f"{a} {b}", f"{b} {a}"
    elif label == "INITIAL_EXPANSION":
        base = [a, b]; x = f"{a} {b}"
        y = rng.choice([f"{a} {b[0]}", f"{b[0]} {a}", f"{a[0]} {b}", a, f"{b[0]}.{a}", f"{a} {b} {c[0]}"])
    elif label == "SPELLING_VARIATION":
        j = max(range(len(base)), key=lambda i: len(base[i]))
        new = spell(base[j], rng)
        if new == base[j]: new = base[j] + base[j][-1]
        x = " ".join(base); y = " ".join(new if i == j else t for i, t in enumerate(base))
    else:
        d, e = rng.sample([n for n in names if n not in (a, b)], 2)
        similar = sorted((n for n in names if n != a), key=lambda n: -sum(p == q for p, q in zip(n[::-1], a[::-1])))[:3]
        x, y = rng.choice([(f"{a} {b}", f"{d} {b}"), (f"{a} {c[0]}", f"{rng.choice(similar)} {c[0]}"),
                           (f"{a} {b}", f"{d} {e}"), (a, d), (f"{a} {b}", f"{a} {d}"), (a, rng.choice(similar))])
    return (x, y) if rng.random() < 0.5 else (y, x)

def dataset(names, per_class, seed):
    from app.namemodel import CLASSES
    rng = random.Random(seed)
    return [(*pair(names, c, rng), c) for c in CLASSES for _ in range(per_class)]
