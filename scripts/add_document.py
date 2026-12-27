"""Adds an official PDF you downloaded (form instructions, rules, a circular) to the search, word for word.

Usage: python3 scripts/add_document.py FILE.pdf --title "Aadhaar update: supporting documents" --url https://... --documents aadhaar
Writes data/corpus_added.jsonl. Restart the app afterwards. Retrain with: PYTHONPATH=. python3 ml/train_retriever.py"""
import argparse, json, re, subprocess
from pathlib import Path

def chunks(text, size=220):
    words, part = [], []
    for para in re.split(r"\n\s*\n", text):
        w = para.split()
        if part and len(part) + len(w) > size: words.append(" ".join(part)); part = []
        part += w
        while len(part) > size: words.append(" ".join(part[:size])); part = part[size:]
    if part: words.append(" ".join(part))
    return words

def main():
    a = argparse.ArgumentParser()
    a.add_argument("pdf"); a.add_argument("--title", required=True); a.add_argument("--url", required=True)
    a.add_argument("--documents", default="")
    args = a.parse_args()
    if not args.url.startswith("https://"): a.error("--url must be the https page you downloaded it from")
    text = subprocess.run(["pdftotext", "-layout", args.pdf, "-"], capture_output=True, text=True, check=True).stdout
    if len(text.split()) < 30: a.error("No text found. This PDF is probably a scan.")
    out = Path(__file__).resolve().parent.parent / "data" / "corpus_added.jsonl"
    old = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()] if out.exists() else []
    old = [r for r in old if r["act"] != args.title]
    slug = re.sub(r"[^A-Za-z0-9]+", "_", args.title).strip("_")[:40]
    new = [{"id": f"ADD_{slug}-{i}", "act": args.title, "section": str(i), "title": args.title, "text": t,
            "documents": [d for d in args.documents.split(",") if d], "source": args.url, "licence": "as published at the source",
            "added_by_user": True} for i, t in enumerate(chunks(text), 1)]
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in old + new), encoding="utf-8")
    print(f"Added {len(new)} passages from {args.title}")

if __name__ == "__main__":
    main()
