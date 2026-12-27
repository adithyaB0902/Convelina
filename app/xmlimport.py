"""Reads identity XML: DigiLocker e-Aadhaar / issued certificates and UIDAI offline e-KYC.
The issuer's XML signature is NOT checked here, and every import says so."""
import re
import xml.etree.ElementTree as ET
from .masking import mask_aadhaar

class XMLError(ValueError):
    pass

def looks_like_xml(data) -> bool:
    head = bytes(data[:200]).lstrip(b"\xef\xbb\xbf \r\n\t")
    return head.startswith((b"<?xml", b"<Certificate", b"<OfflinePaperlessKyc", b"<KycRes"))

def _date(v):
    m = re.fullmatch(r"(\d\d)[-/](\d\d)[-/](\d{4})", v or "")
    return f"{m[3]}-{m[2]}-{m[1]}" if m else (v if re.fullmatch(r"\d{4}-\d\d-\d\d", v or "") else None)

CODES = {"ADHAR": "aadhaar", "PANCR": "pan", "DRVLC": "dl", "PASSPORT": "passport"}

def parse(data, declared=None):
    """Returns (doc_type, fields)."""
    raw = bytes(data)
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper() or b"\x00" in raw:     # no entity tricks, no UTF-16
        raise XMLError("This XML file is not accepted")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        raise XMLError("The XML file is damaged")
    nodes = {}
    for el in root.iter():
        nodes.setdefault(el.tag.rsplit("}", 1)[-1], el)
    poi, poa, person = nodes.get("Poi"), nodes.get("Poa"), nodes.get("Person")
    who = poi if poi is not None else person
    if who is None or not who.get("name"): raise XMLError("No personal details were found in this XML")
    doc_type = "aadhaar" if poi is not None else (declared or CODES.get(root.get("type", "")))
    if not doc_type: raise XMLError("Choose the document type for this XML")
    care = (poa.get("careof") or poa.get("co") or "") if poa is not None else (who.get("swd") or "")
    father = re.match(r"\s*S\s*/\s*O\s*:?\s*(.+)", care, re.I) or re.match(r"\s*D\s*/\s*O\s*:?\s*(.+)", care, re.I)
    number = None
    if doc_type == "aadhaar":
        uid = (nodes["UidData"].get("uid") if "UidData" in nodes else "") or ""
        last4 = re.sub(r"\D", "", uid)[-4:] or (root.get("referenceId") or "")[:4]
        number = f"XXXX-XXXX-{last4}" if len(last4) == 4 else None
    else:
        number = root.get("number")
    clean = lambda s: mask_aadhaar(" ".join(s.split()).upper())[:120] if s else None
    dob = _date(who.get("dob"))
    parts = [poa.get(k) for k in ("house", "street", "lm", "loc", "vtc", "dist", "state", "pc")] if poa is not None else []
    address = mask_aadhaar(", ".join(" ".join(x.split()) for x in parts if x).upper())[:250]
    return doc_type, {"address": address, "full_name": clean(who.get("name")), "father_name": clean(father[1]) if father else None,
                      "dob": dob, "yob": int(dob[:4]) if dob else None,
                      "gender": {"M": "MALE", "F": "FEMALE", "T": "TRANSGENDER"}.get((who.get("gender") or "").upper()[:1]),
                      "document_number": mask_aadhaar(number) if number else None,
                      "warnings": ["Imported from XML. The issuer's signature was not checked"]}
