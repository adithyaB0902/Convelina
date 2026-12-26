"""DigiLocker Requester API (spec v1.12): OAuth 2 with PKCE. Works only with partner credentials.
The access token is used once and never stored."""
import base64, hashlib, hmac, json, os, secrets, time, urllib.error, urllib.parse, urllib.request

from . import config

class DigiLockerError(RuntimeError):
    pass

def settings():
    s = {k: config.env("DIGILOCKER_" + k.upper()) for k in ("client_id", "client_secret", "redirect_uri")}
    s["base"] = os.getenv("DIGILOCKER_BASE", "https://api.digitallocker.gov.in/public/")
    return s if all(s.values()) else None

_pending = {}       # state -> (user id, PKCE verifier, browser cookie, expiry). One server process only.

def start(uid):
    s = settings()
    if not s: raise DigiLockerError("DigiLocker is not set up on this server")
    now = time.time()
    for k in [k for k, v in _pending.items() if v[3] < now or v[0] == uid]: _pending.pop(k)
    state, verifier, cookie = secrets.token_urlsafe(24), secrets.token_urlsafe(48), secrets.token_urlsafe(24)
    _pending[state] = (uid, verifier, cookie, now + 600)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    q = urllib.parse.urlencode({"response_type": "code", "client_id": s["client_id"], "redirect_uri": s["redirect_uri"],
                                "state": state, "code_challenge": challenge, "code_challenge_method": "S256"})
    return s["base"] + "oauth2/1/authorize?" + q, cookie

def take(state, cookie):
    """One use only, and only from the browser that started it (stops someone else's consent reaching your account)."""
    v = _pending.pop(state, None)
    if not v or v[3] < time.time() or not cookie or not hmac.compare_digest(v[2].encode(), cookie.encode()):
        raise DigiLockerError("The DigiLocker link expired or was not started in this browser")
    return v[0], v[1]

def _call(url, data=None, token=None):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data else None,
                                 headers={"Authorization": "Bearer " + token} if token else {})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read(11 * 1024 * 1024), r.headers
    except (urllib.error.URLError, OSError):
        raise DigiLockerError("DigiLocker did not answer. Try again later")

def fetch(code, verifier):
    """Returns a list of (bytes, is_eaadhaar). Every file must carry a matching HMAC."""
    s = settings(); base = s["base"]
    try:
        token = json.loads(_call(base + "oauth2/1/token", {"code": code, "grant_type": "authorization_code",
            "client_id": s["client_id"], "client_secret": s["client_secret"], "redirect_uri": s["redirect_uri"],
            "code_verifier": verifier})[0])["access_token"]
    except (ValueError, KeyError):
        raise DigiLockerError("DigiLocker refused the sign-in")
    def file(path):
        body, headers = _call(base + path, token=token)
        want = base64.b64encode(hmac.new(s["client_secret"].encode(), body, hashlib.sha256).digest()).decode()
        if not hmac.compare_digest(want.encode(), (headers.get("hmac") or "").encode()):
            raise DigiLockerError("A file from DigiLocker failed its integrity check")
        return body
    files = [(file("oauth2/3/xml/eaadhaar"), True)]
    try: items = json.loads(_call(base + "oauth2/2/files/issued", token=token)[0])["items"]
    except (ValueError, KeyError): items = []
    for it in items[:6]:
        if "application/pdf" in str(it.get("mime")) and it.get("uri"):
            files.append((file("oauth2/1/file/uri/" + urllib.parse.quote(str(it["uri"]), safe="")), False))
    return files
