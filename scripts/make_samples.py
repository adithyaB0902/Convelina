"""Draws FICTIONAL sample scans (plain text, clearly marked SPECIMEN) for demos and tests."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
DOCS = {
    "marksheet": ["SPECIMEN - FICTIONAL TEST DATA", "BOARD OF SECONDARY EXAMINATION", "Name of Candidate: KAMESH G",
                  "Father's Name: GURUSAMY R", "Date of Birth: 05/07/2004"],
    "pan": ["SPECIMEN - FICTIONAL TEST DATA", "INCOME TAX DEPARTMENT", "Permanent Account Number: ABCPK1234F",
            "Name: KAMESH GURUSAMY", "Father's Name: GURUSAMY RAMAN", "Date of Birth: 07/05/2004"],
    "bank": ["SPECIMEN - FICTIONAL TEST DATA", "SAVINGS BANK PASSBOOK", "Account Number: 000012345678",
             "Account Holder Name: KAMESH GURUSAMY", "Address: 14 Old Temple Road,", "Madurai 625001", "IFSC: TEST0000001"],
    "community": ["SPECIMEN - FICTIONAL TEST DATA", "COMMUNITY CERTIFICATE", "Name: KAMESH G",
                  "Father's Name: GURUSAMY R", "Mother's Name: SELVI G"],
    "aadhaar": ["SPECIMEN - FICTIONAL TEST DATA", "Unique Identification Authority", "Kamesh G",
                "C/O: Gurusamy R", "DOB: 05/07/2004", "Address: 1 Test Street,", "Chennai 600001", "MALE", "0000 1111 2222"],
    "voter": ["SPECIMEN - FICTIONAL TEST DATA", "ELECTION COMMISSION OF INDIA", "EPIC: ABC1234567",
              "Elector's Name: KAMESH G", "Father's Name: GURUSAMY R", "Date of Birth: 05/07/2004", "MALE"],
    "dl": ["SPECIMEN - FICTIONAL TEST DATA", "DRIVING LICENCE", "TN01 20220000001", "Name: KAMESH GURUSAMY",
           "Son/Daughter/Wife of: GURUSAMY R", "Date of Birth: 05/07/2004", "Valid Till: 01/01/2025",
           "Address: 14 Old Temple Road,", "Madurai 625001"],
    "birth": ["SPECIMEN - FICTIONAL TEST DATA", "BIRTH CERTIFICATE", "Registration No: 2004/000123", "Name of Child: KAMESH G",
              "Name of Father: GURUSAMY R", "Name of Mother: SELVI G", "Date of Birth: 05/07/2004", "MALE"],
}
def draw(lines, path):
    im = Image.new("RGB", (1400, 140 + 90 * len(lines)), "white")
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONT, 46) if Path(FONT).exists() else ImageFont.load_default(46)
    for i, line in enumerate(lines):
        d.text((70, 70 + 90 * i), line, fill="black", font=f)
    im.save(path)

if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "samples"; out.mkdir(exist_ok=True)
    for name, lines in DOCS.items():
        draw(lines, out / f"{name}.png")
    print("written to", out)
    # passport and EPFO demo scans for a second fictional person, plus damaged copies
    import random, sys
    sys.path.insert(0, str(out.parent))
    from ml import samples
    rng = random.Random(1); p = samples.person(rng)
    for kind in ("passport", "epfo"):
        (out / f"{kind}.png").write_bytes(samples.render(samples.lines_for(kind, p)[0]))
    for damage in ("tilt", "blur", "noise"):
        (out / f"passport_{damage}.png").write_bytes(samples.render(samples.lines_for("passport", p)[0], damage, rng))
