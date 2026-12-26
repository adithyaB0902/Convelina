"""Usage: PYTHONPATH=. python3 ml/measure.py ml/FILE.tsv [--misses]"""
import sys
from pathlib import Path
from app import rag

def run(path):
    rows = [l.split("\t") for l in Path(path).read_text().strip().splitlines()]
    hit = wrong = refused = 0; misses = []
    for q, want in rows:
        r = rag.ask(q); got = r["citations"][0]["id"] if r["answered"] else "none"
        if want == "none": refused += got == "none"
        else: hit += got == want; wrong += got not in (want, "none")
        if got != want: misses.append(f"  {want:18} got {got:18} {q}")
    n_in = sum(w != "none" for _, w in rows)
    print(f"{path}: {hit}/{n_in} answered correctly, {wrong} answered wrongly, "
          f"{n_in - hit - wrong} refused; off topic {refused}/{len(rows) - n_in} refused")
    return misses

if __name__ == "__main__":
    m = run(sys.argv[1])
    if "--misses" in sys.argv: print("\n".join(m))
