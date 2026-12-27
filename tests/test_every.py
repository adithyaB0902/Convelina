import json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import numpy as np
import pytest
from app import analyze, main, parsers, vectorstore

def doc(i, kind, **f): return {"id": i, "type": kind, "fields": f, "needs_review": False}

def test_contact_details_are_read():
    f = parsers.parse("Name: Asha Rao\nMobile No: +91 98765 43210\nEmail: Asha.Rao@Example.com\nBlood Group: B +ve", "dl")
    assert (f["mobile"], f["email"], f["blood_group"]) == ("9876543210", "asha.rao@example.com", "B+")
    assert parsers.parse("Name: Asha Rao\nHelpline 1800 180 1947", "aadhaar")["mobile"] == ""

def test_every_detail_is_compared():
    r = analyze.run([doc("1", "marksheet", full_name="Asha Rao", dob="2004-07-05", mobile="9876543210", blood_group="B+"),
                     doc("2", "dl", full_name="Asha Rao", dob="2004-07-05", mobile="9000000000", blood_group="O+", email="a@b.in")])
    state = {m["field"]: m["state"] for m in r["matrix"]}
    assert len(state) == len(analyze.FIELDS)
    assert (state["full_name"], state["mobile"], state["blood_group"], state["email"], state["address"]) == ("same", "differs", "differs", "single", "none")

def test_typed_comparison_covers_every_detail():
    rows = main.compare_typed({"full_name": "Asha Rao", "address": "12 Gandhi Street, 600001", "mother_name": "Meena"},
                              {"full_name": "Asha Rao", "address": "12 Gandhi Street, 600028"})
    got = {r["field"]: (r["status"], r["severity"]) for r in rows}
    assert got == {"full_name": ("same", None), "address": ("differs", "MEDIUM"), "mother_name": ("one", None)}
    with pytest.raises(main.Fail): main.compare_typed({}, {})

class Stand_in(BaseHTTPRequestHandler):
    """The three Qdrant REST calls the app makes. A stand-in, not Qdrant itself."""
    store = {}
    def log_message(self, *a): pass
    def reply(self, code, result=None):
        self.send_response(code); self.end_headers(); self.wfile.write(json.dumps({"result": result, "status": "ok"}).encode())
    def body(self): return json.loads(self.rfile.read(int(self.headers["Content-Length"])))
    def do_GET(self):
        name = self.path.split("/")[2]
        self.reply(200, {"points_count": len(self.store[name])}) if name in self.store else self.reply(404)
    def do_PUT(self):
        parts = self.path.split("?")[0].split("/"); b = self.body()
        if parts[-1] == "points": self.store[parts[2]].update({p["id"]: p["vector"] for p in b["points"]})
        else: self.store[parts[2]] = {}
        self.reply(200, True)
    def do_POST(self):
        b = self.body(); points = self.store[self.path.split("/")[2]]
        found = sorted(({"id": i, "score": float(np.dot(v, b["query"]))} for i, v in points.items()), key=lambda p: -p["score"])
        self.reply(200, {"points": found[:b["limit"]]})

def test_vectors_go_to_qdrant_and_fall_back(monkeypatch):
    vectors = np.random.default_rng(0).normal(size=(230, 8)).astype(np.float32)
    query = vectors[7]
    server = ThreadingHTTPServer(("127.0.0.1", 0), Stand_in)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(vectorstore, "_ready", set()); monkeypatch.setattr(vectorstore, "_retry_at", 0.0)
    monkeypatch.setattr(vectorstore, "URL", f"http://127.0.0.1:{server.server_port}")
    try:
        got, where = vectorstore.scores(vectors, query)
    finally:
        server.shutdown(); server.server_close()
    assert where == "qdrant" and np.allclose(got, vectors @ query, atol=1e-4)
    got, where = vectorstore.scores(vectors, query)          # server gone
    assert where == "memory" and np.allclose(got, vectors @ query)
