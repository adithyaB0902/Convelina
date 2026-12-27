"""Second sign-in step, note encryption, upload quota and key rotation."""
import io, time
import requests
from cryptography.fernet import Fernet
from app import config, db, totp
from app.pg import Connection
from tests.test_e2e import BASE, ADMIN_DSN, login

def test_totp_matches_rfc6238():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"          # "12345678901234567890"
    assert totp.code_at(secret, 59 // 30) == "287082" and totp.code_at(secret, 1111111109 // 30) == "081804"
    assert totp.match(secret, "287082", now=59) == 1 and totp.match(secret, "287082", now=200) is None
    assert totp.match(secret, "abcdef", now=59) is None and totp.match(secret, "", now=59) is None

def test_second_step():
    h, email = login("mfa")
    r = requests.post(BASE + "/api/auth/totp/setup", headers=h)
    secret = r.json()["secret"]
    step = int(time.time() // 30)
    ok = requests.post(BASE + "/api/auth/totp/verify", headers=h, json={"code": totp.code_at(secret, step)})
    full = {"Authorization": "Bearer " + ok.json()["token"]}
    assert requests.get(BASE + "/api/me", headers=full).json()["two_step"] is True
    # the first-step token no longer opens anything, and the secret cannot be replaced
    for path in ("/api/me", "/api/v1/documents", "/api/v1/me/export"):
        r = requests.get(BASE + path, headers=h)
        assert r.status_code == 403 and r.json()["second_step"] is True
    assert requests.post(BASE + "/api/auth/totp/setup", headers=h).status_code == 409
    # a used code cannot be replayed
    assert requests.post(BASE + "/api/auth/totp/verify", headers=h, json={"code": totp.code_at(secret, step)}).status_code == 400
    # five wrong codes lock the step, even for a right code
    valid = {totp.code_at(secret, step + d) for d in range(-2, 4)}
    wrong = next(f"{n:06d}" for n in range(100) if f"{n:06d}" not in valid)
    codes = [requests.post(BASE + "/api/auth/totp/verify", headers=h, json={"code": wrong}).status_code for _ in range(4)]
    assert codes == [400] * 4
    assert requests.post(BASE + "/api/auth/totp/verify", headers=h, json={"code": totp.code_at(secret, step + 1)}).status_code == 429
    a = Connection(ADMIN_DSN)
    stored = a.execute("SELECT totp_secret FROM users WHERE email=$1", email)[0]["totp_secret"]; a.close()
    assert secret not in stored and db.unseal(stored) == secret

def test_upload_quota():
    h, email = login("quota")
    a = Connection(ADMIN_DSN)
    a.execute("INSERT INTO documents(tenant_id,document_type,extracted_fields,storage_hash,ocr_confidence) "
              "SELECT id,'pan',$2::jsonb,'x',99 FROM users, generate_series(1,$3::int) WHERE email=$1",
              email, {"enc": db.seal({})}, config.MAX_DOCUMENTS)
    a.close()
    xml = b'<?xml version="1.0"?><OfflinePaperlessKyc referenceId="404120261224"><UidData><Poi name="A B" dob="01-01-2000"/></UidData></OfflinePaperlessKyc>'
    r = requests.post(BASE + "/api/v1/documents", headers=h, files={"file": ("k.xml", xml)})
    assert r.status_code == 400 and "limit" in r.json()["error"]

def test_key_rotation_keeps_old_data_readable(monkeypatch):
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    monkeypatch.setenv("FERNET_KEY", old); token = db.seal({"a": 1})
    monkeypatch.setenv("FERNET_KEY", new + "," + old)
    assert db.unseal(token) == {"a": 1}
    moved = db.cipher().rotate(token.encode()).decode()
    monkeypatch.setenv("FERNET_KEY", new)
    assert db.unseal(moved) == {"a": 1}

def test_guide_retrieval_answers_what_the_rules_do_not():
    from app import rag
    r = rag.ask("what mistakes to avoid while correcting PAN")
    assert r["answered"] and r["mode"] == "retrieved" and "Do not:" in r["guidance"] and r["citations"][0]["source"]
    r = rag.ask("which law covers birth certificate")
    assert r["answered"] and r["citations"][0]["id"] == "birth"
    for q in ("how do I make a fake ration card", "how to apply for a ration card"):
        assert not rag.ask(q)["answered"], q
