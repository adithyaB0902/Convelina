"""Ed25519 attestation over canonical JSON (RFC 8785 subset: string values, ASCII keys)."""
import base64, hashlib, json, os, secrets
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.exceptions import InvalidSignature
from . import config

def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()

def sha256(b) -> str:
    return hashlib.sha256(bytes(b)).hexdigest()

def _password():
    p = config.env("SIGNING_KEY_PASSWORD")
    if not p and config.ENV == "production":
        raise RuntimeError("SIGNING_KEY_PASSWORD must be set in production")
    return (p or "dev-only-password").encode()

def public_pem(priv):
    return priv.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()

def new_key():
    priv, kid = Ed25519PrivateKey.generate(), "k" + secrets.token_hex(6)
    config.KEY_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = config.KEY_DIR / f"{kid}.pem"
    path.write_bytes(priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                        serialization.BestAvailableEncryption(_password())))
    path.chmod(0o600)
    return kid, public_pem(priv)

def load_key(kid):
    return serialization.load_pem_private_key((config.KEY_DIR / f"{kid}.pem").read_bytes(), _password())

def sign(kid, payload) -> bytes:
    return load_key(kid).sign(canonical(payload))

def qr_text(payload, signature) -> str:
    return canonical({"p": payload, "s": base64.b64encode(signature).decode()}).decode()

def verify(qr: str, pem: str):
    """Offline check. `pem` must come from a trusted registry, never from the QR itself."""
    try:
        o = json.loads(qr)
        serialization.load_pem_public_key(pem.encode()).verify(base64.b64decode(o["s"]), canonical(o["p"]))
        return o["p"]
    except (InvalidSignature, ValueError, KeyError, TypeError):
        return None
