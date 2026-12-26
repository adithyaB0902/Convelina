"""Audit checkpoints held by other machines. The app signs "entry N has hash H" and sends it to witnesses;
if anyone later rewrites the ledger, even a database superuser, the hashes no longer match."""
import json, os, urllib.error, urllib.request
from datetime import datetime, timezone
from . import attest

def urls():
    return [u.strip().rstrip("/") for u in os.getenv("WITNESS_URLS", "").split(",") if u.strip()]

def _call(url, data=None):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=3) as r:
        return json.loads(r.read(2_000_000))

def publish(entries, head, key_id):
    payload = {"entries": entries, "head": head, "key_id": key_id,
               "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    record = {"qr": attest.qr_text(payload, attest.sign(key_id, payload))}
    out = []
    for u in urls():
        try: _call(u + "/checkpoints", record); out.append({"witness": u, "stored": True})
        except (urllib.error.URLError, OSError, ValueError): out.append({"witness": u, "stored": False})
    return out

def compare(hash_at, keys):
    """hash_at(n) -> current hash of the n-th ledger entry or None; keys: key_id -> public PEM."""
    out = []
    for u in urls():
        try: records = _call(u + "/checkpoints")
        except (urllib.error.URLError, OSError, ValueError):
            out.append({"witness": u, "reachable": False, "checked": 0, "mismatches": []}); continue
        checked, bad = 0, []
        for r in records[-200:]:
            try:
                kid = json.loads(r["qr"])["p"]["key_id"]
                p = attest.verify(r["qr"], keys[kid])
            except (ValueError, KeyError, TypeError):
                p = None
            if p is None: continue                  # not signed by this app: ignore
            checked += 1
            if hash_at(p["entries"]) != p["head"]: bad.append(p["entries"])
        out.append({"witness": u, "reachable": True, "checked": checked, "mismatches": bad})
    return out
