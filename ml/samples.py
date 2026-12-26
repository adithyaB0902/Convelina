"""FICTIONAL document scans with known ground truth, for all five types, with camera-like damage."""
import io, random
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import numpy as np

FIRST = ["ARUN","PRIYA","KARTHIK","DIVYA","SURESH","LAKSHMI","VIGNESH","MEENA","HARISH","ANITHA","NAVEEN","SANDHYA","GOKUL","REVATHI"]
FATHER = ["MURUGAN","SELVARAJ","KRISHNAN","PALANI","SUNDARAM","RAJENDRAN","BALAJI","VENKATESAN","SHANMUGAM","NATARAJAN"]
FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
         "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"]
DAMAGE = ["clean", "tilt", "blur", "noise", "lowres", "jpeg", "dim"]

def person(rng):
    return {"first": rng.choice(FIRST), "father": rng.choice(FATHER), "gender": rng.choice(["MALE", "FEMALE"]),
            "d": rng.randint(1, 28), "m": rng.randint(1, 12), "y": rng.randint(1975, 2006)}

def _mrz_digit(s):
    v = lambda c: 0 if c == "<" else int(c) if c.isdigit() else ord(c) - 55
    return str(sum(v(c) * (7, 3, 1)[i % 3] for i, c in enumerate(s)) % 10)

def lines_for(kind, p):
    dob = f"{p['d']:02d}/{p['m']:02d}/{p['y']}"
    name, father = f"{p['first']} {p['father']}", f"{p['father']} R"
    truth = {"full_name": name, "father_name": father, "dob": f"{p['y']}-{p['m']:02d}-{p['d']:02d}"}
    head = ["SPECIMEN - FICTIONAL TEST DATA"]
    if kind == "aadhaar":
        body = ["Unique Identification Authority", name, f"C/O: {father}", f"DOB: {dob}", p["gender"], "0000 1111 2222"]
    elif kind == "pan":
        body = ["INCOME TAX DEPARTMENT", "Permanent Account Number: ABCPK1234F", f"Name: {name}", f"Father's Name: {father}", f"Date of Birth: {dob}"]
    elif kind == "marksheet":
        body = ["BOARD OF SECONDARY EXAMINATION", f"Name of Candidate: {name}", f"Father's Name: {father}", f"Date of Birth: {dob}"]
    elif kind == "voter":
        body = ["ELECTION COMMISSION OF INDIA", "EPIC: ABC1234567", f"Elector's Name: {name}", f"Father's Name: {father}", f"Date of Birth: {dob}", p["gender"]]
    elif kind == "dl":
        body = ["DRIVING LICENCE", "TN01 20220000001", f"Name: {name}", f"Son/Daughter/Wife of: {father}", f"Date of Birth: {dob}"]
    elif kind == "birth":
        body = ["BIRTH CERTIFICATE", "Registration No: 2004/000123", f"Name of Child: {name}", f"Name of Father: {father}", f"Date of Birth: {dob}", p["gender"]]
    elif kind == "epfo":
        body = ["EMPLOYEES PROVIDENT FUND ORGANISATION", "UAN: 100000000001", f"Member Name: {name}", f"Father's Name: {father}",
                f"Date of Birth: {dob}", f"Gender: {p['gender']}"]
    else:
        yymmdd = f"{p['y']%100:02d}{p['m']:02d}{p['d']:02d}"
        num, exp = "Z0000000<", "350101"
        l1 = f"P<IND{p['father']}<<{p['first']}".ljust(44, "<")
        l2 = f"{num}{_mrz_digit(num)}IND{yymmdd}{_mrz_digit(yymmdd)}{p['gender'][0]}{exp}{_mrz_digit(exp)}".ljust(44, "<")
        truth.pop("father_name")
        body = ["REPUBLIC OF INDIA", f"Surname: {p['father']}", f"Given Name: {p['first']}", f"Date of Birth: {dob}", l1, l2]
    return head + body, truth

def render(lines, damage="clean", rng=None, font=None):
    rng = rng or random.Random(0)
    font = font or FONTS[0]
    f = ImageFont.truetype(font, 46)
    mono = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 40)
    im = Image.new("L", (1400, 140 + 90 * len(lines)), 245)
    d = ImageDraw.Draw(im)
    for i, line in enumerate(lines):
        d.text((70, 70 + 90 * i), line, fill=20, font=mono if "<" in line else f)
    if damage == "tilt": im = im.rotate(rng.choice([-1, 1]) * rng.uniform(2, 5), expand=True, fillcolor=245)
    if damage == "blur": im = im.filter(ImageFilter.GaussianBlur(rng.uniform(1.5, 2.3)))
    if damage == "noise":
        a = np.array(im, float) + np.random.default_rng(rng.randint(0, 10**6)).normal(0, 35, (im.height, im.width))
        im = Image.fromarray(a.clip(0, 255).astype("uint8"))
    if damage == "lowres": im = im.resize((im.width * 2 // 5, im.height * 2 // 5))
    if damage == "dim": im = im.point(lambda v: 60 + v * 0.3)
    out = io.BytesIO()
    im.save(out, "JPEG" if damage == "jpeg" else "PNG", **({"quality": 12} if damage == "jpeg" else {}))
    return out.getvalue()
