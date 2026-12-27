"""What a task needs, set against the documents held. Only statements with a stored source are made; the accepted
lists change, so each checklist links to the official page."""
from . import analyze, rag

GOALS = ("check", "passport")
ADVISOR = "https://portal2.passportindia.gov.in/AppOnlineProject/docAdvisor/attachmentAdvFreshInp"
# from rag's "passport-dob" rule (instruction booklet)
DOB_PROOFS = ("birth", "marksheet", "pan", "voter", "dl")

def passport(docs, report):
    """[{item, status: have | attention | missing, note, documents}]"""
    usable = [d for d in docs if not d.get("needs_review")]
    born = max((d["fields"].get("dob") or "" for d in usable), default="")
    wrong = {d["id"]: {i["field"] for i in d["issues"] if i["status"] == "differs"} for d in report["documents"]}
    expired = {d["id"] for d in report["documents"] if d["expired"]}
    items = []

    def item(name, held, note, missing_note):
        good = [d for d in held if "dob" not in wrong.get(d["id"], ()) and d["id"] not in expired]
        status = "have" if good else "attention" if held else "missing"
        items.append({"item": name, "status": status, "note": note if held else missing_note,
                      "documents": [d["type"] for d in (good or held)]})

    late = born >= "2023-10-01"
    accepted = ("birth",) if late else DOB_PROOFS
    item("Proof of date of birth", [d for d in usable if d["type"] in accepted and d["fields"].get("dob")],
         "Born on or after 1 October 2023: only a birth certificate is accepted." if late else
         "The instruction booklet lists these kinds, subject to its conditions. It may be outdated.",
         "Add a birth certificate." if late else "Add a birth certificate, school certificate, PAN, voter ID or driving licence.")
    item("Proof of present address", [d for d in usable if d["fields"].get("address")],
         "These show an address. Check on the official list that the kind is accepted and the address is your present one.",
         "None of your documents shows an address that could be read.")
    for field, name in (("full_name", "Name is the same everywhere"), ("dob", "Date of birth is the same everywhere")):
        row = next((f for f in report["fields"] if f["field"] == field), None)
        if not row:
            items.append({"item": name, "status": "missing", "note": "Add at least two documents that show it.", "documents": []})
            continue
        odd = [c["type"] for c in row["values"] if c["status"] in ("differs", "undecided")]
        items.append({"item": name, "status": "attention" if odd else "have", "documents": odd,
                      "note": "These differ. Correct them or be ready to explain before applying." if odd else "No difference found."})
    return items

def add(goal, docs, report):
    if goal != "passport": return {**report, "goal": "check", "checklist": []}
    rule = next(c for c in rag.CHUNKS if c["id"] == "passport-dob")
    return {**report, "goal": goal, "checklist": passport(docs, report),
            "take": ["Originals and one set of self-attested photocopies", "Any extra document your passport office's page asks for"],
            "sources": [{"title": "Passport Seva document advisor", "url": ADVISOR},
                        {"title": "Passport instruction booklet", "url": rule["source"]}]}
