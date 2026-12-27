"""Layout heuristics per document class. Input is OCR text; output never contains a full Aadhaar number."""
import re
from datetime import date
from . import docmodel
from .masking import mask_aadhaar

DOC_TYPES = ("aadhaar", "pan", "passport", "marksheet", "epfo", "voter", "dl", "birth", "bank", "community")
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
    if "COMMUNITY CERTIFICATE" in t or "CASTE CERTIFICATE" in t: return "community"
    if "PASSBOOK" in t or "PASS BOOK" in t or re.search(r"\bIFSC\b", t): return "bank"
    if "ELECTION COMMISSION" in t or "ELECTOR" in t: return "voter"
    if "DRIVING LICEN" in t: return "dl"
    if "P<IND" in t or "REPUBLIC OF INDIA" in t: return "passport"
    if "PERMANENT ACCOUNT" in t or "INCOME TAX" in t: return "pan"
    if re.search(r"\bUAN\b", t) or "PROVIDENT FUND" in t: return "epfo"
    if "SECONDARY" in t or "MARKS" in t or "BOARD OF" in t: return "marksheet"
    if "AADHAAR" in t or "UNIQUE IDENTIFICATION" in t or re.search(r"\d{4} \d{4} \d{4}", t): return "aadhaar"
    return None

def detect(text):
    """The kind of document: the trained classifier, or the title rules when it is unsure or says 'none of these'."""
    guess, p = docmodel.document_type(text)
    return guess if guess not in (None, "other") and p >= 0.3 else classify(text)

# instruction text printed on cards and letters, which is never part of an address
_NOT_ADDRESS = re.compile(r"government|benefit|mobile|e-?mail|proof of|citizenship|help ?line|www\.|signature|authority|valid |scan |date of", re.I)

def fill_from_model(f, lines, kind):
    """Details the rules left empty, taken from the lines the trained tagger points at."""
    found = {}
    for line, (tag, p) in zip(lines, docmodel.tag(lines, kind)):
        if tag != "other" and p >= 0.55: found.setdefault(tag, []).append((p, docmodel.value_of(line)))
    used = []
    for k in docmodel.FIELDS:
        if f.get(k) or k not in found: continue
        if k == "address":
            v = ", ".join(x for _, x in found[k] if x and not _NOT_ADDRESS.search(x))[:250]
        elif k == "dob":
            v = parse_date(max(found[k])[1])
        else:
            v = _clean_name(max(found[k])[1])
            if len(v) < 3 or any(v == f.get(o) for o in docmodel.FIELDS): continue
        if v: f[k] = v; used.append(k)
    return used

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
        if l2[21:27].isdigit():
            out["expiry"] = parse_date(f"20{l2[21:23]}-{l2[23:25]}-{l2[25:27]}")
        if not _mrz_check(l2[:9], l2[9]) or not _mrz_check(yymmdd, l2[19]):
            out["warnings"].append("MRZ check digit failed")
        return out
    return {}

_PIN = re.compile(r"(?<!\d)[1-9]\d{2}\s?\d{3}(?!\d)")

def address_of(lines):
    """The text after an 'Address' label, up to the PIN code or the next labelled line."""
    for i, line in enumerate(lines):
        m = re.match(r"\s*(?:permanent\s+|present\s+)?address\s*[:\-]?\s*(.*)$", line, re.I)
        if not m: continue
        parts = [m[1]] if m[1].strip() else []
        for nxt in lines[i + 1:i + 6]:
            if parts and _PIN.search(parts[-1]): break
            if ":" in nxt and not re.match(r"\s*(pin|[sdwch]\s*/\s*o)", nxt, re.I): break
            if re.fullmatch(r"\s*(?:\d{4}\s){2}\d{4}\s*", nxt) or _NOT_ADDRESS.search(nxt): break
            parts.append(nxt)
        return re.sub(r"\s+", " ", ", ".join(p.strip(" ,") for p in parts))[:250]
    return ""

def contact_of(text, lines):
    """Mobile, email and blood group. A number or address printed for a helpline is not the holder's."""
    out = {"mobile": "", "email": "", "blood_group": ""}
    m = re.search(r"(?<!\d)(?:\+?91[\s-]?)?([6-9]\d{4}\s?\d{5})(?!\d)",
                  _labelled(lines, r"(?:mobile|phone|contact)(?:\s*(?:no|number))?\.?"))
    if m: out["mobile"] = m[1].replace(" ", "")
    m = re.match(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", _labelled(lines, r"e-?mail(?:\s*(?:id|address))?"))
    if m: out["email"] = m[0].lower()
    m = re.search(r"\bblood\s*(?:group|grp|gp)\.?\s*[:\-]?\s*(AB|A|B|O|0)\s*(\+|-|positive|negative)", text, re.I)
    if m: out["blood_group"] = m[1].upper().replace("0", "O") + ("+" if m[2] == "+" or m[2].lower() == "positive" else "-")
    return out

def parse(text, doc_type, use_model=True):
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    f = {"full_name": "", "dob": None, "yob": None, "father_name": "", "gender": "", "document_number": "", "warnings": [],
         "mother_name": "", "spouse_name": "", "place_of_birth": "", "address": "", "expiry": None,
         "mobile": "", "email": "", "blood_group": ""}
    f["full_name"] = _clean_name(_labelled(lines, r"name of (?:the )?(?:candidate|student|member|holder)",
                                           r"(?:candidate|student|member)(?:'s)? name", r"elector'?s? name", r"name of (?:the )?child", r"account holder(?:'s)?(?: name)?", r"customer name",
                                           r"given name\(?s?\)?", r"name"))
    f["father_name"] = _clean_name(_labelled(lines, r"father'?s?\s*/?\s*(?:husband'?s?\s*)?name",
                                             r"(?:father|guardian)'?s? name", r"son\s*/\s*daughter\s*/\s*wife of", r"name of (?:the )?father"))
    f["mother_name"] = _clean_name(_labelled(lines, r"mother'?s?\s*name", r"name of (?:the )?mother"))
    f["spouse_name"] = _clean_name(_labelled(lines, r"(?:husband|wife|spouse)'?s?\s*name", r"name of (?:the )?(?:husband|wife|spouse)"))
    f["place_of_birth"] = _clean_name(_labelled(lines, r"place of birth"))
    f["address"] = address_of(lines)
    f["expiry"] = parse_date(_labelled(lines, r"date of expiry", r"valid (?:till|upto|up to)", r"validity(?:\s*\(nt\))?"))
    f["dob"] = parse_date(_labelled(lines, r"date of birth", r"d\.?o\.?b\.?"))
    g = re.search(r"\b(FEMALE|MALE|TRANSGENDER)\b", text, re.I)
    f["gender"] = g[1].upper() if g else ""
    f.update(contact_of(text, lines))

    if doc_type == "aadhaar":
        m = re.search(r"\b([SDWCH])\s*/\s*O\s*[:\-]?\s*([A-Za-z .]+)", text)
        if m:       # W/O and H/O name the husband or wife, not a parent
            k = "spouse_name" if m[1].upper() in "WH" else "father_name"
            if not f[k]: f[k] = _clean_name(m[2])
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

    elif doc_type == "bank":
        n = re.search(r"(?:a/?c|account)\s*(?:no|number)\.?\s*[:\-]?\s*(\d{6,14})(\d{4})(?!\d)", text, re.I)
        if n: f["document_number"] = "XXXX" + n[2]

    if use_model:
        used = fill_from_model(f, lines, doc_type)
        if used:
            f["by_model"] = used
            f["warnings"].append("Some details were picked out by the AI model. Check them")
    for k in ("full_name", "father_name", "mother_name", "spouse_name", "place_of_birth", "address"):
        f[k] = mask_aadhaar(f[k])
    if not f["full_name"]: f["warnings"].append("Name not found")
    if doc_type not in ("bank", "community") and not (f["dob"] or f["yob"]): f["warnings"].append("Date of birth not found")
    return f
