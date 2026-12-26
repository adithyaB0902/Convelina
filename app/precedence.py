"""The report's Table 4.2 as data. It is a project heuristic, not a legal ruling, and the UI says so."""
NOTE = "Suggested reference from the project's precedence matrix. The receiving authority decides."

def arbitrate(field, category, severity, uploaded_types, dob=None):
    if field == "dob" and dob and dob >= "2023-10-01":
        return {"reference": None, "basis": "Birth certificate (only passport proof for births from 1 October 2023)", "note": NOTE}
    if field == "dob":
        order, basis = ["marksheet", "birth"], "Class 10 certificate or municipal birth certificate"
    elif field == "full_name" and severity == "HIGH":
        return {"reference": None, "basis": "Official Gazette notification (major name change)", "note": NOTE}
    elif field == "full_name":
        order, basis = ["marksheet", "passport"], "Class 10 certificate or passport"
    elif field == "father_name":
        order, basis = ["marksheet"], "Class 10 marks card or birth certificate"
    else:
        order, basis = [], "No rule defined for this field; manual review"
    ref = next((t for t in order if t in uploaded_types), None)
    return {"reference": ref, "basis": basis, "note": NOTE if ref or not order else
            "The reference document has not been uploaded. " + NOTE}
