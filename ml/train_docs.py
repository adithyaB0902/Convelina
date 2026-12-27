"""Trains the document type classifier and the line tagger on GENERATED text, and measures them on layouts and
label wordings that are not used in training. No real document is used.
Usage: PYTHONPATH=. python3 ml/train_docs.py"""
import json, random, sys
from pathlib import Path
import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from app import docmodel, ingest, parsers
from ml import samples

ROOT = Path(__file__).resolve().parent.parent
NAMES = [n.strip().upper() for n in (ROOT / "ml" / "hf_names.txt").read_text(encoding="utf-8").splitlines() if n.strip().isascii() and n.strip()]
PLACES = ["Chennai", "Madurai", "Salem", "Trichy", "Coimbatore", "Vellore", "Erode", "Pune", "Nagpur", "Mysuru", "Guntur", "Kochi"]
STREETS = ["Temple Road", "Gandhi Street", "Main Road", "Market Lane", "Bharathi Nagar", "North Car Street", "Station Road", "Nehru Colony"]

# title lines; the second list is only used for testing
TITLES = {
    "aadhaar": (["Unique Identification Authority of India", "Government of India", "AADHAAR"], ["Bharat Sarkar", "My Aadhaar My Identity", "uidai.gov.in"]),
    "pan": (["INCOME TAX DEPARTMENT", "Permanent Account Number Card", "GOVT. OF INDIA INCOME TAX"], ["Permanent Account Number", "e-PAN issued by Income Tax"]),
    "passport": (["REPUBLIC OF INDIA", "PASSPORT", "Passport No Z0000000"], ["P<INDKUMAR<<ARUN<<<<<<<<", "Type P Country Code IND"]),
    "marksheet": (["BOARD OF SECONDARY EXAMINATION", "SECONDARY SCHOOL CERTIFICATE", "STATEMENT OF MARKS"], ["Central Board of Secondary Education", "Marks obtained in each subject"]),
    "epfo": (["EMPLOYEES PROVIDENT FUND ORGANISATION", "UAN: 100000000001", "EPF Member Passbook"], ["Provident Fund member details", "Universal Account Number UAN"]),
    "voter": (["ELECTION COMMISSION OF INDIA", "Elector Photo Identity Card", "EPIC ABC1234567"], ["Electoral Roll identity card", "Assembly Constituency"]),
    "dl": (["DRIVING LICENCE", "Licence to drive motor vehicle", "Union of India Driving Licence"], ["DL No TN01 20220000001", "Authorisation to drive LMV MCWG"]),
    "birth": (["BIRTH CERTIFICATE", "CERTIFICATE OF BIRTH", "Registrar of Births and Deaths"], ["Issued under section 12 birth registration", "Department of Public Health birth"]),
    "bank": (["SAVINGS BANK PASSBOOK", "IFSC: TEST0000001", "STATE BANK PASS BOOK"], ["Savings account statement branch", "Customer ID and IFSC"]),
    "community": (["COMMUNITY CERTIFICATE", "CASTE CERTIFICATE", "Revenue Department Community"], ["Certificate of community issued by Tahsildar", "Revenue Divisional Officer community"]),
}
LABELS = {      # (training wordings, test wordings)
    "full_name": (["Name", "Name of Candidate", "Elector's Name", "Name of Child", "Member Name", "Account Holder Name", "Applicant Name", "Holder's Name"],
                  ["Candidate", "Full Name", "Customer", "Name of the Applicant"]),
    "father_name": (["Father's Name", "Name of Father", "Father Name", "S/O", "Son/Daughter of"], ["Father", "Name of the Father", "D/O", "C/O"]),
    "mother_name": (["Mother's Name", "Name of Mother", "Mother Name"], ["Mother", "Name of the Mother"]),
    "spouse_name": (["Husband's Name", "Name of Spouse", "W/O", "Wife's Name"], ["Spouse", "H/O"]),
    "dob": (["Date of Birth", "DOB", "D.O.B"], ["Birth Date", "Born on", "Date of birth of the child"]),
}
NOISE = ["Signature", "This is an electronically generated document", "Keep your mobile number and e-mail updated",
         "Aadhaar is a proof of identity, not of citizenship", "Avail Government and non-Government benefits/services",
         "www.example.gov.in", "Help line 1947", "Issuing Authority", "Valid throughout India", "Date of Issue: 01/02/2019",
         "Blood Group: O+", "Not to be used as proof of address", "Scan the QR code to verify", "Office Seal", "Serial No 4471"]
GENDER = ["MALE", "FEMALE", "Gender: Male", "Sex: F"]

def name(rng): return rng.choice(NAMES)
def date_text(rng): return f"{rng.randint(1,28):02d}{rng.choice('/-.')}{rng.randint(1,12):02d}{rng.choice('/-.')}{rng.randint(1960,2015)}"

def damage(rng, line):
    """The mistakes OCR makes."""
    out = []
    for ch in line:
        r = rng.random()
        if r < 0.012: continue
        if r < 0.025: out.append(rng.choice({"O": "0", "I": "1", "S": "5", "l": "1", "a": "o", "e": "c"}.get(ch, ch + ".")))
        else: out.append(ch)
    return "".join(out)

def document(rng, kind, test=False):
    """[(line, tag)] for one invented document."""
    side = int(test)
    rows = [(t, "other") for t in rng.sample(TITLES[kind][side], rng.randint(1, len(TITLES[kind][side])))]
    body = []
    def field(f, value):
        style = rng.random()
        lab = rng.choice(LABELS[f][side]) if f in LABELS else ""
        sep = rng.choice([": ", " : ", " - ", ": "])
        if f in ("father_name", "spouse_name") and "/" in lab: body.append([(f"{lab}: {value}", f)])
        elif style < 0.62: body.append([(f"{lab}{sep}{value}", f)])
        elif style < 0.82: body.append([(lab, "other"), (value, f)])
        else: body.append([(f"{lab} {value}", f)])
    person = name(rng)
    if kind == "aadhaar" and rng.random() < 0.7: body.append([(person, "full_name")])      # the card prints no label
    else: field("full_name", person)
    wants = {"father_name": kind not in ("bank",), "mother_name": kind in ("birth", "community", "passport"),
             "spouse_name": kind in ("passport", "bank", "aadhaar") and rng.random() < 0.3, "dob": kind not in ("bank", "community")}
    for f, on in wants.items():
        if on and rng.random() < 0.9: field(f, date_text(rng) if f == "dob" else name(rng))
    if kind not in ("bank", "community", "marksheet", "pan") and rng.random() < 0.7: body.append([(rng.choice(GENDER), "other")])
    if kind in ("aadhaar", "dl", "bank", "passport", "voter") and rng.random() < 0.8:
        first = f"{rng.randint(1,250)}{rng.choice(['', 'A', '/2', '/71A'])} {rng.choice(STREETS)},"
        city = rng.choice(PLACES); pin = rng.randint(100000, 899999)
        lab = rng.choice(["Address:", "Address", "Permanent Address:"] if not test else ["Residence:", "Addr:", "Present Address"])
        parts = [f"{rng.choice(STREETS)}, {city} District,", f"{city} - {pin}"] if rng.random() < 0.5 else [f"{city} {pin}"]
        block = [(f"{lab} {first}", "address")] if rng.random() < 0.6 else [(lab, "other"), (first, "address")]
        body.append(block + [(x, "address") for x in parts])
    if rng.random() < 0.5: rng.shuffle(body)
    for block in body:
        rows += block
        if rng.random() < 0.15: rows.append((rng.choice(NOISE), "other"))
    rows += [(t, "other") for t in rng.sample(NOISE, rng.randint(0, 4))]
    return [(damage(rng, l), t) for l, t in rows]

def corpus(seed, n, test=False):
    rng = random.Random(seed)
    return [(k, document(rng, k, test)) for _ in range(n) for k in parsers.DOC_TYPES]

# pages that are none of the ten kinds; the second list is only used for testing
OTHER = (["Invoice number", "Total amount payable", "Thank you for shopping", "Grocery list milk eggs rice", "Meeting agenda", "Electricity bill units consumed",
          "Dear Sir, I am writing to request leave", "Curriculum vitae skills experience", "Boarding pass gate seat", "Prescription tablet twice daily",
          "Rental agreement between the owner and tenant", "Order shipped tracking id", "Project report abstract introduction", "Recipe ingredients method"],
         ["Fee receipt received with thanks", "Minutes of the discussion", "Movie ticket screen row", "Warranty card model number", "Newspaper headline today",
          "Timetable Monday to Friday", "Hotel booking confirmation", "Lab record experiment observation"])

def other_page(rng, test=False):
    words = " ".join(rng.sample(OTHER[int(test)], rng.randint(2, 4))).split()
    lines = [" ".join(rng.sample(words, min(len(words), rng.randint(2, 7)))) for _ in range(rng.randint(3, 10))]
    if rng.random() < 0.4: lines.append(f"Name: {name(rng)}")
    if rng.random() < 0.4: lines.append(f"Date: {date_text(rng)}  Rs {rng.randint(10, 9000)}")
    return "\n".join(damage(rng, l) for l in lines)

def train():
    data = corpus(1, 500)
    kind = make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=3, sublinear_tf=True, max_features=20000),
                         LogisticRegression(C=8, max_iter=300))
    rng = random.Random(2)
    texts = ["\n".join(l for i, (l, _) in enumerate(d) if i > 0 or rng.random() > 0.35) for _, d in data]   # often no first title
    acts = [json.loads(l)["text"][:600] for l in (ROOT / "data" / "corpus.jsonl").read_text(encoding="utf-8").splitlines()]
    others = [other_page(rng) for _ in range(500)] + rng.sample(acts, 250)
    kind.fit([docmodel.shape(t) for t in texts + others], [k for k, _ in data] + ["other"] * len(others))
    vectors, feats, tags = docmodel.Vectors(), [], []
    for k, d in data[::2]:
        lines = [l for l, _ in d]
        for i, (_, t) in enumerate(d):
            feats.append(docmodel.line_features(lines, i, k)); tags.append(t)
    tagger = LogisticRegression(C=6, max_iter=400).fit(vectors.transform(feats), tags)
    joblib.dump({"kind": kind, "vectors": vectors, "tagger": tagger}, docmodel.MODEL, compress=9)
    print("trained on", len(data), "documents,", len(tags), "lines")

def truth_of(rows):
    out = {}
    for line, t in rows:
        if t != "other": out.setdefault(t, []).append(docmodel.value_of(line))
    return out

def normal(f, v):
    if f == "dob": return parsers.parse_date(v) or ""
    return " ".join("".join(c if c.isalnum() else " " for c in v.upper()).split())

def measure():
    data = corpus(99, 40, test=True)
    kind_rules = kind_model = kind_both = 0
    tally = {}
    for k, rows in data:
        lines = [l for l, _ in rows]
        text = "\n".join(lines)
        rules_kind = parsers.classify(text)
        guess, p = docmodel.document_type(text)
        kind_rules += rules_kind == k; kind_model += guess == k; kind_both += parsers.detect(text) == k
        for label, use in (("rules", False), ("rules_and_model", True)):
            got = parsers.parse(text, k, use_model=use)
            for f, values in truth_of(rows).items():
                want = normal(f, " ".join(values))
                have = got.get(f) or ""
                have = have if f == "dob" else normal(f, have)
                if f == "dob": right = have == want
                elif f == "address": right = bool(have) and len(set(have.split()) & set(want.split())) / len(set(have.split()) | set(want.split())) >= 0.8
                else: right = have == want
                s = tally.setdefault((label, f), [0, 0, 0])
                s[0] += right; s[1] += 1; s[2] += bool(have) and not right
    rng = random.Random(7)
    pages = [other_page(rng, test=True) for _ in range(200)]
    refused = sum(parsers.detect(t) is None for t in pages) / len(pages)
    n = len(data)
    report = {"note": "Generated documents with label wordings and titles not used in training. Not real documents.",
              "documents": n, "unrelated_pages_refused": refused, "type_accuracy": {"rules": kind_rules / n, "model": kind_model / n, "used": kind_both / n}, "fields": {}}
    for (label, f), (ok, total, wrong) in sorted(tally.items()):
        report["fields"].setdefault(f, {})[label] = {"correct": round(ok / total, 3), "wrong_value": round(wrong / total, 3), "n": total}
    (ROOT / "data" / "doc_metrics.json").write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))

if __name__ == "__main__":
    if "--no-train" not in sys.argv: train()
    measure()
