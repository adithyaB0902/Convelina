"""Field accuracy on fictional scans. These are flat rendered images, NOT photographs of real cards."""
import random, sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import ingest, parsers
from ml import samples

def run(seed=7, people=4):
    rng = random.Random(seed); res = {}
    for _ in range(people):
        p = samples.person(rng)
        for kind in [k for k in parsers.DOC_TYPES if k not in ("bank", "community")]:      # no drawn samples for these two
            lines, truth = samples.lines_for(kind, p)
            for dmg in samples.DAMAGE:
                data = samples.render(lines, dmg, rng, rng.choice(samples.FONTS))
                _, got, conf, review = ingest.process(bytearray(data), kind)
                for k, v in truth.items():
                    ok = str(got.get(k) or "").upper() == v.upper()
                    for key in (("damage", dmg), ("type", kind)):
                        r = res.setdefault(key, [0, 0, 0])
                        r[0] += ok; r[1] += 1; r[2] += (not ok and not review)    # wrong AND not sent to review
    return res

if __name__ == "__main__":
    res = run(int(sys.argv[1]) if len(sys.argv) > 1 else 7)
    for (group, name), (ok, n, silent) in sorted(res.items()):
        print(f"{group:7} {name:10} correct {ok/n:6.1%}  wrong-without-warning {silent/n:6.1%}  (n={n})")
