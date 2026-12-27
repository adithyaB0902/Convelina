"""Turns the user's chosen correct details into an ordered list of corrections."""
from . import matching, rag

ORDER = ["birth", "marksheet", "aadhaar", "pan", "voter", "dl", "bank", "community", "epfo", "passport"]     # reference record first, dependants after
FIELDS = ("full_name", "father_name", "dob")

def rule_for(doc, field, shown, correct):
    if doc == "aadhaar":
        if field == "dob": return "uidai-dob"
        r = matching.compare_names(shown, correct)
        return "uidai-major" if r and r[0] == "HIGH" else "uidai-minor"
    if doc == "pan": return "pan-cr01"
    if doc == "epfo": return "epfo-self"
    if doc == "passport":
        if field != "dob": return "passport-name"
        return "passport-dob-2023" if correct >= "2023-10-01" else "passport-dob"
    return "cbse" if doc == "marksheet" else None

def build(docs, correct):
    """docs: [{type, fields}], correct: {field: value}. Returns steps."""
    chunks = {c["id"]: c for c in rag.CHUNKS}
    steps = []
    for d in sorted(docs, key=lambda d: ORDER.index(d["type"])):
        changes, rules = [], []
        for f in FIELDS:
            want, shown = (correct.get(f) or "").strip(), d["fields"].get(f) or ""
            if not want or not shown or want == shown: continue
            if " ".join(want.upper().split()) == " ".join(shown.upper().split()): continue     # only capitals or spacing differ
            changes.append({"field": f, "from": shown, "to": want})
            rid = rule_for(d["type"], f, shown, want)
            if rid and rid not in rules: rules.append(rid)
        if changes:
            g = rag.GUIDE_BY_ID[d["type"]]
            fixed = {c["field"]: c["to"] for c in changes}
            values = {k: fixed.get(k, d["fields"].get(k)) for k in (*FIELDS, "gender") if fixed.get(k, d["fields"].get(k))}
            steps.append({"document": d["type"], "changes": changes, "todo": g["steps"], "carry": g["carry"], "values": values, "portal": g["links"][0],
                          "rules": [{k: chunks[r][k] for k in ("id", "title", "text", "source", "source_type")} for r in rules]})
    return steps
