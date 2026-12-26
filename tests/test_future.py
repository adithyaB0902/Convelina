"""Future-scope features. Needs the live server from run_local.sh, like test_e2e."""
import base64, hashlib, hmac, os, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
import pytest, requests
from app import rag, voice, xmlimport
from app.pg import Connection
from tests.test_e2e import BASE, ADMIN_DSN, login

OFFLINE = (b'<?xml version="1.0"?><OfflinePaperlessKyc referenceId="404120261224"><UidData>'
           b'<Poi dob="05-07-2004" gender="M" name="Kamesh G"/><Poa careof="S/O Gurusamy R"/></UidData></OfflinePaperlessKyc>')

def test_xml_parsing_and_refusals():
    kind, f = xmlimport.parse(OFFLINE)
    assert kind == "aadhaar" and f["full_name"] == "KAMESH G" and f["father_name"] == "GURUSAMY R"
    assert f["dob"] == "2004-07-05" and f["document_number"] == "XXXX-XXXX-4041" and "not checked" in f["warnings"][0]
    for bad in (b'<!DOCTYPE a [<!ENTITY x "y">]><a/>', b"<Certificate>", b"<?xml version='1.0'?><a/>"):
        with pytest.raises(xmlimport.XMLError): xmlimport.parse(bad)

def test_xml_upload():
    h, _ = login("xml")
    r = requests.post(BASE + "/api/v1/documents", headers=h, files={"file": ("k.xml", OFFLINE)})
    assert r.status_code == 201 and r.json()["type"] == "aadhaar", r.text

@pytest.mark.parametrize("q,doc", [("ஆதார் பெயர் திருத்தம் எப்படி", "uidai"), ("पैन में नाम कैसे सुधारें", "pan"),
    ("ఓటర్ కార్డులో పేరు మార్చాలి", "voter"), ("ರೇಷನ್ ಕಾರ್ಡ್ ಹೆಸರು ತಿದ್ದುಪಡಿ", "ration"), ("পাসপোর্টে জন্ম তারিখ সংশোধন", "passport")])
def test_vernacular_questions(q, doc):
    r = rag.ask(q)
    assert r["answered"] and r["citations"][0]["id"].startswith(doc), (voice.to_english(q), r)

def test_vernacular_off_topic_refused():
    assert not rag.ask("இன்று வானிலை எப்படி")["answered"]

def test_digilocker_disabled_without_credentials():
    h, _ = login("dloff")
    assert requests.get(BASE + "/api/v1/digilocker/status", headers=h).json() == {"enabled": False}
    assert requests.post(BASE + "/api/v1/digilocker/start", headers=h).status_code == 503

def serve(args, url, env=None):
    p = subprocess.Popen([sys.executable, *args], env={**os.environ, **(env or {})},
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try: requests.get(url, timeout=1); return p
        except requests.RequestException: time.sleep(0.1)
    p.kill(); raise RuntimeError("did not start")

def test_digilocker_flow_against_stand_in():
    """A local stand-in that follows the published spec. The real service needs partner approval."""
    seen = {}
    class Stub(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def send(self, body, sign=False):
            self.send_response(200)
            if sign: self.send_header("hmac", base64.b64encode(hmac.new(b"sec", body, hashlib.sha256).digest()).decode())
            self.send_header("content-length", str(len(body)))
            self.end_headers(); self.wfile.write(body)
        def do_POST(self):
            seen.update({k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["content-length"])).decode()).items()})
            self.send(b'{"access_token":"t"}')
        def do_GET(self):
            if self.path.endswith("eaadhaar"): self.send(OFFLINE, sign=True)
            else: self.send(b'{"items":[]}')
    stub = ThreadingHTTPServer(("127.0.0.1", 8013), Stub); threading.Thread(target=stub.serve_forever, daemon=True).start()
    app = "http://127.0.0.1:8012"
    proc = serve(["-m", "uvicorn", "app.main:app", "--port", "8012"], app, {
        "DIGILOCKER_CLIENT_ID": "id", "DIGILOCKER_CLIENT_SECRET": "sec", "DEV_SHOW_OTP": "1", "RATE_SCALE": "20",
        "DIGILOCKER_REDIRECT_URI": app + "/api/v1/digilocker/callback", "DIGILOCKER_BASE": "http://127.0.0.1:8013/"})
    try:
        h, _ = login("dlon")               # same database and signing secret as the main server
        s = requests.Session()
        def begin():
            url = s.post(app + "/api/v1/digilocker/start", headers=h, timeout=10).json()["url"]
            return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        q = begin()
        assert q["code_challenge_method"] == "S256"
        # another browser (no cookie) cannot finish the flow
        other = requests.get(app + "/api/v1/digilocker/callback?code=c&state=" + q["state"], allow_redirects=False, timeout=10)
        assert other.headers["location"] == "/#digilocker-failed"
        q = begin()
        r = s.get(app + "/api/v1/digilocker/callback?code=c&state=" + q["state"], allow_redirects=False, timeout=30)
        assert r.headers["location"] == "/#digilocker-ok-1"
        challenge = base64.urlsafe_b64encode(hashlib.sha256(seen["code_verifier"].encode()).digest()).rstrip(b"=").decode()
        assert challenge == q["code_challenge"]
        assert requests.get(app + "/api/v1/documents", headers=h, timeout=10).json()[0]["fields"]["full_name"] == "KAMESH G"
    finally:
        proc.kill(); stub.shutdown(); stub.server_close()

def test_witness_detects_a_rewritten_ledger(tmp_path):
    proc = serve(["scripts/witness.py", "8011", str(tmp_path / "w.jsonl")], "http://127.0.0.1:8011/checkpoints")
    admin = Connection(ADMIN_DSN)
    try:
        h, email = login("witness")
        assert requests.post(BASE + "/api/v1/audit/checkpoint", headers=h).status_code == 403
        admin.execute("UPDATE users SET role='officer' WHERE email=$1", email)
        assert requests.post(BASE + "/api/v1/audit/checkpoint", headers=h, timeout=10).json()[0]["stored"]
        def mismatches(): return requests.get(BASE + "/api/v1/audit/witnesses", headers=h, timeout=10).json()[0]
        ok = mismatches()
        assert ok["checked"] >= 1 and ok["mismatches"] == []
        n = admin.execute("SELECT count(*) AS n FROM audit_log")[0]["n"]
        row = admin.execute("SELECT seq, current_hash FROM audit_log ORDER BY seq OFFSET $1 LIMIT 1", n - 1)[0]
        def rewrite(value):     # a superuser switches the guard off and rewrites history
            admin.execute("ALTER TABLE audit_log DISABLE TRIGGER audit_immutable")
            try: admin.execute("UPDATE audit_log SET current_hash=$1 WHERE seq=$2", value, row["seq"])
            finally: admin.execute("ALTER TABLE audit_log ENABLE TRIGGER audit_immutable")
        rewrite("0" * 64)
        try: assert mismatches()["mismatches"]
        finally: rewrite(row["current_hash"])
    finally:
        proc.kill(); admin.close()
