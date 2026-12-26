"""Rehearses the real hosting setup on this machine (Linux with PostgreSQL, run as root):
generated secrets, encrypted database connection, production mode, emailed sign-in codes, backup and restore.
Docker is replaced by a small stand-in, so the containers and the HTTPS proxy are NOT covered.
Usage: python3 tests/deploy_check.py"""
import atexit, os, re, shutil, socket, ssl, subprocess, sys, tempfile, threading, time
from pathlib import Path
import requests
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent.parent))
from app import totp

ROOT = Path(__file__).resolve().parent.parent
PGBIN = sorted(Path("/usr/lib/postgresql").glob("*/bin"))[-1]
PG, APP, MAIL = 5441, 8021, 8025
work = Path(tempfile.mkdtemp()); work.chmod(0o755)
results = []
procs = []

def cleanup():
    """Stop the server and database even if a check crashes."""
    for p in procs: p.kill()
    subprocess.run(f"su postgres -c '{PGBIN}/pg_ctl -D {work}/pg/data -m immediate stop'", shell=True, capture_output=True)
    if results and all(results): shutil.rmtree(work, ignore_errors=True)
atexit.register(cleanup)

def check(name, ok):
    results.append(ok); print(("PASS " if ok else "FAIL ") + name, flush=True)

def sh(cmd, **kw):
    return subprocess.run(cmd, shell=True, check=True, capture_output=True, text=True, **kw).stdout

# ---- a copy of the project, so the real folder gets no secrets or backups ----
proj = work / "project"
shutil.copytree(ROOT, proj, ignore=shutil.ignore_patterns("keys", "secrets", "backups", "__pycache__", "prod.env"))
sec = proj / "deploy/secrets"
sh(f"bash {proj}/deploy/make_secrets.sh")
(sec / "smtp_password").write_text("mail-password")
check("secrets folder is private", oct(sec.stat().st_mode)[-3:] == "700")
check("running it again changes nothing", "Nothing changed" in sh(f"bash {proj}/deploy/make_secrets.sh"))

# ---- database exactly as configured for hosting ----
pg = work / "pg"; pg.mkdir(); shutil.chown(pg, "postgres")
sh(f"su postgres -c '{PGBIN}/initdb -D {pg}/data -U postgres --auth=trust'")
for name in ("db.crt", "db.key"):
    shutil.copy(sec / name, pg / name); shutil.chown(pg / name, "postgres"); (pg / name).chmod(0o600)
shutil.copy(proj / "deploy/pg_hba.conf", pg / "hba"); (pg / "hba").chmod(0o644)
opts = (f"-p {PG} -k {pg} -h 127.0.0.1 -c ssl=on -c ssl_cert_file={pg}/db.crt -c ssl_key_file={pg}/db.key "
        f"-c ssl_min_protocol_version=TLSv1.3 -c hba_file={pg}/hba")
sh(f"su postgres -c \"{PGBIN}/pg_ctl -D {pg}/data -o '{opts}' -l {pg}/log -w start\" >/dev/null")
admin = f"psql -h {pg} -p {PG} -U postgres -v ON_ERROR_STOP=1 -qtA"
sh(f"{admin} -c 'create database convelina'")
sh(f"{admin} -d convelina -f {proj}/sql/schema.sql")
script = (proj / "deploy/set_password.sh").read_text().replace("/run/secrets", str(sec))
sh(f"PGHOST={pg} PGPORT={PG} sh", input=script)
sh(f"{admin} -d convelina -f {proj}/sql/002_features.sql")

from_app = (f"host=db hostaddr=127.0.0.1 port={PG} dbname=convelina user=consolith_app "
            f"sslrootcert={sec}/db_ca.crt")
def try_db(dsn, password):
    r = subprocess.run(["psql", dsn, "-qtAc", "select version from pg_stat_ssl where pid=pg_backend_pid()"],
                       env={**os.environ, "PGPASSWORD": password}, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None
pw = (sec / "db_app_password").read_text().strip()
check("app reaches the database over TLS 1.3 with a verified certificate", try_db(from_app + " sslmode=verify-full", pw) == "TLSv1.3")
check("unencrypted database connection refused", try_db(from_app + " sslmode=disable", pw) is None)
check("wrong database password refused", try_db(from_app + " sslmode=verify-full", "wrong") is None)
check("superuser cannot sign in over the network",
      try_db(from_app.replace("consolith_app", "postgres") + " sslmode=verify-full", (sec / "db_admin_password").read_text()) is None)
check("wrong server name refused", try_db(from_app.replace("host=db ", "host=other ") + " sslmode=verify-full", pw) is None)

# ---- a mail server with STARTTLS ----
sh(f"openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost -addext subjectAltName=DNS:localhost "
   f"-keyout {work}/mail.key -out {work}/mail.crt")
inbox, plaintext_auth = [], []
tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); tls.load_cert_chain(work / "mail.crt", work / "mail.key")
def serve(conn):
    f = conn.makefile("rwb"); secure = False
    def say(t): f.write((t + "\r\n").encode()); f.flush()
    try:
        say("220 localhost")
        while line := f.readline():
            cmd = line.decode().strip().upper()
            if cmd.startswith("EHLO"): say("250-localhost"); say("250 AUTH PLAIN" if secure else "250 STARTTLS")
            elif cmd == "STARTTLS":
                say("220 go"); conn = tls.wrap_socket(conn, server_side=True); f = conn.makefile("rwb"); secure = True
            elif cmd.startswith("AUTH"): plaintext_auth.append(not secure); say("235 ok")
            elif cmd == "DATA":
                say("354 end with ."); data = b""
                while (l := f.readline()) not in (b".\r\n", b""): data += l
                inbox.append(data.decode()); say("250 ok")
            elif cmd == "QUIT": say("221 bye"); break
            else: say("250 ok")
    except OSError:
        pass
srv = socket.create_server(("127.0.0.1", MAIL))
def accept():
    while True:
        c, _ = srv.accept(); threading.Thread(target=serve, args=(c,), daemon=True).start()
threading.Thread(target=accept, daemon=True).start()

# ---- the app in production mode ----
keys = work / "keys"; keys.mkdir(mode=0o700)
env = {"PATH": os.environ["PATH"], "HOME": str(work), "PYTHONPATH": str(proj), "KEY_DIR": str(keys),
       "CONVELINA_ENV": "production", "ALLOWED_HOSTS": "app.example.org", "FORWARDED_ALLOW_IPS": "127.0.0.1",
       "DATABASE_URL": from_app + " sslmode=verify-full", "DATABASE_PASSWORD_FILE": str(sec / "db_app_password"),
       "JWT_SECRET_FILE": str(sec / "jwt_secret"), "FERNET_KEY_FILE": str(sec / "fernet_key"),
       "SIGNING_KEY_PASSWORD_FILE": str(sec / "signing_key_password"),
       "SMTP_HOST": "localhost", "SMTP_PORT": str(MAIL), "SMTP_USER": "u", "SMTP_FROM": "no-reply@example.org",
       "SMTP_PASSWORD_FILE": str(sec / "smtp_password"), "SSL_CERT_FILE": str(work / "mail.crt")}
log = open(work / "app.log", "w")
def start(extra=None):
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(APP),
                          "--proxy-headers", "--no-server-header", "--no-access-log"], cwd=proj, env={**env, **(extra or {})},
                         stdout=log, stderr=log)
    procs.append(p)
    for _ in range(100):
        try:
            if requests.get(f"http://127.0.0.1:{APP}/healthz", timeout=1).ok: break
        except requests.RequestException:
            time.sleep(0.2)
    return p
app = start()
URL = f"http://127.0.0.1:{APP}"
def req(method, path, ip="203.0.113.1", host="app.example.org", **kw):
    h = {"Host": host, "X-Forwarded-For": ip, **kw.pop("headers", {})}
    return requests.request(method, URL + path, headers=h, timeout=30, **kw)

check("health check answers", req("GET", "/healthz").json() == {"ok": True})
r = req("GET", "/")
check("security headers and HSTS sent, server name hidden",
      "max-age" in r.headers.get("strict-transport-security", "") and "content-security-policy" in r.headers and "server" not in r.headers)
check("unknown host refused", req("GET", "/", host="evil.example").status_code == 400)
check("source and secrets are not downloadable",
      all(req("GET", p).status_code in (403, 404) for p in ("/.env", "/static/../config.py", "/static/%2e%2e/config.py",
                                                           "/deploy/secrets/fernet_key")))
r = req("POST", "/api/auth/request", json={"email": "citizen@example.org"})
check("sign-in code is emailed, never shown", r.status_code == 200 and "dev_otp" not in r.json() and len(inbox) == 1)
check("mail password only sent after encryption", plaintext_auth == [False])
code = re.search(r"code is (\d{6})", inbox[0]).group(1)
tok = req("POST", "/api/auth/verify", json={"email": "citizen@example.org", "code": code}).json().get("token")
check("sign in works", bool(tok))
auth = {"Authorization": "Bearer " + (tok or "")}
ups = [req("POST", "/api/v1/documents", headers=auth, files={"file": (f"{n}.png", (ROOT / "samples" / f"{n}.png").read_bytes())})
       for n in ("marksheet", "pan")]
check("documents read and stored", [u.status_code for u in ups] == [201, 201])
found = req("POST", "/api/v1/compare", headers=auth).json()["conflicts"]
d = req("POST", "/api/v1/drafts", headers=auth, json={"conflict_id": found[0]["id"], "template": "one_and_same", "answers": {
    "declarant_name": "Kamesh G", "parent_name": "Gurusamy", "address": "1 Test Street", "place": "Chennai",
    "correct_value": found[0]["val_a"]}})
check("sealed draft created with an encrypted signing key",
      d.status_code == 201 and b"ENCRYPTED" in next(keys.glob("*.pem")).read_bytes())
check("forged token refused", req("GET", "/api/v1/documents", headers={"Authorization": "Bearer x.y.z"}).status_code == 401)
check("oversized request refused", req("POST", "/api/v1/verify", data=b"a" * 200_000).status_code == 413)
codes = [req("POST", "/api/auth/verify", ip="198.51.100.7", json={"email": "a@b.co", "code": "000000"}).status_code for _ in range(12)]
check("code guessing is rate limited", 429 in codes)
check("other visitors are not blocked by it", req("GET", "/api/v1/guide", ip="198.51.100.8").status_code == 200)
app.terminate(); app.wait()
bad = start({"DEV_SHOW_OTP": "1"}); time.sleep(1)
check("unsafe setting stops the server from starting", bad.poll() not in (None, 0))
text = (work / "app.log").read_text()
check("log holds no codes, tokens or passwords", code not in text and (tok or "-") not in text and pw not in text)

# ---- backup and restore through deploy/ctl.sh ----
shim = work / "bin"; shim.mkdir()
(shim / "docker").write_text(f'''#!/usr/bin/env bash
# Stand-in for "docker compose": runs the database and file commands on this machine.
shift; while [[ $1 == -* ]]; do shift 2; done
cmd=$1; shift
run() {{ args=("$@"); PGHOST={pg} PGPORT={PG} exec "${{args[@]//\\/srv/{work}}}"; }}
case $cmd in
  exec) shift; svc=$1; shift; run "$@" ;;
  run) while [[ $1 != --entrypoint ]]; do shift; done; tool=$2; shift 3; run "$tool" "$@" ;;
  *) exit 0 ;;
esac
''')
(shim / "docker").chmod(0o755)
(proj / "deploy/prod.env").write_text("DOMAIN=app.example.org\n")
e = {**os.environ, "PATH": f"{shim}:{os.environ['PATH']}", "GNUPGHOME": str(work / "gnupg")}
(work / "gnupg").mkdir(mode=0o700)
ctl = lambda *a, **kw: subprocess.run(["bash", str(proj / "deploy/ctl.sh"), *a], env=e, capture_output=True, text=True, **kw)
count = lambda: sh(f"{admin} -d convelina -c 'select (select count(*) from documents), (select count(*) from audit_log)'").strip()
before, key_files = count(), sorted(p.name for p in keys.glob("*.pem"))
r = ctl("backup")
files = list((proj / "backups").glob("*.gpg"))
check("backup is written and encrypted", r.returncode == 0 and len(files) == 1 and b"KAMESH" not in files[0].read_bytes()
      and b"BEGIN" not in files[0].read_bytes())
sh(f"{admin} -d convelina -c 'delete from documents'"); shutil.rmtree(keys); keys.mkdir(mode=0o700)
tampered = work / "tampered.gpg"; data = bytearray(files[0].read_bytes()); data[len(data) // 2] ^= 1; tampered.write_bytes(data)
check("altered backup is rejected, data untouched", ctl("restore", str(tampered), input="RESTORE\n").returncode != 0 and count().startswith("0|"))
r = ctl("restore", str(files[0]), input="RESTORE\n")
check("restore brings back records and signing keys",
      r.returncode == 0 and count() == before and sorted(p.name for p in keys.glob("*.pem")) == key_files)
if r.returncode: print(r.stderr[-800:])
app = start()
check("after restore: same login and documents still readable", len(req("GET", "/api/v1/documents", headers=auth).json()) == 2)
ctl("admin", "citizen@example.org")
r = req("GET", "/api/v1/audit/verify", headers=auth)
check("an admin is stopped until the second sign-in step is done", r.status_code == 403 and r.json().get("second_step") is True)
secret = req("POST", "/api/auth/totp/setup", headers=auth).json()["secret"]
two = req("POST", "/api/auth/totp/verify", headers=auth, json={"code": totp.code_at(secret, int(time.time() // 30))}).json()
full = {"Authorization": "Bearer " + two.get("token", "")}
v = req("GET", "/api/v1/audit/verify", headers=full).json()
check("admin command works and the audit chain is intact after restore", v.get("broken_at", "x") is None)
ctl("reset-2fa", "citizen@example.org")
check("lost-phone reset signs the person out and lets them set up again",
      req("GET", "/api/v1/audit/verify", headers=full).status_code == 401)
app.terminate(); app.wait()
print(f"\n{sum(results)} of {len(results)} checks passed")
if not all(results): print("kept for inspection:", work)
sys.exit(0 if all(results) else 1)
