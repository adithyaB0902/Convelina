import io
from xml.sax.saxutils import escape
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing

TEMPLATES = {
    "one_and_same": "Declaration that two records refer to one person",
    "name_declaration": "Declaration of correct name",
    "epfo_joint": "Worksheet for EPFO joint declaration",
}
LABEL = {"aadhaar": "Aadhaar card", "pan": "PAN card", "passport": "passport", "marksheet": "Class 10 mark sheet",
         "epfo": "EPFO member profile", "full_name": "name", "father_name": "father's name", "dob": "date of birth", "gender": "gender"}

class TemplateError(Exception):
    pass

def build_text(template, conflict, answers):
    """conflict: {field, severity, category, val_a, val_b, type_a, type_b}."""
    if template not in TEMPLATES: raise TemplateError("Unknown template")
    need = ["declarant_name", "parent_name", "address", "place", "correct_value"]
    ans = {k: str(answers.get(k, "")).strip() for k in need}
    missing = [k.replace("_", " ") for k, v in ans.items() if not v]
    if missing: raise TemplateError("Please fill in: " + ", ".join(missing))
    if any(len(v) > 300 for v in ans.values()): raise TemplateError("An entry is too long")
    if ans["correct_value"] not in (conflict["val_a"], conflict["val_b"]):
        raise TemplateError("The correct value must be one of the two values on your documents")
    if template == "one_and_same" and (conflict["field"] not in ("full_name", "father_name")
                                       or conflict["severity"] == "HIGH" or conflict["category"] == "POSSIBLY_DIFFERENT_NAME"):
        raise TemplateError("A one-and-the-same-person declaration does not fit this mismatch. "
                            "Submit it for officer review; a date correction or Gazette notification may be needed")
    f, a, b = LABEL[conflict["field"]], LABEL[conflict["type_a"]], LABEL[conflict["type_b"]]
    other = conflict["val_b"] if ans["correct_value"] == conflict["val_a"] else conflict["val_a"]
    body = [f"I, {ans['declarant_name']}, child/spouse of {ans['parent_name']}, residing at {ans['address']}, state as follows:",
            f"1. My {a} shows my {f} as \"{conflict['val_a']}\".",
            f"2. My {b} shows my {f} as \"{conflict['val_b']}\"."]
    if template == "one_and_same":
        body.append(f"3. Both entries refer to me, one and the same person. The correct {f} is \"{ans['correct_value']}\".")
    else:
        body.append(f"3. The correct {f} is \"{ans['correct_value']}\". I request that the entry \"{other}\" be corrected, "
                    "subject to the documents and procedure required by the issuing authority.")
    body += ["4. The statements above are true to the best of my knowledge and belief.",
             f"Place: {ans['place']}        Date: ______________",
             "Signature of declarant: ______________________",
             "Sworn / attested before me (Notary or Magistrate): ______________________"]
    return TEMPLATES[template], body

def render_pdf(title, body, qr, affidavit_id):
    out = io.BytesIO()
    st = getSampleStyleSheet()
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=56, rightMargin=56, topMargin=48, bottomMargin=40,
                            title=title, invariant=1)
    w = QrCodeWidget(qr, barLevel="M")
    x0, y0, x1, y1 = w.getBounds()
    size = 250
    d = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0]); d.add(w)
    flow = [Paragraph("DRAFT - not sworn, not a government document", st["Italic"]), Paragraph(escape(title), st["Title"])]
    for line in body:
        flow += [Paragraph(escape(line), st["BodyText"]), Spacer(1, 7)]
    flow += [Spacer(1, 10), d, Paragraph(f"Draft ID {affidavit_id}. The QR code holds an Ed25519 seal over this draft's "
             "details. It shows origin and integrity only; it is not notarisation.", st["Italic"])]
    doc.build(flow)
    return out.getvalue()
