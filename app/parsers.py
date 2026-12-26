"""Layout heuristics per document class. Input is OCR text; output never contains a full Aadhaar number."""
import re
from datetime import date
from .masking import mask_aadhaar

DOC_TYPES = ("aadhaar", "pan", "passport", "marksheet", "epfo", "voter", "dl", "birth")
_DATE = re.compile(r"(?<!\d)(\d{1,2})\s*[/\-.]\s*(\d{1,2})\s*[/\-.]\s*(\d{4})(?!\d)")
_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")

def parse_date(s):
    """Indian documents are day-first."""
    for rx, order in ((_DATE, (3, 2, 1)), (_ISO, (1, 2, 3))):
        m = rx.search(s or "")
        if m:
            try: return date(*(int(m[i]) for i in order)).isoformat()
            except ValueError: return None
    return None

def classify(text):
    t = text.upper()
    if "BIRTH CERTIFICATE" in t or "CERTIFICATE OF BIRTH" in t: return "birth"
    if "ELECTION COMMISSION" in t or "ELECTOR" in t: return "voter"
    if "DRIVING LICEN" in t: return "dl"
    if "P<IND" in t or "REPUBLIC OF INDIA" in t: return "passport"
    if "PERMANENT ACCOUNT" in t or "INCOME TAX" in t: return "pan"
    if re.search(r"\bUAN\b", t) or "PROVIDENT FUND" in t: return "epfo"
    if "SECONDARY" in t or "MARKS" in t or "BOARD OF" in t: return "marksheet"
    if "AADHAAR" in t or "UNIQUE IDENTIFICATION" in t or re.search(r"\d{4} \d{4} \d{4}", t): return "aadhaar"
    return None

def _clean_name(s):
    s = re.sub(r"[^A-Za-z .'\u0900-\u097F]", " ", s or "")
    return re.sub(r"\s+", " ", s).strip(" .'")

def _labelled(lines, *labels):
    """Value after 'Label:' on the same line, or on the next line when the label stands alone."""
    for label in labels:
        for i, line in enumerate(lines):
            m = re.match(rf"\s*(?:{label})\s*(?:[:\-/]\s*(.*))?$", line, re.I)
            if m:
                if m[1] and m[1].strip(): return m[1].strip()
                if i + 1 < len(lines): return lines[i + 1].strip()
    return ""

def _mrz_check(s, digit):
    val = lambda c: 0 if c == "<" else int(c) if c.isdigit() else ord(c) - 55
    return digit.isdigit() and sum(val(c) * (7, 3, 1)[i % 3] for i, c in enumerate(s)) % 10 == int(digit)

def parse_mrz(lines):
    """ICAO Doc 9303 TD3. Returns fields only when both MRZ lines are found."""
    packed = [l.replace(" ", "").upper() for l in lines]
    for i, l1 in enumerate(packed[:-1]):
        l2 = packed[i + 1]
        if not (l1.startswith("P<") and len(l2) >= 28): continue
        surname, _, given = l1[5:].partition("<<")
        # OCR often reads the '<' filler as K/L/C; cut a trailing run of filler look-alikes.
        given = re.split(r"<<|[KLC<]{4,}", given)[0]
        out = {"full_name": _clean_name(f"{given.replace('<', ' ')} {surname.replace('<', ' ')}"),
               "document_number": l2[:9].replace("<", ""), "warnings": []}
        yymmdd = l2[13:19]
        if yymmdd.isdigit():
            yy = int(yymmdd[:2]); century = 2000 if yy <= date.today().year % 100 else 1900
            out["dob"] = parse_date(f"{century+yy}-{yymmdd[2:4]}-{yymmdd[4:]}")
        out["gender"] = {"M": "MALE", "F": "FEMALE"}.get(l2[20:21], "")
        if not _mrz_check(l2[:9], l2[9]) or not _mrz_check(yymmdd, l2[19]):
            out["warnings"].append("MRZ check digit failed")
        return out
    return {}

def parse(text, doc_type):
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    f = {"full_name": "", "dob": None, "yob": None, "father_name": "", "gender": "", "document_number": "", "warnings": []}
    f["full_name"] = _clean_name(_labelled(lines, r"name of (?:the )?(?:candidate|student|member|holder)",
                                           r"(?:candidate|student|member)(?:'s)? name", r"elector'?s? name", r"name of (?:the )?child", r"given name\(?s?\)?", r"name"))
    f["father_name"] = _clean_name(_labelled(lines, r"father'?s?\s*/?\s*(?:husband'?s?\s*)?name",
                                             r"(?:father|guardian)'?s? name", r"son\s*/\s*daughter\s*/\s*wife of", r"name of (?:the )?father"))
    f["dob"] = parse_date(_labelled(lines, r"date of birth", r"d\.?o\.?b\.?"))
    g = re.search(r"\b(FEMALE|MALE|TRANSGENDER)\b", text, re.I)
    f["gender"] = g[1].upper() if g else ""

    if doc_type == "aadhaar":
        m = re.search(r"\b[SDWC]\s*/\s*O\s*[:\-]?\s*([A-Za-z .]+)", text)
        if m and not f["father_name"]: f["father_name"] = _clean_name(m[1])
        y = re.search(r"(?:year of birth|yob)\s*[:\-]?\s*((?:19|20)\d\d)", text, re.I)
        if y and not f["dob"]: f["yob"] = int(y[1])
        idx = next((i for i, l in enumerate(lines) if re.search(r"DOB|date of birth|year of birth", l, re.I)), None)
        if idx is not None:
            if not f["dob"]: f["dob"] = parse_date(lines[idx])
            if not f["full_name"] and idx > 0:
                for cand in reversed(lines[:idx]):
                    if not re.search(r"government|india|father|[sdwc]/o|authority", cand, re.I) and len(_clean_name(cand)) > 2:
                        f["full_name"] = _clean_name(cand); break
        n = re.search(r"(?<!\d)\d{4}\s?\d{4}\s?(\d{4})(?!\d)", text)
        if n: f["document_number"] = "XXXX-XXXX-" + n[1]
    elif doc_type == "pan":
        n = re.search(r"\b[A-Z]{3}[ABCFGHLJPT][A-Z]\d{4}[A-Z]\b", text)   # format check only
        if n: f["document_number"] = n[0]
        else: f["warnings"].append("PAN number not read in a valid format")
        f["dob"] = f["dob"] or parse_date(text)
        if not f["full_name"]:  # unlabelled older layout: name, father's name, date
            start = next((i for i, l in enumerate(lines) if re.search(r"income tax", l, re.I)), -1)
            names = [l for l in lines[start + 1:] if re.fullmatch(r"[A-Z .]{3,}", l)
                     and not re.search(r"GOVT|INDIA|DEPARTMENT|ACCOUNT", l)]
            if names: f["full_name"] = _clean_name(names[0])
            if len(names) > 1 and not f["father_name"]: f["father_name"] = _clean_name(names[1])
    elif doc_type == "passport":
        surname = _clean_name(_labelled(lines, r"surname"))
        if surname and surname.upper() not in f["full_name"].upper():
            f["full_name"] = f"{f['full_name']} {surname}".strip()
        mrz = parse_mrz(lines)
        f["warnings"] += mrz.pop("warnings", [])
        for k, v in mrz.items():       # printed labels win for the name; MRZ fills gaps
            if v and not f.get(k): f[k] = v
        if mrz.get("dob") and f["dob"] != mrz["dob"]:
            f["warnings"].append("Printed date of birth and MRZ disagree")
    elif doc_type == "voter":
        n = re.search(r"(?<![A-Z])[A-Z]{3}\d{7}(?!\d)", text)
        if n: f["document_number"] = n[0]
    elif doc_type == "dl":
        n = re.search(r"\b[A-Z]{2}[- ]?\d{2}[- ]?(?:19|20)\d{2}\d{7}\b", text)
        if n: f["document_number"] = n[0]
    elif doc_type == "birth":
        n = re.search(r"registration n(?:o|umber)\.?\s*[:\-]?\s*([A-Z0-9/\-]{4,20})", text, re.I)
        if n: f["document_number"] = n[1]
    elif doc_type == "epfo":
        u = re.search(r"\bUAN\b\D{0,12}(\d{12})(?!\d)", text, re.I)
        if u: f["document_number"] = u[1]

    for k in ("full_name", "father_name"):
        f[k] = mask_aadhaar(f[k])
    if not f["full_name"]: f["warnings"].append("Name not found")
    if not (f["dob"] or f["yob"]): f["warnings"].append("Date of birth not found")
    return f
