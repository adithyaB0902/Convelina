import hashlib, hmac, json, re, secrets, smtplib, ssl, threading, time, os, urllib.parse, uuid
from datetime import date, date
from datetime import datetime, timezone
from email.message import EmailMessage
import jwt
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.formparsers import MultiPartParser
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, FileResponse, RedirectResponse
from starlette.routing import Route, Mount
from starlette.staticfiles import StaticFiles
from . import analyze, goals, report_pdf, masking, llm_local, config, db, ingest, matching, precedence, rag, attest, affidavit, plan, digilocker, witness, totp, lawsearch, vectorstore
from .security import Guard
from .pg import DBError

MultiPartParser.spool_max_size = config.MAX_UPLOAD + 1024     # keep uploads in memory, never on disk

class Fail(Exception):
    def __init__(self, msg, status=400, **extra): self.msg, self.status, self.extra = msg, status, extra

def security_event(kind, who=""):
    """One line per refused attempt, for monitoring. The subject is hashed: no addresses or codes in logs."""
    tag = hmac.new(config.jwt_secret().encode(), str(who).encode(), hashlib.sha256).hexdigest()[:12] if who else "-"
    print(f"security: {kind} subject={tag}", flush=True)

# ---------- helpers ----------
def current_user(req, *roles, pending=False):
    try:
        claims = jwt.decode(req.headers.get("authorization", "")[7:], config.jwt_secret(), algorithms=["HS256"],
                            options={"require": ["exp", "sub", "v"]})
        uid = claims["sub"]
    except jwt.PyJWTError:
        raise Fail("Please sign in", 401)
    with db.session(uid) as c:
        rows = c.execute("SELECT id, email, full_name, role, token_version, totp_enabled FROM users WHERE id=$1", uid)
    if not rows or rows[0].pop("token_version") != claims["v"]: raise Fail("Please sign in", 401)
    user = rows[0]
    enabled = user.pop("totp_enabled")
    needed = enabled or (config.REQUIRE_MFA and user["role"] in ("officer", "admin"))
    if needed and not claims.get("mfa") and not pending:
        raise Fail("Complete the second sign-in step", 403, second_step=True, enabled=enabled)
    if roles and user["role"] not in roles:
        security_event("role-refused", uid)
        raise Fail("Not allowed for your role", 403)
    user["two_step"] = enabled
    return user

def issue_token(uid, version, mfa=False, expires=None):
    return jwt.encode({"sub": uid, "v": version, "mfa": mfa, "exp": expires or int(time.time()) + 3600},
                      config.jwt_secret(), algorithm="HS256")

def valid_uuid(s):
    try: return str(uuid.UUID(str(s)))
    except ValueError: raise Fail("Not found", 404)

async def body(req):
    if int(req.headers.get("content-length") or 0) > 64 * 1024: raise Fail("Request too large", 413)
    try: data = await req.json()
    except ValueError: raise Fail("Invalid request")
    if not isinstance(data, dict): raise Fail("Invalid request")
    return data

def otp_hash(email, code):
    return hmac.new(config.jwt_secret().encode(), f"{email}:{code}".encode(), hashlib.sha256).hexdigest()

def send_otp(email, code):
    if os.getenv("SMTP_HOST"):
        m = EmailMessage(); m["To"], m["From"], m["Subject"] = email, os.environ["SMTP_FROM"], "Your CONVELINA code"
        m.set_content(f"Your code is {code}. It expires in 5 minutes.")
        try:
            with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "587")), timeout=15) as s:
                s.starttls(context=ssl.create_default_context())      # verify the mail server's certificate
                s.login(os.environ["SMTP_USER"], config.env("SMTP_PASSWORD")); s.send_message(m)
        except (OSError, smtplib.SMTPException) as e:
            print("email error:", type(e).__name__, flush=True)
            raise Fail("Could not send the email. Try again shortly", 503)
    elif config.ENV != "production":
        print(f"[dev] OTP for {email}: {code}", flush=True)
    else:
        raise Fail("Email delivery is not configured", 503)

def active_key(c):
    rows = c.execute("SELECT key_id FROM signing_keys WHERE is_active")
    if rows: return rows[0]["key_id"]
    kid, pem = attest.new_key()
    c.execute("SELECT register_key($1,$2)", kid, pem)
    return kid

# ---------- auth ----------
async def request_otp(req):
    email = str((await body(req)).get("email", "")).strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 254: raise Fail("Enter a valid email address")
    code = f"{secrets.randbelow(10**6):06d}"
    with db.session() as c:
        if not c.execute("SELECT otp_create($1,$2) AS ok", email, otp_hash(email, code))[0]["ok"]:
            raise Fail("Too many codes requested. Try again in 10 minutes", 429)
    await run_in_threadpool(send_otp, email, code)
    return JSONResponse({"sent": True, **({"dev_otp": code} if config.DEV_SHOW_OTP else {})})

async def verify_otp(req):
    b = await body(req)
    email = str(b.get("email", "")).strip().lower()
    with db.session() as c:
        uid = c.execute("SELECT otp_consume($1,$2,$3) AS id", email, otp_hash(email, str(b.get("code", "")).strip()),
                        str(b.get("full_name", ""))[:200])[0]["id"]
    if not uid:
        security_event("sign-in-refused", email)
        raise Fail("Wrong or expired code", 401)
    with db.session(uid) as c:
        db.audit(c, uid, "LOGIN")
        c.execute("SELECT purge_expired($1)", config.RETENTION_DAYS)
        version = c.execute("SELECT token_version FROM users WHERE id=$1", uid)[0]["token_version"]
    return JSONResponse({"token": issue_token(uid, version)})

async def me(req):
    return JSONResponse(current_user(req))

async def logout(req):
    u = current_user(req, pending=True)
    with db.session(u["id"]) as c:
        c.execute("SELECT bump_token_version()")        # every token issued so far stops working
        db.audit(c, u["id"], "LOGOUT")
    return JSONResponse({"ok": True})

# ---------- second sign-in step ----------
def check_code(uid, code):
    """True if the authenticator code is right and unused. Five wrong codes lock the step for 15 minutes."""
    with db.session(uid) as c:
        r = c.execute("SELECT totp_secret, COALESCE(totp_locked_until > now(), false) AS locked FROM users WHERE id=$1", uid)[0]
        if r["locked"]: raise Fail("Too many wrong codes. Try again in 15 minutes", 429)
        step = totp.match(db.unseal(r["totp_secret"]), code) if r["totp_secret"] else None
        ok = step is not None and c.execute("SELECT totp_accept($1) AS ok", step)[0]["ok"]
        if ok: db.audit(c, uid, "SECOND_STEP_PASSED")
        else: c.execute("SELECT totp_fail()")
    if not ok: security_event("second-step-refused", uid)
    return ok

async def totp_setup(req):
    u = current_user(req, pending=True)
    secret = totp.new_secret()
    with db.session(u["id"]) as c:
        if not c.execute("SELECT totp_begin($1) AS ok", db.seal(secret))[0]["ok"]:
            raise Fail("Two-step sign-in is already on", 409)
    label = urllib.parse.quote("CONVELINA:" + u["email"])
    return JSONResponse({"secret": secret, "uri": f"otpauth://totp/{label}?secret={secret}&issuer=CONVELINA"})

async def totp_verify(req):
    u = current_user(req, pending=True); code = str((await body(req)).get("code", ""))
    if not check_code(u["id"], code): raise Fail("Wrong or expired code")
    claims = jwt.decode(req.headers["authorization"][7:], config.jwt_secret(), algorithms=["HS256"])
    return JSONResponse({"token": issue_token(u["id"], claims["v"], True, claims["exp"])})

async def totp_disable(req):
    u = current_user(req); code = str((await body(req)).get("code", ""))
    if config.REQUIRE_MFA and u["role"] != "citizen": raise Fail("Your role must keep two-step sign-in", 403)
    if not u["two_step"] or not check_code(u["id"], code): raise Fail("Wrong or expired code")
    with db.session(u["id"]) as c:
        c.execute("SELECT totp_off()")
        db.audit(c, u["id"], "SECOND_STEP_REMOVED")
    return JSONResponse({"ok": True})

# ---------- help without an account ----------
def compare_typed(a, b):
    """Every detail given for either document: matches, written differently, differs, or only on one."""
    two = [corrected({}, {k: v for k, v in side.items() if k in analyze.FIELDS}) for side in (a, b)]
    rows = []
    for k in analyze.FIELDS:
        x, y = (side.get(k) or "" for side in two)
        if not (x or y): continue
        if not (x and y):
            rows.append({"field": k, "a": x, "b": y, "status": "one", "severity": None, "category": None}); continue
        status, reason = analyze.compare(k, x, y)
        rows.append({"field": k, "a": x, "b": y, "status": status, "category": reason or "SAME", "severity": analyze.severity(k, x, y, status)})
    if not rows: raise Fail("Enter at least one detail")
    return rows

async def quick_check(req):
    """Compare typed details. Nothing is stored or logged."""
    b = await body(req)
    if isinstance(b.get("a"), dict) and isinstance(b.get("b"), dict):
        return JSONResponse({"rows": compare_typed(b["a"], b["b"])})
    val = lambda k: str(b.get(k) or "").strip()[:120]
    na, nb, da, dbb = val("name_a"), val("name_b"), val("dob_a"), val("dob_b")
    if not (na and nb) and not (da and dbb): raise Fail("Enter the name or date of birth from both documents")
    def real_date(v):
        try:
            return bool(re.fullmatch(r"\d{4}-\d\d-\d\d", v)) and bool(date.fromisoformat(v))
        except ValueError:
            return False
    if (na or nb) and not (matching.tokens(na) and matching.tokens(nb)):
        raise Fail("Enter a name from both documents")
    out = {"name": None, "dob": None}
    if na and nb:
        r = matching.compare_names(na, nb)
        out["name"] = {"severity": r[0], "category": r[1]} if r else {"severity": None, "category": "SAME"}
    if da and dbb:
        r = matching.compare_dob({"dob": da}, {"dob": dbb}) if real_date(da) and real_date(dbb) else False
        if r is False: raise Fail("Choose both dates from the calendar")
        out["dob"] = {"severity": r[0], "category": r[1]} if r else {"severity": None, "category": "SAME"}
    return JSONResponse(out)

def analysed(uid, asked, goal):
    """(report, {document type: fields the person typed})"""
    if goal not in goals.GOALS: raise Fail("Unknown goal")
    asked = asked if isinstance(asked, dict) else {}
    with db.session(uid) as c:
        docs = [view_doc(r) for r in c.execute("SELECT * FROM documents WHERE tenant_id=$1 ORDER BY created_at", uid)]
    usable = [d for d in docs if not d["needs_review"]]
    if len(usable) < (2 if goal == "check" else 1): raise Fail("At least two clearly read documents are needed")
    correct = {}
    for k in analyze.FIELDS:
        v = str(asked.get(k) or "")[:250]
        if not v: continue
        if v not in [analyze.value(d, k) for d in usable]: raise Fail("Choose a value that appears on one of your documents")
        correct[k] = v
    res = goals.add(goal, docs, analyze.run(docs, correct))
    return res, {d["type"]: d["fields"]["edited"] for d in usable if d["fields"].get("edited")}

async def analysis(req):
    u = current_user(req, "citizen"); b = await body(req)
    res, _ = await run_in_threadpool(analysed, u["id"], b.get("correct"), b.get("goal") or "check")
    with db.session(u["id"]) as c:
        db.audit(c, u["id"], "DOCUMENT_ANALYSIS")
    return JSONResponse(res)

async def report_file(req):
    u = current_user(req, "citizen"); b = await body(req)
    res, edited = await run_in_threadpool(analysed, u["id"], b.get("correct"), b.get("goal") or "check")
    pdf = await run_in_threadpool(report_pdf.render, res, edited)
    with db.session(u["id"]) as c:
        db.audit(c, u["id"], "REPORT_DOWNLOADED")
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="convelina-report.pdf"'})

def corrected(fields, asked):
    """The stored fields with the person's corrections. Raises Fail for a value that cannot be right."""
    out, changed = dict(fields), set(fields.get("edited") or [])
    for k in (*analyze.FIELDS, "expiry"):
        if k not in asked: continue
        v = " ".join("".join(ch for ch in str(asked[k] or "") if ch.isprintable()).split())
        if len(v) > (250 if k == "address" else 120): raise Fail("An entry is too long")
        if k in ("dob", "expiry") and v:
            try: day = date.fromisoformat(v)
            except ValueError: raise Fail("Choose both dates from the calendar")
            if k == "dob" and not date(1900, 1, 1) <= day <= date.today(): raise Fail("Choose both dates from the calendar")
            v = day.isoformat()
        if k == "gender" and v not in ("", "MALE", "FEMALE", "TRANSGENDER"): raise Fail("Choose a gender from the list")
        v = masking.mask_aadhaar(v)
        if v == (out.get(k) or ""): continue
        out[k] = v or (None if k in ("dob", "expiry") else "")
        if k == "dob": out["yob"] = int(v[:4]) if v else None
        changed.add(k)
    out["edited"] = sorted(changed)
    out["warnings"] = [w for w in out.get("warnings", []) if not (w == "Name not found" and out.get("full_name"))
                       and not (w == "Date of birth not found" and out.get("dob"))]
    return out

async def correct_fields(req):
    u = current_user(req, "citizen"); did = valid_uuid(req.path_params["id"])
    asked = (await body(req)).get("fields")
    if not isinstance(asked, dict): raise Fail("Nothing to change")
    with db.session(u["id"]) as c:
        rows = c.execute("SELECT * FROM documents WHERE id=$1 AND tenant_id=$2", did, u["id"])
        if not rows: raise Fail("Not found", 404)
        if c.execute("SELECT 1 FROM case_evidence e JOIN cases k ON k.id=e.case_id "
                     "WHERE e.doc_id=$1 AND k.status IN ('open','in_review')", did):
            raise Fail("An officer is reviewing this document. Change it after the decision", 409)
        fields = corrected(view_doc(rows[0])["fields"], asked)
        r = c.execute("UPDATE documents SET extracted_fields=$1, needs_review=$2, is_verified=false WHERE id=$3 RETURNING *",
                      {"enc": db.seal(fields)}, not fields.get("full_name"), did)[0]
        c.execute("DELETE FROM conflicts WHERE tenant_id=$1", u["id"])       # they were worked out from the old values
        db.audit(c, u["id"], "DOCUMENT_CORRECTED", did)
    return JSONResponse(view_doc(r))

async def action_plan(req):
    u = current_user(req, "citizen"); b = await body(req)
    correct = {k: str(b.get(k) or "")[:120] for k in plan.FIELDS}
    with db.session(u["id"]) as c:
        docs = [view_doc(r) for r in c.execute("SELECT * FROM documents WHERE tenant_id=$1 ORDER BY created_at", u["id"])]
    usable = [d for d in docs if not d["needs_review"]]
    for k, v in correct.items():
        if v and v not in [d["fields"].get(k) for d in usable]: raise Fail("Choose a value that appears on one of your documents")
    return JSONResponse({"steps": plan.build(usable, correct)})

async def guide(req):
    return JSONResponse({"checked": rag.GUIDE_CHECKED, "entries": rag.GUIDE})

# ---------- my data ----------
async def activity(req):
    u = current_user(req, "citizen")
    with db.session(u["id"]) as c:
        return JSONResponse(c.execute("SELECT * FROM my_activity()"))

async def export_me(req):
    u = current_user(req, "citizen")
    with db.session(u["id"]) as c:
        data = {"account": {"email": u["email"], "name": u["full_name"]},
                "documents": [view_doc(r) for r in c.execute("SELECT * FROM documents WHERE tenant_id=$1", u["id"])],
                "mismatches": [view_conflict(r) for r in c.execute("SELECT * FROM conflicts WHERE tenant_id=$1", u["id"])],
                "cases": [open_notes(r) for r in c.execute("SELECT status, resolution_notes, created_at FROM cases WHERE citizen_id=$1", u["id"])],
                "drafts": [db.unseal(r["affidavit_text"]) for r in c.execute("SELECT affidavit_text FROM correction_drafts WHERE tenant_id=$1", u["id"])],
                "activity": c.execute("SELECT * FROM my_activity()")}
        db.audit(c, u["id"], "DATA_EXPORTED")
    return JSONResponse(data, headers={"Content-Disposition": 'attachment; filename="convelina-my-data.json"'})

async def erase(req):
    u = current_user(req, "citizen"); b = await body(req)
    if str(b.get("confirm", "")).strip().lower() != u["email"]: raise Fail("Type your email address exactly to confirm")
    with db.session(u["id"]) as c:
        db.audit(c, u["id"], "ACCOUNT_ERASED")
        c.execute("SELECT erase_me()")
    return JSONResponse({"erased": True})

# ---------- DigiLocker ----------
async def dl_status(req):
    current_user(req, "citizen")
    return JSONResponse({"enabled": digilocker.settings() is not None})

async def dl_start(req):
    u = current_user(req, "citizen")
    try: url, cookie = digilocker.start(u["id"])
    except digilocker.DigiLockerError as e: raise Fail(str(e), 503)
    res = JSONResponse({"url": url})
    res.set_cookie("dl", cookie, max_age=600, httponly=True, samesite="lax", secure=config.ENV == "production",
                   path="/api/v1/digilocker")
    return res

def dl_import(uid, code, verifier):
    count = 0
    for data, _ in digilocker.fetch(code, verifier):
        try: store_document(uid, bytearray(data), None); count += 1
        except ingest.UploadError: pass                    # a file type this app cannot read
    with db.session(uid) as c: db.audit(c, uid, "DIGILOCKER_IMPORT")
    return count

async def dl_callback(req):
    try:
        uid, verifier = digilocker.take(req.query_params.get("state", ""), req.cookies.get("dl", ""))
        code = req.query_params.get("code")
        if not code: raise digilocker.DigiLockerError("Access was not given")
        result = f"ok-{await run_in_threadpool(dl_import, uid, code, verifier)}"
    except digilocker.DigiLockerError:
        result = "failed"
    res = RedirectResponse("/#digilocker-" + result, 303)
    res.delete_cookie("dl", path="/api/v1/digilocker")
    return res

# ---------- audit witnesses ----------
def checkpoint(uid):
    if not witness.urls(): return []
    with db.session(uid) as c:
        rows = c.execute("SELECT * FROM audit_head()")
        kid = active_key(c)
    return witness.publish(rows[0]["entries"], rows[0]["head"], kid) if rows else []

async def audit_checkpoint(req):
    u = current_user(req, "officer", "admin")
    return JSONResponse(await run_in_threadpool(checkpoint, u["id"]))

def witness_check(uid):
    with db.session(uid) as c:
        keys = {k["key_id"]: k["public_key_pem"] for k in c.execute("SELECT key_id, public_key_pem FROM signing_keys")}
        return witness.compare(lambda n: c.execute("SELECT audit_hash_at($1) AS h", n)[0]["h"], keys)

async def audit_witnesses(req):
    u = current_user(req, "officer", "admin")
    return JSONResponse(await run_in_threadpool(witness_check, u["id"]))

# ---------- documents ----------
def view_doc(r):
    return {"id": r["id"], "type": r["document_type"], "fields": db.unseal(r["extracted_fields"]["enc"]),
            "ocr_confidence": r["ocr_confidence"], "needs_review": r["needs_review"], "is_verified": r["is_verified"]}

_quota = threading.Lock()     # files are read in parallel; count and insert must not interleave

def store_document(uid, buf, declared):
    digest = attest.sha256(buf)
    doc_type, fields, conf, review = ingest.process(buf, declared)     # zeroes buf
    with _quota, db.session(uid) as c:
        if c.execute("SELECT count(*) AS n FROM documents WHERE tenant_id=$1", uid)[0]["n"] >= config.MAX_DOCUMENTS:
            raise ingest.UploadError("Document limit reached. Delete a document before adding another")
        r = c.execute("INSERT INTO documents(tenant_id,document_type,extracted_fields,storage_hash,ocr_confidence,needs_review) "
                      "VALUES ($1,$2,$3,$4,$5,$6) RETURNING *", uid, doc_type, {"enc": db.seal(fields)}, digest, conf, review)[0]
        db.audit(c, uid, "DOCUMENT_INGESTED", r["id"])
    return view_doc(r)

async def upload(req):
    u = current_user(req, "citizen")
    length = req.headers.get("content-length")
    if not length or int(length) > config.MAX_UPLOAD + 4096: raise Fail("File is larger than 10 MB", 413)
    async with req.form(max_files=1, max_fields=2) as form:
        f = form.get("file")
        if not hasattr(f, "read"): raise Fail("Choose a file")
        buf = bytearray(await f.read())
    try:
        return JSONResponse(await run_in_threadpool(store_document, u["id"], buf, form.get("doc_type") or None), 201)
    except ingest.UploadError as e:
        raise Fail(str(e))

async def documents(req):
    u = current_user(req, "citizen")
    with db.session(u["id"]) as c:
        rows = c.execute("SELECT * FROM documents WHERE tenant_id=$1 ORDER BY created_at", u["id"])
    return JSONResponse([view_doc(r) for r in rows])

async def delete_document(req):
    u = current_user(req, "citizen"); did = valid_uuid(req.path_params["id"])
    with db.session(u["id"]) as c:
        if c.execute("SELECT 1 FROM case_evidence e JOIN cases k ON k.id=e.case_id "
                     "WHERE e.doc_id=$1 AND k.status IN ('open','in_review')", did):
            raise Fail("An officer is reviewing this document. Delete it after the decision", 409)
        if not c.execute("DELETE FROM documents WHERE id=$1 RETURNING id", did): raise Fail("Not found", 404)
        db.audit(c, u["id"], "DOCUMENT_DELETED", did)
    return JSONResponse({"deleted": True})

# ---------- conflicts ----------
def open_notes(row):
    """Officer notes are stored encrypted (older rows may still be plain)."""
    n = row.get("resolution_notes") or ""
    return {**row, "resolution_notes": db.unseal(n) if n.startswith("gAAAA") else n}

def view_conflict(r):
    return {"id": r["id"], "field": r["field_name"], "severity": r["severity"], "score": r["similarity_score"],
            **db.unseal(r["details_enc"])}

async def compare(req):
    u = current_user(req, "citizen")
    with db.session(u["id"]) as c:
        docs = [view_doc(r) for r in c.execute("SELECT * FROM documents WHERE tenant_id=$1 ORDER BY created_at", u["id"])]
        usable = [d for d in docs if not d["needs_review"]]
        if len(usable) < 2: raise Fail("At least two clearly read documents are needed")
        c.execute("DELETE FROM conflicts WHERE tenant_id=$1", u["id"])
        types = {d["type"] for d in usable}
        out = []
        for x in matching.detect(usable):
            prec = precedence.arbitrate(x["field"], x["category"], x["severity"], types,
                                         max(x["val_a"], x["val_b"]) if x["field"] == "dob" else None)
            details = {"category": x["category"], "val_a": x["val_a"], "val_b": x["val_b"], "scores": x["scores"],
                       "type_a": x["doc_a"]["type"], "type_b": x["doc_b"]["type"], "precedence": prec}
            r = c.execute("INSERT INTO conflicts(tenant_id,doc_a_id,doc_b_id,field_name,severity,similarity_score,precedence_doc,details_enc) "
                          "VALUES ($1,$2,$3,$4,$5,$6,$7,$8) RETURNING *", u["id"], x["doc_a"]["id"], x["doc_b"]["id"], x["field"],
                          x["severity"], x["score"], prec["reference"], db.seal(details))[0]
            out.append(view_conflict(r))
        db.audit(c, u["id"], "CONFLICT_EVALUATION")
    return JSONResponse({"conflicts": out, "compared": len(usable),
                         "skipped_needs_review": [d["type"] for d in docs if d["needs_review"]]})

async def conflicts(req):
    u = current_user(req, "citizen")
    with db.session(u["id"]) as c:
        return JSONResponse([view_conflict(r) for r in c.execute("SELECT * FROM conflicts WHERE tenant_id=$1", u["id"])])

async def assistant(req):
    u = current_user(req)
    q = str((await body(req)).get("question", "")).strip()
    if not q: raise Fail("Type a question")
    res = await run_in_threadpool(rag.ask, q)
    with db.session(u["id"]) as c:
        db.audit(c, u["id"], "RAG_QUERY" if res["answered"] else "RAG_RETRIEVAL_BELOW_FLOOR")
    return JSONResponse(res)

def model_report():
    """What runs, and what was measured. Numbers come from the files the training scripts wrote."""
    def read(name):
        f = config.ROOT / "data" / name
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    law_m, doc_m = read("law_metrics.json"), read("doc_metrics.json")
    return {"law": law_m and {"sections": len(lawsearch.ROWS), "test": law_m["test"]}, "documents": doc_m,
            "writer": llm_local.MODEL or None, "vectors": vectorstore.status()}

async def models(req):
    current_user(req)
    return JSONResponse(await run_in_threadpool(model_report))

async def law(req):
    u = current_user(req)
    q = str((await body(req)).get("question", "")).strip()[:500]
    if not q: raise Fail("Type a question")
    res = await run_in_threadpool(lawsearch.ask, q)
    with db.session(u["id"]) as c:
        db.audit(c, u["id"], "LAW_QUERY" if res["answered"] else "LAW_BELOW_FLOOR")
    return JSONResponse(res)

# ---------- drafts and attestation ----------
def make_draft(uid, conflict_id, template, answers):
    with db.session(uid) as c:
        rows = c.execute("SELECT * FROM conflicts WHERE id=$1 AND tenant_id=$2", conflict_id, uid)
        if not rows: raise Fail("Conflict not found", 404)
        title, text = affidavit.build_text(template, view_conflict(rows[0]), answers)
        did, kid = str(uuid.uuid4()), active_key(c)
        payload = {"affidavit_id": did, "subject_ref": uid[:8], "template": template, "key_id": kid,
                   "documents": f"{view_conflict(rows[0])['type_a']},{view_conflict(rows[0])['type_b']}",
                   "text_sha256": attest.sha256(attest.canonical([title, *text])),
                   "issued_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        sig = attest.sign(kid, payload)
        qr = attest.qr_text(payload, sig)
        pdf = affidavit.render_pdf(title, text, qr, did)
        c.execute("INSERT INTO correction_drafts(id,tenant_id,conflict_id,template_type,affidavit_text,payload_json) "
                  "VALUES ($1,$2,$3,$4,$5,$6)", did, uid, conflict_id, template, db.seal([title, *text]), attest.canonical(payload).decode())
        c.execute("INSERT INTO document_attestations(tenant_id,draft_id,key_id,signature_bytes,document_sha256,verification_qr) "
                  "VALUES ($1,$2,$3,$4,$5,$6)", uid, did, kid, sig, attest.sha256(pdf), qr)
        db.audit(c, uid, "ATTESTATION_ISSUED", did)
    return {"id": did, "title": title, "qr": qr}

async def create_draft(req):
    u = current_user(req, "citizen"); b = await body(req)
    if not isinstance(b.get("answers"), dict): raise Fail("Invalid request")
    try:
        return JSONResponse(await run_in_threadpool(make_draft, u["id"], valid_uuid(b.get("conflict_id")),
                                                    b.get("template"), b["answers"]), 201)
    except affidavit.TemplateError as e:
        raise Fail(str(e), 422)

async def draft_pdf(req):
    u = current_user(req, "citizen", "officer"); did = valid_uuid(req.path_params["id"])
    with db.session(u["id"]) as c:
        rows = c.execute("SELECT d.*, a.verification_qr FROM correction_drafts d JOIN document_attestations a "
                         "ON a.draft_id=d.id AND a.kind='system_seal' WHERE d.id=$1", did)
    if not rows: raise Fail("Not found", 404)
    title, *text = db.unseal(rows[0]["affidavit_text"])
    pdf = affidavit.render_pdf(title, text, rows[0]["verification_qr"], did)   # deterministic, same bytes as sealed
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="convelina-{did[:8]}.pdf"'})

async def verify_seal(req):
    """Public: checks a QR payload against the key registry."""
    qr = str((await body(req)).get("qr", ""))
    try: kid = json.loads(qr)["p"]["key_id"]
    except (ValueError, KeyError, TypeError): raise Fail("Not a CONVELINA seal")
    with db.session() as c:
        rows = c.execute("SELECT public_key_pem FROM signing_keys WHERE key_id=$1", str(kid))
    payload = attest.verify(qr, rows[0]["public_key_pem"]) if rows else None
    return JSONResponse({"valid": payload is not None, "payload": payload})

async def public_keys(req):
    with db.session() as c:
        return JSONResponse(c.execute("SELECT key_id, algorithm, public_key_pem, is_active FROM signing_keys"))

# ---------- cases / officer ----------
async def submit_case(req):
    u = current_user(req, "citizen")
    with db.session(u["id"]) as c:
        docs = c.execute("SELECT id, needs_review FROM documents WHERE tenant_id=$1", u["id"])
        if not docs: raise Fail("Upload documents first")
        if c.execute("SELECT 1 AS x FROM cases WHERE citizen_id=$1 AND status IN ('open','in_review')", u["id"]):
            raise Fail("You already have a case awaiting review", 409)
        high = c.execute("SELECT 1 AS x FROM conflicts WHERE tenant_id=$1 AND severity='HIGH'", u["id"])
        cid = str(uuid.uuid4())
        c.execute("INSERT INTO cases(id,citizen_id,priority) VALUES ($1,$2,$3)", cid, u["id"], "high" if high else "normal")
        for d in docs:
            c.execute("INSERT INTO case_evidence(case_id,doc_id) VALUES ($1,$2)", cid, d["id"])
        db.audit(c, u["id"], "CASE_SUBMITTED", cid)
    return JSONResponse({"id": cid}, 201)

async def cases(req):
    u = current_user(req, "citizen", "officer")
    with db.session(u["id"]) as c:
        return JSONResponse([open_notes(r) for r in c.execute("SELECT id,status,priority,resolution_notes,assigned_officer,created_at FROM cases ORDER BY created_at DESC")])

async def claim_case(req):
    u = current_user(req, "officer"); cid = valid_uuid(req.path_params["id"])
    with db.session(u["id"]) as c:
        if not c.execute("UPDATE cases SET assigned_officer=$1, status='in_review' WHERE id=$2 AND assigned_officer IS NULL AND status='open' RETURNING id",
                         u["id"], cid): raise Fail("Case already claimed", 409)
        db.audit(c, u["id"], "CASE_CLAIMED", cid)
    return JSONResponse({"claimed": True})

async def case_detail(req):
    u = current_user(req, "officer"); cid = valid_uuid(req.path_params["id"])
    with db.session(u["id"]) as c:
        case = c.execute("SELECT * FROM cases WHERE id=$1 AND assigned_officer=$2", cid, u["id"])
        if not case: raise Fail("Claim the case first", 404)
        owner = case[0]["citizen_id"]
        docs = [view_doc(r) for r in c.execute("SELECT d.* FROM documents d JOIN case_evidence e ON e.doc_id=d.id WHERE e.case_id=$1", cid)]
        confl = [view_conflict(r) for r in c.execute("SELECT * FROM conflicts WHERE tenant_id=$1", owner)]
        drafts = c.execute("SELECT id, template_type, status FROM correction_drafts WHERE tenant_id=$1", owner)
        db.audit(c, u["id"], "CASE_VIEWED", cid)
    return JSONResponse({"case": open_notes(case[0]), "documents": docs, "conflicts": confl, "drafts": drafts})

async def decide_case(req):
    u = current_user(req, "officer"); cid = valid_uuid(req.path_params["id"]); b = await body(req)
    status, notes = b.get("status"), str(b.get("notes", ""))[:2000]
    if status not in ("approved", "rejected", "needs_info") or not notes.strip():
        raise Fail("Choose a decision and write a note")
    with db.session(u["id"]) as c:
        rows = c.execute("UPDATE cases SET status=$1, resolution_notes=$2 WHERE id=$3 AND assigned_officer=$4 AND status='in_review' "
                         "RETURNING citizen_id", status, db.seal(notes), cid, u["id"])
        if not rows: raise Fail("Case is not open for your decision", 409)
        if status == "approved":
            c.execute("UPDATE documents SET is_verified=true WHERE id IN (SELECT doc_id FROM case_evidence WHERE case_id=$1)", cid)
            kid = active_key(c)
            for d in c.execute("SELECT d.id, d.payload_json, a.document_sha256 FROM correction_drafts d JOIN document_attestations a "
                               "ON a.draft_id=d.id AND a.kind='system_seal' WHERE d.tenant_id=$1", rows[0]["citizen_id"]):
                payload = {"affidavit_id": d["id"], "case_id": cid, "officer_ref": u["id"][:8], "key_id": kid,
                           "document_sha256": d["document_sha256"], "decision": "reviewed_approved"}
                sig = attest.sign(kid, payload)
                c.execute("INSERT INTO document_attestations(tenant_id,draft_id,key_id,kind,signature_bytes,document_sha256,verification_qr) "
                          "VALUES ($1,$2,$3,'officer_review',$4,$5,$6)", rows[0]["citizen_id"], d["id"], kid, sig,
                          d["document_sha256"], attest.qr_text(payload, sig))
        db.audit(c, u["id"], "CASE_" + status.upper(), cid)
    await run_in_threadpool(checkpoint, u["id"])
    return JSONResponse({"status": status})

async def audit_check(req):
    u = current_user(req, "officer", "admin")
    with db.session(u["id"]) as c:
        return JSONResponse(c.execute("SELECT * FROM audit_verify()")[0])

# ---------- admin ----------
async def admin_role(req):
    u = current_user(req, "admin"); b = await body(req)
    if b.get("role") not in ("citizen", "officer", "admin"): raise Fail("Unknown role")
    with db.session(u["id"]) as c:
        if not c.execute("SELECT set_role($1,$2) AS ok", str(b.get("email", "")).lower(), b["role"])[0]["ok"]:
            raise Fail("No such user (they must sign in once first; you cannot change your own role)", 404)
        db.audit(c, u["id"], "ROLE_CHANGED")
    return JSONResponse({"ok": True})

async def admin_rotate(req):
    u = current_user(req, "admin")
    with db.session(u["id"]) as c:
        kid, pem = attest.new_key()
        c.execute("SELECT register_key($1,$2)", kid, pem)
        db.audit(c, u["id"], "SIGNING_KEY_ROTATED")
    return JSONResponse({"key_id": kid})

# ---------- health ----------
async def health(req):
    try:
        with db.session() as c: c.execute("SELECT 1")
    except DBError:
        return JSONResponse({"ok": False}, 503)
    return JSONResponse({"ok": True})

# ---------- app ----------
STATIC = config.ROOT / "app" / "static"

async def on_fail(req, exc): return JSONResponse({"error": exc.msg, **exc.extra}, exc.status)
async def on_db(req, exc):
    print("database error:", str(exc).splitlines()[0], flush=True)    # never log parameters
    return JSONResponse({"error": "Something went wrong on the server"}, 500)

R = lambda path, fn, method="GET": Route(path, fn, methods=[method])
starlette_app = Starlette(routes=[
    R("/healthz", health),
    R("/", lambda r: FileResponse(STATIC / "index.html")),
    R("/sw.js", lambda r: FileResponse(STATIC / "app-sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})),
    R("/api/auth/request", request_otp, "POST"), R("/api/auth/verify", verify_otp, "POST"), R("/api/me", me),
    R("/api/auth/logout", logout, "POST"),
    R("/api/auth/totp/setup", totp_setup, "POST"), R("/api/auth/totp/verify", totp_verify, "POST"), R("/api/auth/totp/off", totp_disable, "POST"),
    R("/api/v1/quick-check", quick_check, "POST"), R("/api/v1/guide", guide), R("/api/v1/plan", action_plan, "POST"), R("/api/v1/analyze", analysis, "POST"), R("/api/v1/report", report_file, "POST"),
    R("/api/v1/documents/{id}/fields", correct_fields, "POST"),
    R("/api/v1/me/activity", activity), R("/api/v1/me/export", export_me), R("/api/v1/me/erase", erase, "POST"),
    R("/api/v1/documents", upload, "POST"), R("/api/v1/documents", documents), R("/api/v1/documents/{id}", delete_document, "DELETE"),
    R("/api/v1/compare", compare, "POST"), R("/api/v1/conflicts", conflicts), R("/api/v1/assistant", assistant, "POST"), R("/api/v1/law", law, "POST"), R("/api/v1/models", models),
    R("/api/v1/drafts", create_draft, "POST"), R("/api/v1/drafts/{id}/pdf", draft_pdf),
    R("/api/v1/verify", verify_seal, "POST"), R("/api/v1/keys", public_keys),
    R("/api/v1/cases", submit_case, "POST"), R("/api/v1/cases", cases), R("/api/v1/cases/{id}", case_detail),
    R("/api/v1/cases/{id}/claim", claim_case, "POST"), R("/api/v1/cases/{id}/decide", decide_case, "POST"),
    R("/api/v1/audit/verify", audit_check),
    R("/api/v1/audit/checkpoint", audit_checkpoint, "POST"), R("/api/v1/audit/witnesses", audit_witnesses),
    R("/api/v1/digilocker/status", dl_status), R("/api/v1/digilocker/start", dl_start, "POST"),
    R("/api/v1/digilocker/callback", dl_callback),
    R("/api/v1/admin/role", admin_role, "POST"), R("/api/v1/admin/rotate-key", admin_rotate, "POST"),
    Mount("/static", StaticFiles(directory=STATIC)),
], exception_handlers={Fail: on_fail, DBError: on_db})
app = Guard(starlette_app)
