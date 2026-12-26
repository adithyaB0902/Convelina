"""Runs against a live server started by scripts/run_local.sh (DEV_SHOW_OTP=1)."""
import io, subprocess, uuid, os
from pathlib import Path
import cv2, numpy as np, pytest, requests
from pdf2image import convert_from_bytes
from app.pg import Connection, DBError
from app import config, db

BASE = os.getenv("BASE_URL", "http://127.0.0.1:8000")
ROOT = Path(__file__).resolve().parent.parent
RUN = uuid.uuid4().hex[:6]
ADMIN_DSN = os.getenv("ADMIN_DSN", "host=127.0.0.1 port=5433 dbname=convelina user=postgres")

def login(who):
    email = f"{who}-{RUN}@example.test"
    code = requests.post(BASE + "/api/auth/request", json={"email": email}).json()["dev_otp"]
    tok = requests.post(BASE + "/api/auth/verify", json={"email": email, "code": code}).json()["token"]
    return {"Authorization": "Bearer " + tok}, email

def upload(h, name, doc_type=""):
    return requests.post(BASE + "/api/v1/documents", headers=h, files={"file": (name, (ROOT / "samples" / name).read_bytes())},
                         data={"doc_type": doc_type})

@pytest.fixture(scope="module")
def world():
    cit, _ = login("citizen"); other, _ = login("other"); off, off_mail = login("officer")
    a = Connection(ADMIN_DSN); a.execute("UPDATE users SET role='officer' WHERE email=$1", off_mail); a.close()
    docs = [upload(cit, f"{n}.png") for n in ("marksheet", "pan", "aadhaar")]
    assert [d.status_code for d in docs] == [201, 201, 201], [d.text for d in docs]
    return dict(cit=cit, other=other, off=off, docs=[d.json() for d in docs])

def test_extraction_and_masking(world):
    d = {x["type"]: x for x in world["docs"]}
    assert d["marksheet"]["fields"]["full_name"] == "KAMESH G"
    assert d["pan"]["fields"]["dob"] == "2004-05-07"
    assert d["aadhaar"]["fields"]["document_number"] == "XXXX-XXXX-2222"
    assert "0000 1111" not in str(world["docs"])

def test_database_holds_no_plaintext(world):
    a = Connection(ADMIN_DSN)
    dump = str(a.execute("SELECT * FROM documents")); a.close()
    assert "KAMESH" not in dump and "GURUSAMY" not in dump

def test_compare(world):
    r = requests.post(BASE + "/api/v1/compare", headers=world["cit"]).json()
    found = {(c["field"], c["category"]) for c in r["conflicts"]}
    assert ("dob", "DAY_MONTH_SWAPPED") in found and ("full_name", "INITIAL_EXPANSION") in found
    world["conflicts"] = r["conflicts"]

def test_draft_pdf_qr_and_verify(world):
    c = next(c for c in world["conflicts"] if c["category"] == "INITIAL_EXPANSION")
    body = {"conflict_id": c["id"], "template": "one_and_same",
            "answers": {"declarant_name": "Kamesh G", "parent_name": "Gurusamy", "address": "1 Test Street", "place": "Chennai",
                        "correct_value": c["val_a"]}}
    d = requests.post(BASE + "/api/v1/drafts", headers=world["cit"], json=body)
    assert d.status_code == 201, d.text
    world["draft"] = d.json()["id"]
    pdf = requests.get(f"{BASE}/api/v1/drafts/{world['draft']}/pdf", headers=world["cit"]).content
    page = convert_from_bytes(pdf, dpi=200)[-1]
    qr, _, _ = cv2.QRCodeDetectorAruco().detectAndDecode(cv2.cvtColor(np.array(page), cv2.COLOR_RGB2BGR))
    assert qr == d.json()["qr"], "QR in the PDF must scan"
    assert requests.post(BASE + "/api/v1/verify", json={"qr": qr}).json()["valid"]
    assert not requests.post(BASE + "/api/v1/verify", json={"qr": qr.replace("aadhaar", "passport").replace("marksheet", "passport")}).json()["valid"]
    a = Connection(ADMIN_DSN)
    sealed = a.execute("SELECT document_sha256 FROM document_attestations WHERE draft_id=$1", world["draft"])[0]["document_sha256"]; a.close()
    from app.attest import sha256
    assert sha256(pdf) == sealed, "re-downloaded PDF must match the sealed hash"

def test_cross_tenant_blocked(world):
    did = world["docs"][0]["id"]
    assert requests.get(BASE + "/api/v1/documents", headers=world["other"]).json() == []
    assert requests.delete(f"{BASE}/api/v1/documents/{did}", headers=world["other"]).status_code == 404
    assert requests.get(f"{BASE}/api/v1/drafts/{world['draft']}/pdf", headers=world["other"]).status_code == 404

def test_rls_without_application_filters(world):
    c = Connection(config.DSN)
    assert c.execute("SELECT count(*) AS n FROM documents")[0]["n"] == 0        # no tenant set
    c.execute("SELECT set_config('app.current_tenant_id', '', false)")            # pooler reset
    assert c.execute("SELECT count(*) AS n FROM documents")[0]["n"] == 0
    for sql in ("SELECT * FROM email_otps", "UPDATE users SET role='admin'", "UPDATE audit_log SET action='x'", "DELETE FROM audit_log"):
        with pytest.raises(DBError):
            c.execute(sql)
    c.close()

def test_officer_flow(world):
    off, cit = world["off"], world["cit"]
    assert requests.get(BASE + "/api/v1/documents", headers=off).status_code == 403
    assert requests.post(BASE + "/api/v1/cases", headers=cit).status_code == 201
    mine = requests.get(BASE + "/api/v1/cases", headers=cit).json()[0]["id"]
    assert requests.get(f"{BASE}/api/v1/cases/{mine}", headers=off).status_code == 404      # not claimed yet
    assert requests.post(f"{BASE}/api/v1/cases/{mine}/claim", headers=off).ok
    d = requests.get(f"{BASE}/api/v1/cases/{mine}", headers=off).json()
    assert len(d["documents"]) == 3 and d["conflicts"]
    assert requests.post(f"{BASE}/api/v1/cases/{mine}/decide", headers=cit, json={"status": "approved", "notes": "x"}).status_code == 403
    r = requests.post(f"{BASE}/api/v1/cases/{mine}/decide", headers=off, json={"status": "approved", "notes": "Checked originals"})
    assert r.ok, r.text
    assert all(x["is_verified"] for x in requests.get(BASE + "/api/v1/documents", headers=cit).json())
    assert requests.get(BASE + "/api/v1/audit/verify", headers=off).json()["broken_at"] is None

def test_bad_uploads(world):
    r = requests.post(BASE + "/api/v1/documents", headers=world["other"], files={"file": ("x.pdf", b"MZ not a pdf")})
    assert r.status_code == 400
    r = requests.post(BASE + "/api/v1/documents", headers=world["other"], files={"file": ("x.png", b"\x89PNG\r\n\x1a\n" + b"0" * (11 * 1024 * 1024))})
    assert r.status_code == 413

def test_pdf_upload(world):
    from PIL import Image
    buf = io.BytesIO(); Image.open(ROOT / "samples" / "pan.png").save(buf, "PDF", resolution=150)
    r = requests.post(BASE + "/api/v1/documents", headers=world["other"], files={"file": ("p.pdf", buf.getvalue())})
    assert r.status_code == 201 and r.json()["fields"]["document_number"] == "ABCPK1234F", r.text

def test_tampering_is_detected(world):
    """Superuser disables the trigger and edits history; the chain check must notice."""
    a = Connection(ADMIN_DSN)
    a.script("BEGIN")
    a.script("ALTER TABLE audit_log DISABLE TRIGGER audit_immutable")
    seq = a.execute("SELECT min(seq) AS s FROM audit_log")[0]["s"]
    a.execute("UPDATE audit_log SET action='FORGED' WHERE seq=$1", seq)
    admin_id = a.execute("SELECT id FROM users WHERE role='officer' LIMIT 1")[0]["id"]
    a.execute("SELECT set_config('app.current_tenant_id',$1,true)", admin_id)
    assert a.execute("SELECT * FROM audit_verify()")[0]["broken_at"] == seq
    a.script("ROLLBACK"); a.close()

def test_forged_token_and_otp_lockout():
    assert requests.get(BASE + "/api/me", headers={"Authorization": "Bearer abc.def.ghi"}).status_code == 401
    email = f"brute-{RUN}@example.test"
    code = requests.post(BASE + "/api/auth/request", json={"email": email}).json()["dev_otp"]
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        requests.post(BASE + "/api/auth/verify", json={"email": email, "code": wrong})
    assert requests.post(BASE + "/api/auth/verify", json={"email": email, "code": code}).status_code == 401

def test_admin_roles_and_key_rotation(world):
    adm, adm_mail = login("admin"); _, target = login("promote")
    a = Connection(ADMIN_DSN); a.execute("UPDATE users SET role='admin' WHERE email=$1", adm_mail); a.close()
    assert requests.post(BASE + "/api/v1/admin/rotate-key", headers=world["cit"]).status_code == 403
    assert requests.post(BASE + "/api/v1/admin/role", headers=adm, json={"email": target, "role": "officer"}).ok
    old_qr = None
    a = Connection(ADMIN_DSN)
    old_qr = a.execute("SELECT verification_qr FROM document_attestations WHERE draft_id=$1 AND kind='system_seal'", world["draft"])[0]["verification_qr"]
    a.close()
    new = requests.post(BASE + "/api/v1/admin/rotate-key", headers=adm)
    assert new.ok, new.text
    keys = requests.get(BASE + "/api/v1/keys").json()
    assert [k["key_id"] for k in keys if k["is_active"]] == [new.json()["key_id"]]
    assert requests.post(BASE + "/api/v1/verify", json={"qr": old_qr}).json()["valid"], "old seals still verify"
