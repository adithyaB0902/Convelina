"""Held-out questions that were not used to build the index or the guard. Extend this set and re-measure."""
import sys; from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import rag
IN = {"my aadhaar has only my initial, how to get the full father name": "uidai-minor", "surname missing in aadhaar": "uidai-minor",
 "totally new name in aadhaar, what is needed": "uidai-major", "PAN shows wrong birth date": "pan-cr01",
 "my PF account name is misspelt": "epfo-self", "birth proof documents for a passport application": "passport-dob",
 "name change for passport after wedding": "passport-name", "is this draft accepted by government": "draft-status",
 "DOB wrong on aadhaar how many chances": "uidai-limits", "aadhaar-la peru thappa irukku, enna panradhu": "uidai-minor"}
OUT = ["how to get a voter id", "train ticket name correction", "change name on school transfer certificate", "what is GST",
 "how to open a bank account", "aadhaar pvc card price", "how to link aadhaar with mobile number", "passport police verification status",
 "pan card lost what to do", "how to get a passport appointment slot"]
if __name__ == "__main__":
    hit = wrong = 0
    for q, c in IN.items():
        r = rag.ask(q); got = r["citations"][0]["id"] if r["answered"] else None
        hit += got == c; wrong += got not in (None, c)
    leaks = [q for q in OUT if rag.ask(q)["answered"]]
    print(f"in scope: {hit}/{len(IN)} correct, {wrong} wrong rule, {len(IN)-hit-wrong} refused")
    print(f"out of scope: {len(OUT)-len(leaks)}/{len(OUT)} refused; wrongly answered: {leaks}")
