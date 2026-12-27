import requests
from app import analyze, goals
from app.pg import Connection
from tests.test_e2e import ADMIN_DSN, BASE, login, upload

def doc(i, kind, **fields): return {"id": str(i), "type": kind, "fields": fields, "needs_review": False}

def status(docs): return {i["item"]: i["status"] for i in goals.add("passport", docs, analyze.run(docs))["checklist"]}

def test_passport_checklist_only_says_what_the_documents_show():
    s = status([doc(1, "aadhaar", full_name="A B", dob="2000-01-01", address="1 St 600001")])
    assert s["Proof of date of birth"] == "missing" and s["Proof of present address"] == "have"
    assert s["Name is the same everywhere"] == "missing"
    late = status([doc(1, "pan", full_name="A B", dob="2024-01-01"), doc(2, "birth", full_name="A C", dob="2024-01-01")])
    assert late["Proof of date of birth"] == "have" and late["Name is the same everywhere"] == "attention"

def post(h, path, **body): return requests.post(BASE + path, json=body, headers=h, timeout=30)

def test_correcting_fields_then_report():
    h, _ = login("fix")
    a, b = upload(h, "marksheet.png").json(), upload(h, "aadhaar.png").json()
    url = f"/api/v1/documents/{a['id']}/fields"
    r = post(h, url, fields={"full_name": "KAMESH 1234 5678 9012", "document_number": "X"}).json()
    assert "1234 5678" not in r["fields"]["full_name"] and r["fields"]["edited"] == ["full_name"] and r["fields"].get("document_number") != "X"
    for bad in ({"dob": "2999-01-01"}, {"dob": "soon"}, {"gender": "X"}, {"full_name": "x" * 200}):
        assert post(h, url, fields=bad).status_code == 400
    other, _ = login("fixother")
    assert post(other, url, fields={"full_name": "Z"}).status_code == 404
    assert post(h, "/api/v1/analyze", goal="passport").json()["checklist"]
    assert post(h, "/api/v1/analyze", goal="nope").status_code == 400
    pdf = post(h, "/api/v1/report", goal="passport")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

def test_database_stops_anyone_else_changing_what_was_read():
    h, email = login("owneronly")
    d = upload(h, "pan.png").json()
    other, oemail = login("officerlike")
    admin = Connection(ADMIN_DSN)
    ids = {e: admin.execute("SELECT id FROM users WHERE email=$1", e)[0]["id"] for e in (email, oemail)}
    app = Connection("host=127.0.0.1 port=5433 dbname=convelina user=consolith_app password=app_dev_password")
    app.execute("BEGIN"); app.execute("SELECT set_config('app.user_id',$1,true)", ids[oemail])
    assert app.execute("UPDATE documents SET needs_review=true WHERE id=$1 RETURNING id", d["id"]) == []
    app.execute("ROLLBACK"); app.close(); admin.close()
