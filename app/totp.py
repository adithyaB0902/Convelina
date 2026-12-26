"""Time-based one-time codes (RFC 6238), as used by authenticator apps."""
import base64, hashlib, hmac, secrets, struct, time

STEP = 30

def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()

def code_at(secret: str, step: int) -> str:
    mac = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    at = mac[-1] & 0x0F
    return f"{(struct.unpack('>I', mac[at:at + 4])[0] & 0x7FFFFFFF) % 10**6:06d}"

def match(secret: str, code: str, now=None):
    """The time step the code belongs to (one step of clock drift allowed), or None."""
    code = code.strip().replace(" ", "")
    if len(code) != 6 or not code.isascii() or not code.isdigit(): return None
    step = int((time.time() if now is None else now) // STEP)
    for s in (step - 1, step, step + 1):
        if hmac.compare_digest(code_at(secret, s), code): return s
    return None
