"""Scores the assistant on questions written without sight of the code (ml/retrieval_test.tsv).
Usage: PYTHONPATH=. python3 ml/eval_retrieval.py [file.tsv]"""
import sys
from pathlib import Path
from app import rag, retriever

RULE_DOC = retriever._RULE_DOC
ASPECT_WORDS = {"carry": "Carry:", "dont": "Do not:"}

def score(path):
    n = dict.fromkeys(["in", "doc", "aspect", "wrong", "refused", "out", "out_refused"], 0)
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        q, doc, aspect = line.split("\t")
        r = rag.ask(q)
        got = None
        if r["answered"]:
            cid = r["citations"][0]["id"]
            got = cid if cid in retriever.ENTRIES else RULE_DOC.get(cid.split("-")[0])
        if doc == "OUT":
            n["out"] += 1; n["out_refused"] += not r["answered"]; continue
        n["in"] += 1
        if not r["answered"]: n["refused"] += 1
        elif got != doc: n["wrong"] += 1
        else:
            n["doc"] += 1
            text, entry = r["guidance"], retriever.ENTRIES[doc]
            shown = {"carry": "Carry:" in text, "dont": "Do not:" in text, "law": entry["law"] in text,
                     "steps": "Do not:" not in text and not text.endswith(entry["law"])}
            n["aspect"] += shown[aspect]
    return n

if __name__ == "__main__":
    n = score(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name("retrieval_test.tsv"))
    print(f"in scope {n['in']}: right document {n['doc']}, also right kind of answer {n['aspect']}, "
          f"wrong document {n['wrong']}, refused {n['refused']}")
    print(f"off topic {n['out']}: refused {n['out_refused']}")
