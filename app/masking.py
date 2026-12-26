import re
# Aadhaar (12 digits) and Virtual ID (16 digits), with optional spaces, dots or hyphens.
_VID = re.compile(r"(?<!\d)\d{4}[ .\-]*\d{4}[ .\-]*\d{4}[ .\-]*(\d{4})(?!\d)")
_AADHAAR = re.compile(r"(?<!\d)\d{4}[ .\-]*\d{4}[ .\-]*(\d{4})(?!\d)")

def mask_aadhaar(text: str) -> str:
    """Over-masks on purpose: any 12/16 digit group keeps only its last four digits."""
    text = _VID.sub(lambda m: "XXXX-XXXX-XXXX-" + m[1], text)
    return _AADHAAR.sub(lambda m: "XXXX-XXXX-" + m[1], text)
