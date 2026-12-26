"""New protections and features. Needs the live server, like test_e2e."""
import requests
from app.security import RateLimiter
from app.pg import Connection
from tests.test_e2e import BASE, ADMIN_DSN, login, upload

def test_rate_limiter_window():
    r = RateLimiter()
    assert all(r.allow("a", "/api/auth/request", 0) for _ in range(10))
    assert not r.allow("a", "/api/auth/request", 1)
    assert r.allow("b", "/api/auth/request", 1) and r.allow("a", "/api/auth/request", 61)

def test_headers():
    h = requests.get(BASE + "/").headers
    assert h["x-frame-options"] == "DENY" and "object-src 'none'" in h["content-security-policy"]
    assert "googleapis" not in h["content-security-policy"]

def test_logout_revokes_token():
    h, _ = login("revoke")
    assert requests.get(BASE + "/api/me", headers=h).ok
    assert requests.post(BASE + "/api/auth/logout", headers=h).ok
    assert requests.get(BASE + "/api/me", headers=h).status_code == 401

def test_quick_check_needs_no_account():
    r = requests.post(BASE + "/api/v1/quick-check", json={"name_a": "Kamesh G", "name_b": "Kamesh Gurusamy",
                                                          "dob_a": "2004-07-05", "dob_b": "2004-05-07"}).json()
    assert r["name"]["category"] == "INITIAL_EXPANSION" and r["dob"]["severity"] == "HIGH"
    assert requests.post(BASE + "/api/v1/quick-check", json={"dob_a": "x", "dob_b": "y"}).status_code == 400

def test_plan_export_activity_and_erase():
    h, email = login("rights")
    for n in ("marksheet", "pan"): assert upload(h, n + ".png").status_code == 201
    want = {"full_name": "KAMESH G", "dob": "2004-07-05", "father_name": "GURUSAMY R"}
    steps = requests.post(BASE + "/api/v1/plan", headers=h, json=want).json()["steps"]
    assert [s["document"] for s in steps] == ["pan"] and steps[0]["rules"][0]["id"] == "pan-cr01"
    assert requests.post(BASE + "/api/v1/plan", headers=h, json={"full_name": "SOMEONE ELSE"}).status_code == 400
    assert "KAMESH" in requests.get(BASE + "/api/v1/me/export", headers=h).text
    assert any(a["action"] == "DOCUMENT_INGESTED" for a in requests.get(BASE + "/api/v1/me/activity", headers=h).json())
    uid = requests.get(BASE + "/api/me", headers=h).json()["id"]
    assert requests.post(BASE + "/api/v1/me/erase", headers=h, json={"confirm": "wrong@x.test"}).status_code == 400
    assert requests.post(BASE + "/api/v1/me/erase", headers=h, json={"confirm": email}).ok
    assert requests.get(BASE + "/api/me", headers=h).status_code == 401
    a = Connection(ADMIN_DSN)
    assert a.execute("SELECT count(*) AS n FROM documents WHERE tenant_id=$1", uid)[0]["n"] == 0
    assert a.execute("SELECT email FROM users WHERE id=$1", uid)[0]["email"].startswith("erased-"); a.close()

def test_erase_after_case_and_draft_keeps_audit_chain():
    h, email = login("rights2")
    for n in ("marksheet", "pan"): upload(h, n + ".png")
    c = next(c for c in requests.post(BASE + "/api/v1/compare", headers=h).json()["conflicts"] if c["category"] == "INITIAL_EXPANSION")
    ans = {"declarant_name": "K", "parent_name": "G", "address": "a", "place": "p", "correct_value": c["val_a"]}
    assert requests.post(BASE + "/api/v1/drafts", headers=h, json={"conflict_id": c["id"], "template": "one_and_same", "answers": ans}).status_code == 201
    assert requests.post(BASE + "/api/v1/cases", headers=h).status_code == 201
    r = requests.post(BASE + "/api/v1/me/erase", headers=h, json={"confirm": email})
    assert r.ok, r.text

def test_plan_ignores_capitals_and_review_blocks_delete():
    h, _ = login("hold")
    for n in ("marksheet", "aadhaar"): upload(h, n + ".png")
    r = requests.post(BASE + "/api/v1/plan", headers=h, json={"full_name": "KAMESH G", "father_name": "GURUSAMY R"}).json()
    assert r["steps"] == [], r
    requests.post(BASE + "/api/v1/compare", headers=h)
    assert requests.post(BASE + "/api/v1/cases", headers=h).status_code == 201
    doc = requests.get(BASE + "/api/v1/documents", headers=h).json()[0]["id"]
    assert requests.delete(f"{BASE}/api/v1/documents/{doc}", headers=h).status_code == 409
