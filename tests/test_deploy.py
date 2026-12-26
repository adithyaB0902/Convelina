"""Production-mode settings and request guards. No server needed."""
import asyncio, json, os, subprocess, sys
from pathlib import Path
from app import config
from app.security import Guard, RateLimiter

ROOT = Path(__file__).resolve().parent.parent
GOOD = {"CONVELINA_ENV": "production", "JWT_SECRET": "j" * 48, "FERNET_KEY": "k" * 43 + "=",
        "SIGNING_KEY_PASSWORD": "s" * 24, "SMTP_HOST": "mail.example.org", "SMTP_FROM": "no-reply@example.org",
        "SMTP_USER": "u", "SMTP_PASSWORD": "p", "ALLOWED_HOSTS": "app.example.org",
        "DATABASE_URL": "host=db dbname=convelina user=consolith_app sslmode=verify-full", "DATABASE_PASSWORD": "x" * 32}

def boot(extra=None, drop=()):
    env = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/tmp"), **GOOD, **(extra or {})}
    for k in drop: env.pop(k)
    return subprocess.run([sys.executable, "-c", "import app.config"], cwd=ROOT, env=env, capture_output=True, text=True)

def test_good_production_settings_start():
    assert boot().returncode == 0

def test_unsafe_settings_refuse_to_start():
    cases = [({"DEV_SHOW_OTP": "1"}, ()), ({"RATE_SCALE": "20"}, ()), ({"ALLOWED_HOSTS": "*"}, ()),
             ({"DATABASE_URL": "host=db user=consolith_app"}, ()),
             ({"DATABASE_URL": "host=127.0.0.1 user=postgres"}, ()), ({"JWT_SECRET": "short"}, ())]
    cases += [({}, (k,)) for k in ("JWT_SECRET", "FERNET_KEY", "SIGNING_KEY_PASSWORD", "SMTP_HOST", "ALLOWED_HOSTS")]
    for extra, drop in cases:
        r = boot(extra, drop)
        assert r.returncode != 0 and "Unsafe production settings" in r.stderr, (extra, drop)

def test_secret_can_come_from_a_file(tmp_path):
    p = tmp_path / "jwt"; p.write_text("f" * 48 + "\n")
    assert boot({"JWT_SECRET_FILE": str(p)}, ("JWT_SECRET",)).returncode == 0

def call(guard, path="/api/v1/x", method="POST", host=b"app.example.org", chunks=(b"",), length=None):
    headers = [(b"host", host)] + ([(b"content-length", length)] if length else [])
    queue = [{"type": "http.request", "body": c, "more_body": i < len(chunks) - 1} for i, c in enumerate(chunks)]
    sent = []
    async def receive(): return queue.pop(0)
    async def send(m): sent.append(m)
    asyncio.run(guard({"type": "http", "method": method, "path": path, "headers": headers, "client": ("1.2.3.4", 1)},
                      receive, send))
    return sent[0]["status"]

async def echo(scope, receive, send):
    while (await receive())["more_body"]: pass
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b""})

def test_unknown_host_is_refused(monkeypatch):
    monkeypatch.setattr(config, "ALLOWED_HOSTS", ["app.example.org"])
    g = Guard(echo, RateLimiter())
    assert call(g) == 200 and call(g, host=b"app.example.org:443") == 200
    assert call(g, host=b"evil.example") == 400
    assert call(g, path="/healthz", method="GET", host=b"127.0.0.1") == 200

def test_oversized_bodies_are_refused():
    g = Guard(echo, RateLimiter(1000))
    big = b"a" * 40_000
    assert call(g, length=b"999999") == 413
    assert call(g, chunks=(big, big)) == 413                       # no length header
    assert call(g, chunks=(big, b"a")) == 200
    assert call(g, path="/api/v1/documents", chunks=(big, big)) == 200

def test_address_flood_does_not_reset_limits():
    r = RateLimiter()
    for _ in range(10): assert r.allow("attacker", "/api/auth/request", now=100)
    for i in range(10_100): r.allow(f"10.{i}", "/api/x", now=10)
    r.allow("other", "/api/x", now=100)
    assert not r.allow("attacker", "/api/auth/request", now=101)
