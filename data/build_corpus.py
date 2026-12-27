"""Builds data/corpus.jsonl, one row per section of an Act, from the downloaded JSON chunks.

Text is copied as found; nothing is rewritten. Source: Hugging Face datasets GSMS-B/indian-law-* (CC BY 4.0),
whose cards say they were extracted from the Gazette of India and India Code.
Usage: python3 data/build_corpus.py data/raw"""
import json, re, sys
from pathlib import Path

# file name -> (documents it matters for, short name)
ACTS = {"the_aadhaar": (["aadhaar"], "Aadhaar Act"), "registration_act_1908": (["deed"], "Registration Act"),
        "motor_vehicles": (["dl"], "Motor Vehicles Act"), "special_marriage": (["marriage"], "Special Marriage Act"),
        "hindu_marriage": (["marriage"], "Hindu Marriage Act"), "hindu_succession": (["heir"], "Hindu Succession Act"),
        "right_to_information": (["rti"], "Right to Information Act"), "digital_personal_data": (["privacy"], "Digital Personal Data Protection Act"),
        "bharatiya_sakshya": (["evidence"], "Bharatiya Sakshya Adhiniyam"), "information_technology": (["digilocker"], "Information Technology Act")}

def pieces(folder):
    """{file name: [(byte offset, content)]} from the saved tool results."""
    out = {}
    for f in Path(folder).glob("toolu_*.txt"):
        raw = f.read_text(encoding="utf-8")
        m = re.search(r"URI: `hf://datasets/GSMS-B/([^/]+)/([^`]+\.json)`.*?\nBytes: \d+\n\n(.*)", raw, re.S)
        if not m: continue
        repo, name, body = m.groups()
        cut = re.search(r"\n\nContent truncated.*?after (\d+) bytes\. Resume with offset (\d+)\.\s*$", body, re.S)
        if cut: end, body = int(cut.group(2)), body[:cut.start()]
        else: end = None
        size = len(body.encode())
        out.setdefault((repo, name), []).append((end - size if end else None, body))
    return out

def assemble(chunks):
    # a chunk that reached the end of its range has no marker: place it by overlap-free order of discovery
    known = sorted([c for c in chunks if c[0] is not None])
    loose = [c[1] for c in chunks if c[0] is None]
    text = "\x00".join([b for _, b in known] + loose)
    return text

def sections(chunks):
    dec, found = json.JSONDecoder(), {}
    blobs = [b for _, b in chunks]
    # try every ordered join of neighbouring chunks so a section split across two is recovered
    joined = blobs + [a + b for a in blobs for b in blobs if a is not b]
    for text in joined:
        for m in re.finditer(r'\{\s*"(?:act_code|chunk_id)"', text):
            try: obj, _ = dec.raw_decode(text, m.start())
            except json.JSONDecodeError: continue
            if "section_number" in obj and obj.get("text", "").strip():
                key = obj["section_number"]
                obj["text"] = re.sub(r"^\[Context:.*?\]\s*", "", obj["text"], flags=re.S)   # header added by that dataset
                obj.setdefault("act_code", str(obj.get("chunk_id", "X_")).split("_")[0])
                if len(obj["text"]) > len(found.get(key, {}).get("text", "")): found[key] = obj
    return found

def misplaced(found):
    """Some copies leave only a heading under a section and its body inside another one. Moves the body back,
    cutting the text as it stands; nothing is reworded."""
    for number, s in found.items():
        title = re.sub(r"\W", "", s.get("section_title", ""))[:14]
        if not title or len(s["text"]) > len(s.get("section_title", "")) + 60: continue
        start = re.compile(rf"(?<![\w(]){number}\s*\.\s*" + r"\s*".join(map(re.escape, title)), re.I)
        for donor in found.values():
            if donor is s: continue
            m = start.search(donor["text"])
            if not m or "―" not in donor["text"][m.start():m.start() + 300]: continue
            end = re.compile(r"\n\s*\d+[A-Z]?\s*\.\s[^\n]{0,200}(?:\n[^\n]{0,200})?―").search(donor["text"], m.end())
            end = end.start() if end else len(donor["text"])
            s["text"] = donor["text"][m.start():end].strip()
            donor["text"] = (donor["text"][:m.start()] + donor["text"][end:]).strip()
            break
    return found

def main(folder):
    rows = []
    for (repo, name), chunks in sorted(pieces(folder).items()):
        docs, short = next((v for k, v in ACTS.items() if k in name), (None, None))
        if not docs: continue
        for number, s in sorted(misplaced(sections(chunks)).items(), key=lambda kv: (int("".join(c for c in kv[0] if c.isdigit()) or 0), kv[0])):
            rows.append({"id": f"{s['act_code']}-{number}", "act": short, "section": number, "title": s.get("section_title", ""),
                         "text": s["text"], "documents": docs, "source": f"https://huggingface.co/datasets/GSMS-B/{repo}",
                         "licence": "CC BY 4.0"})
    out = Path(__file__).with_name("corpus.jsonl")
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    from collections import Counter
    print(len(rows), "sections", dict(Counter(r["act"] for r in rows)))

if __name__ == "__main__":
    main(sys.argv[1])
