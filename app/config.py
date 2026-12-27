import os, secrets
from pathlib import Path

def env(name, default=""):
    """A setting from the environment, or from the file named by NAME_FILE (container secrets)."""
    path = os.getenv(name + "_FILE")
    if path:
        return Path(path).read_text().strip()
    return os.getenv(name, default)

ROOT = Path(__file__).resolve().parent.parent
ENV = os.getenv("CONVELINA_ENV", "development")
DSN = os.getenv("DATABASE_URL", "host=127.0.0.1 port=5433 dbname=convelina user=consolith_app password=app_dev_password")
if env("DATABASE_PASSWORD"):
    DSN += " password='" + env("DATABASE_PASSWORD").replace("\\", "\\\\").replace("'", "\\'") + "'"
ALLOWED_HOSTS = [h.strip().lower() for h in os.getenv("ALLOWED_HOSTS", "").split(",") if h.strip()]
MAX_JSON = 64 * 1024
KEY_DIR = Path(os.getenv("KEY_DIR", ROOT / "keys"))
DEV_SHOW_OTP = os.getenv("DEV_SHOW_OTP", "0") == "1"
OCR_LANG = os.getenv("OCR_LANG", "eng")
MIN_OCR_CONFIDENCE = float(os.getenv("MIN_OCR_CONFIDENCE", "80"))
SIMILARITY_FLOOR = 0.55
MAX_UPLOAD = 10 * 1024 * 1024
MAX_PDF_PAGES = 3
OCR_JOBS = int(os.getenv("OCR_JOBS", "") or min(3, os.cpu_count() or 1))     # files read at the same time
MAX_DOCUMENTS = int(os.getenv("MAX_DOCUMENTS", "30"))        # per account
# Officers and admins must use an authenticator app. On by default in production.
REQUIRE_MFA = os.getenv("REQUIRE_MFA", "1" if ENV == "production" else "0") == "1"
RATE_SCALE = int(os.getenv("RATE_SCALE", "1"))
RETENTION_DAYS = int(os.getenv("RETENTION_DAYS", "30"))
GEMINI_API_KEY = env("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "")

def _dev_secret(name, make):
    """Read a secret from the environment. In development only, generate and persist one."""
    if env(name):
        return env(name)
    if ENV == "production":
        raise RuntimeError(f"{name} must be set in production")
    KEY_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = KEY_DIR / f"{name}.dev"
    if not path.exists():
        path.write_text(make()); path.chmod(0o600)
    return path.read_text().strip()

def jwt_secret():
    s = _dev_secret("JWT_SECRET", lambda: secrets.token_urlsafe(48))
    if len(s) < 32: raise RuntimeError("JWT_SECRET must be at least 32 characters")
    return s

def fernet_key():
    from cryptography.fernet import Fernet
    return _dev_secret("FERNET_KEY", lambda: Fernet.generate_key().decode())

def production_problems():
    """Every unsafe setting, so a server with weak settings never starts."""
    bad = []
    for name, size in (("JWT_SECRET", 32), ("FERNET_KEY", 44), ("SIGNING_KEY_PASSWORD", 16)):
        if len(env(name)) < size:
            bad.append(f"{name} must be set (at least {size} characters)")
    for name in ("SMTP_HOST", "SMTP_FROM", "SMTP_USER", "SMTP_PASSWORD"):
        if not env(name):
            bad.append(f"{name} must be set so sign-in codes can be emailed")
    if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
        bad.append("ALLOWED_HOSTS must list your domain name")
    if DEV_SHOW_OTP:
        bad.append("DEV_SHOW_OTP cannot be used in production")
    if not REQUIRE_MFA:
        bad.append("REQUIRE_MFA must be on")
    if any(len(k.strip()) != 44 for k in env("FERNET_KEY").split(",")):
        bad.append("FERNET_KEY must be one key, or several separated by commas")
    if RATE_SCALE != 1:
        bad.append("RATE_SCALE must be 1")
    if "app_dev_password" in DSN:
        bad.append("DATABASE_URL uses the development password")
    if "user=postgres" in DSN:
        bad.append("the app must not connect as the database superuser")
    local = any(x in DSN for x in ("host=127.0.0.1", "host=localhost", "host=/"))
    if not local and "sslmode=verify-full" not in DSN:
        bad.append("a remote database needs sslmode=verify-full in DATABASE_URL")
    if env("DIGILOCKER_BASE") and not env("DIGILOCKER_BASE").startswith("https://"):
        bad.append("DIGILOCKER_BASE must use https")
    return bad

if ENV == "production" and production_problems():
    raise RuntimeError("Unsafe production settings:\n - " + "\n - ".join(production_problems()))
