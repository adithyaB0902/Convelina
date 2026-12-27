"""The consistency report as a PDF. It holds what the screen shows; it is not a certificate."""
import io
from datetime import date
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle

LABEL = {"full_name": "Name", "father_name": "Father's name", "mother_name": "Mother's name", "spouse_name": "Husband or wife",
         "dob": "Date of birth", "gender": "Gender", "place_of_birth": "Place of birth", "address": "Address", "mobile": "Mobile", "email": "Email", "blood_group": "Blood group",
         "aadhaar": "Aadhaar", "pan": "PAN", "passport": "Passport", "marksheet": "Class 10 mark sheet", "epfo": "EPFO",
         "voter": "Voter ID", "dl": "Driving licence", "birth": "Birth certificate", "bank": "Bank passbook", "community": "Community certificate"}
CELL = {"same": "Matches", "format": "Written differently", "differs": "Differs", "undecided": "You decide"}
STATUS = {"change": "Needs a change", "renew": "Expired: renew", "check": "Check this", "ok": "No change needed"}
HELD = {"have": "Have", "attention": "Needs attention", "missing": "Missing"}

def printable(s):
    try: str(s).encode("cp1252")
    except UnicodeEncodeError: return "(in another script: see the app)"
    return str(s)

def render(r, edited):
    """r: analyze.run() plus goals.add(); edited: {document type: [fields the person typed]}."""
    out, st = io.BytesIO(), getSampleStyleSheet()
    p = lambda text, style="BodyText": Paragraph(escape(printable(text)), st[style])
    def table(rows, widths):
        t = Table([[p(c) for c in row] for row in rows], colWidths=widths, hAlign="LEFT")
        t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.lightgrey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        return t
    flow = [p("Document consistency report", "Title"), p(f"Made on {date.today().isoformat()} from {r['compared']} documents. "
            "These are suggestions from the documents given, not a certificate. The issuing office decides."),
            p("Change needed in: " + ", ".join(LABEL[t] for t in r["to_change"]) if r["to_change"] else
              "No document needs a change." if r["compared"] > 1 else "Not enough documents to compare.", "Heading2")]
    if r["unread"]: flow.append(p("Not compared (unclear scan): " + ", ".join(LABEL[t] for t in r["unread"])))
    if edited:
        flow.append(p("Typed or corrected by the person, not read from the file: " +
                      "; ".join(f"{LABEL[t]} ({', '.join(LABEL.get(k, k).lower() for k in v)})" for t, v in edited.items())))
    if r["checklist"]:
        flow += [p("Passport checklist", "Heading2"),
                 table([[i["item"], HELD[i["status"]], i["note"] + (" " + ", ".join(LABEL[d] for d in i["documents"]) if i["documents"] else "")]
                        for i in r["checklist"]], [140, 75, 268]),
                 p("Also take: " + "; ".join(r["take"]) + ".")]
        flow += [p(f"{s['title']}: {s['url']}") for s in r["sources"]]
    for f in r["fields"]:
        flow += [p(LABEL[f["field"]], "Heading3"), table([[LABEL[c["type"]], c["value"], CELL[c["status"]]] for c in f["values"]], [130, 253, 100])]
        if f["suggested"] and not f["agree"]: flow.append(p(f"Treated as correct: {f['suggested']} ({f['why']})."))
        if f["warning"]: flow.append(p(f["warning"]))
    for state, title in (("single", "Only on one document, so not compared"), ("none", "Not found on any document")):
        names = [LABEL[m["field"]] for m in r["matrix"] if m["state"] == state]
        if names: flow.append(p(f"{title}: {', '.join(names)}."))
    flow.append(p("What to do", "Heading2"))
    for d in r["documents"]:
        flow.append(p(f"{LABEL[d['type']]}: {STATUS[d['status']]}", "Heading3"))
        if d["expired"]: flow.append(p(f"Validity ended on {d['expiry']}."))
        if d["proof"]: flow.append(p("Take as proof: " + ", ".join(LABEL[t] for t in d["proof"])))
        flow += [p(f"{n}. {s}") for n, s in enumerate(d["steps"], 1)]
        if d["carry"]: flow.append(p("Carry: " + "; ".join(d["carry"])))
        if d["status"] != "ok" and d["portal"]: flow.append(p(f"Official website: {d['portal']['url']}"))
    SimpleDocTemplate(out, pagesize=A4, leftMargin=56, rightMargin=56, topMargin=48, bottomMargin=40,
                      title="Document consistency report").build(flow)
    return out.getvalue()
