"""Looks at all of a person's documents together: which detail is probably right, which documents differ from it,
which are expired, and what to do for each. It suggests; the issuing authority decides."""
import re
from datetime import date
from . import matching, plan, rag

FIELDS = ("full_name", "father_name", "mother_name", "spouse_name", "dob", "gender", "place_of_birth", "address", "mobile", "email", "blood_group")
CONTACT = ("address", "mobile", "email")      # these change over time, so a difference is not a mistake in itself
NAMES = ("full_name", "father_name", "mother_name", "spouse_name", "place_of_birth")
# Documents usually relied on as proof for each detail, strongest first. A project heuristic, not a legal ruling.
PROOF = {"full_name": ("marksheet", "passport"), "father_name": ("marksheet", "birth"), "mother_name": ("birth", "marksheet", "passport"),
         "dob": ("marksheet", "birth"), "gender": ("birth",), "place_of_birth": ("birth", "passport"),
         "address": ("aadhaar", "passport", "voter"), "spouse_name": (), "mobile": (), "email": (), "blood_group": ()}
ORDER = plan.ORDER
PROOF_NAMES = {"marksheet": "Class 10 mark sheet", "birth": "birth certificate", "passport": "passport", "aadhaar": "Aadhaar", "voter": "voter ID"}

def value(doc, field):
    f = doc["fields"]
    if field == "dob": return f.get("dob") or (str(f["yob"]) if f.get("yob") else "")
    return f.get(field) or ""

def address_words(s):
    short = {"STREET": "ST", "ROAD": "RD", "NUMBER": "NO", "DISTRICT": "DIST", "NAGAR": "NGR"}
    return {short.get(w, w) for w in re.findall(r"[A-Z0-9]+", s.upper())} - {"NO", "PIN", "PINCODE", "INDIA"}

def compare(field, shown, right):
    """'same', 'format' (only spacing, order or punctuation), or 'differs', with the reason."""
    if " ".join(shown.upper().split()) == " ".join(right.upper().split()): return "same", None
    if field == "address":
        pins = [re.findall(r"(?<!\d)[1-9]\d{5}(?!\d)", s.replace(" ", " ")) for s in (shown, right)]
        if pins[0] and pins[1] and pins[0][-1] != pins[1][-1]: return "differs", "DIFFERENT_PIN"
        a, b = address_words(shown), address_words(right)
        return ("format", "FORMATTING") if len(a & b) / max(len(a | b), 1) >= 0.6 else ("differs", "DIFFERENT_ADDRESS")
    if field == "dob":
        if len(shown) == 4 or len(right) == 4:
            return ("format", "YEAR_ONLY_ON_ONE") if shown[:4] == right[:4] else ("differs", "DIFFERENT_YEAR")
        r = matching.compare_dob({"dob": shown}, {"dob": right})
        return "differs", r[1]
    if field == "gender": return "differs", "DIFFERENT_GENDER"
    if field == "mobile":
        a, b = (re.sub(r"\D", "", v)[-10:] for v in (shown, right))
        return ("format", "FORMATTING") if a == b else ("differs", "DIFFERENT_NUMBER")
    if field == "email":
        return ("same", None) if shown.strip().lower() == right.strip().lower() else ("differs", "DIFFERENT_EMAIL")
    if field == "blood_group": return "differs", "DIFFERENT_BLOOD_GROUP"
    r = matching.compare_names(shown, right)
    if r is None: return "same", None
    return ("format" if r[1] in ("FORMATTING", "WORD_ORDER") else "differs"), r[1]

def severity(field, a, b, status):
    if status == "same": return None
    if field in NAMES[:4]:
        r = matching.compare_names(a, b)
        return r[0] if r else None
    if field == "dob":
        return "LOW" if status == "format" else matching.compare_dob({"dob": a}, {"dob": b})[0]
    if status == "format" or field in ("mobile", "email"): return "LOW"
    return "MEDIUM" if field in ("address", "place_of_birth") else "HIGH"

def matrix(docs):
    """Every detail against every document, including the ones found on only one or on none."""
    rows = []
    for field in FIELDS:
        cells = {d["id"]: value(d, field) for d in docs if value(d, field)}
        values = list(cells.values())
        seen = {compare(field, x, y)[0] for i, x in enumerate(values) for y in values[i + 1:]}
        state = "none" if not values else "single" if len(values) == 1 else "differs" if "differs" in seen else "format" if "format" in seen else "same"
        rows.append({"field": field, "state": state, "cells": cells})
    return rows

def suggest(field, docs, chosen):
    """The value to treat as right, and why. (None, reason) when the person has to decide."""
    have = [(d, value(d, field)) for d in docs if value(d, field)]
    if chosen: return chosen, "you chose it"
    order = PROOF[field]
    if field == "dob" and any(v >= "2023-10-01" for _, v in have): order = ("birth",)
    for kind in order:
        for d, v in have:
            if d["type"] == kind: return v, f"it is on the {PROOF_NAMES[kind]}"
    # no proof document: take the value that clearly more documents agree on
    groups = []
    for d, v in have:
        g = next((g for g in groups if compare(field, v, g[0])[0] != "differs"), None)
        g.append(v) if g else groups.append([v])
    groups.sort(key=len, reverse=True)
    if len(groups) == 1: return groups[0][0], "all documents that show it agree"
    if len(groups[0]) > len(groups[1]): return groups[0][0], f"{len(groups[0])} of {len(have)} documents show it"
    return None, "the documents are evenly split"

def run(docs, chosen=None):
    """docs: [{id, type, fields, needs_review}] -> report."""
    chosen = chosen or {}
    usable = sorted((d for d in docs if not d.get("needs_review")), key=lambda d: ORDER.index(d["type"]))
    today = date.today().isoformat()
    fields, issues = [], {d["id"]: [] for d in usable}
    for field in FIELDS:
        have = [d for d in usable if value(d, field)]
        if len(have) < 2: continue
        right, why = suggest(field, usable, chosen.get(field))
        cells = []
        for d in have:
            v = value(d, field)
            status, reason = compare(field, v, right) if right else ("undecided", None)
            cells.append({"id": d["id"], "type": d["type"], "value": v, "status": status, "reason": reason})
            if status in ("differs", "format"):
                issues[d["id"]].append({"field": field, "from": v, "to": right, "status": status, "reason": reason})
        if right is None and all(compare(field, c["value"], cells[0]["value"])[0] == "same" for c in cells): continue
        warn = None
        if any(c["reason"] == "DIFFERENT_NAME" for c in cells):
            warn = "A very different name. Check it is the same person. A real change of name may need a Gazette notification."
        elif field == "address" and any(c["status"] == "differs" for c in cells):
            warn = "An old address is not a mistake. Update a document only if you need it to show where you live now."
        elif field in CONTACT and any(c["status"] == "differs" for c in cells):
            warn = "An old number or email is not a mistake in the document. Make sure the one linked for one-time passwords is current."
        fields.append({"field": field, "suggested": right, "why": why, "warning": warn, "values": cells,
                       "choices": list(dict.fromkeys(c["value"] for c in cells)),
                       "agree": all(c["status"] == "same" for c in cells)})

    out = []
    for d in usable:
        found = issues[d["id"]]
        expiry = d["fields"].get("expiry")
        expired = bool(expiry and expiry < today)
        wrong = [i for i in found if i["status"] == "differs" and i["field"] not in CONTACT]
        status = "change" if wrong else "renew" if expired else "check" if found else "ok"
        g = rag.GUIDE_BY_ID[d["type"]]
        rules = []
        for i in wrong:
            if i["field"] in plan.FIELDS:
                rid = plan.rule_for(d["type"], i["field"], i["from"], i["to"])
                if rid and rid not in rules: rules.append(rid)
        proof = sorted({c["type"] for f in fields for c in f["values"] if c["status"] == "same" and c["id"] != d["id"]
                        and any(i["field"] == f["field"] for i in wrong)}, key=ORDER.index)
        chunks = {c["id"]: c for c in rag.CHUNKS}
        out.append({"id": d["id"], "type": d["type"], "status": status, "issues": found, "expiry": expiry, "expired": expired,
                    "proof": proof, "steps": g["steps"] if status in ("change", "renew") else [],
                    "carry": g["carry"] if status in ("change", "renew") else [], "do": g["do"], "dont": g["dont"],
                    "portal": g["links"][0] if g["links"] else None,
                    "rules": [{k: chunks[r][k] for k in ("id", "title", "text", "source", "source_type")} for r in rules]})
    stale = {d["id"] for d in out if d["status"] in ("change", "renew")}
    for d in out:       # never offer as proof a document that has to be changed itself
        d["proof"] = [c["type"] for c in usable if c["id"] not in stale and c["type"] in d["proof"]][:3]
    return {"compared": len(usable), "unread": [d["type"] for d in docs if d.get("needs_review")], "fields": fields, "documents": out,
            "documents_read": [{"id": d["id"], "type": d["type"]} for d in usable], "matrix": matrix(usable),
            "to_change": [d["type"] for d in out if d["status"] in ("change", "renew")]}
