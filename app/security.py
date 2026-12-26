"""Request limits and browser protections."""
import json, time
from collections import deque
from . import config

# (path prefix, requests, seconds). First match wins.
RULES = [("/api/auth/", 10, 60), ("/api/v1/quick-check", 30, 60), ("/api/v1/verify", 30, 60),
         ("/api/v1/documents", 30, 60), ("/api/", 120, 60)]

class RateLimiter:
    """In-memory sliding window per client address. One process only."""
    def __init__(self, scale=1): self.hits, self.scale = {}, scale
    def _prune(self, now):
        """Drop idle entries first, so a flood of new addresses cannot reset active limits."""
        longest = max(w for _, _, w in RULES)
        for k in [k for k, q in self.hits.items() if not q or q[-1] <= now - longest]: del self.hits[k]
        if len(self.hits) > 10_000:                   # still full: forget the quietest addresses
            for k in sorted(self.hits, key=lambda k: len(self.hits[k]))[:len(self.hits) - 8_000]: del self.hits[k]

    def allow(self, client, path, now=None):
        now = time.monotonic() if now is None else now
        for prefix, limit, window in RULES:
            if path.startswith(prefix):
                if len(self.hits) > 10_000: self._prune(now)
                q = self.hits.setdefault((client, prefix), deque())
                while q and q[0] <= now - window: q.popleft()
                if len(q) >= limit * self.scale: return False
                q.append(now)
                return True
        return True

CSP = ("default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'; "
       "frame-ancestors 'none'")

class TooLarge(Exception):
    pass

def body_limit(method, path):
    return config.MAX_UPLOAD + 4096 if method == "POST" and path == "/api/v1/documents" else config.MAX_JSON

def host_of(scope):
    host = dict(scope["headers"]).get(b"host", b"").decode("latin-1").lower()
    return host[:host.find("]") + 1] if host.startswith("[") else host.split(":")[0]

class Guard:
    def __init__(self, app, limiter=None):
        self.app, self.limiter = app, limiter or RateLimiter(config.RATE_SCALE)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        if scope["type"] != "http":
            return                                  # no websockets in this app
        headers = [(b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"no-referrer"),
                   (b"cache-control", b"no-store"), (b"content-security-policy", CSP.encode()),
                   (b"x-frame-options", b"DENY"), (b"cross-origin-opener-policy", b"same-origin"),
                   (b"cross-origin-resource-policy", b"same-origin"),
                   (b"permissions-policy", b"camera=(self), microphone=(self), geolocation=()")]
        if config.ENV == "production":
            headers.append((b"strict-transport-security", b"max-age=31536000; includeSubDomains"))
            headers[3] = (b"content-security-policy", (CSP + "; upgrade-insecure-requests").encode())

        async def refuse(status, message, extra=()):
            body = json.dumps({"error": message}).encode()
            await send({"type": "http.response.start", "status": status,
                        "headers": headers + [(b"content-type", b"application/json"), *extra]})
            await send({"type": "http.response.body", "body": body})

        path = scope["path"]
        if path != "/healthz":                      # the container health check calls by address
            if config.ALLOWED_HOSTS and host_of(scope) not in config.ALLOWED_HOSTS:
                return await refuse(400, "Unknown host")
            if not self.limiter.allow((scope.get("client") or ("?",))[0], path):
                return await refuse(429, "Too many requests. Wait a minute and try again", [(b"retry-after", b"60")])

        limit = body_limit(scope["method"], path)
        length = dict(scope["headers"]).get(b"content-length")
        if length is not None and (not length.isdigit() or int(length) > limit):
            return await refuse(413, "Request too large")

        received, started = 0, False
        async def limited():                        # also counts bodies sent without a length
            nonlocal received
            msg = await receive()
            if msg["type"] == "http.request":
                received += len(msg.get("body", b""))
                if received > limit: raise TooLarge
            return msg

        async def wrapped(msg):
            nonlocal started
            if msg["type"] == "http.response.start":
                started = True
                msg["headers"] += headers
            await send(msg)
        try:
            await self.app(scope, limited, wrapped)
        except TooLarge:
            if not started: await refuse(413, "Request too large")
