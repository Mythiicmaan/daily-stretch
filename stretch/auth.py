"""Optional PIN login, request guards, and security headers.

- The PIN is stored only as a salted scrypt hash in the ``setting`` table.
- Wrong PINs are rate-limited: after 5 misses in a row the login is locked for 5 minutes,
  doubling on each further miss (up to an hour).
- The login cookie is signed (Starlette SessionMiddleware) with the secret from config.toml.
- POSTs whose Origin is another site are refused (defense in depth on top of SameSite=Lax).
- ``/api/summary`` is readable without a PIN only by direct local requests (not via
  ``tailscale serve``), so the future family dashboard on this PC can poll it.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import secrets
import time
from dataclasses import dataclass, field
from urllib.parse import urlparse

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response

SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}
PUBLIC_PATHS = ("/login", "/health", "/manifest.webmanifest", "/sw.js", "/favicon.ico")
PUBLIC_PREFIXES = ("/static/", "/icons/")
LOCAL_API = ("/api/summary",)

CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
    "connect-src 'self'; font-src 'self'; manifest-src 'self'; worker-src 'self'; "
    "frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'"
)


def hash_pin(pin: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(pin.encode(), salt=salt, **SCRYPT)
    return f"scrypt${SCRYPT['n']}${SCRYPT['r']}${SCRYPT['p']}${salt.hex()}${digest.hex()}"


def verify_pin(pin: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        algo, n, r, p, salt_hex, digest_hex = stored.split("$")
        if algo != "scrypt":
            return False
        digest = hashlib.scrypt(
            pin.encode(),
            salt=bytes.fromhex(salt_hex),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(bytes.fromhex(digest_hex)),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), digest_hex)


def valid_new_pin(pin: str) -> bool:
    return pin.isdigit() and 4 <= len(pin) <= 8


@dataclass
class LoginLimiter:
    max_misses: int = 5
    base_lock: float = 300.0
    max_lock: float = 3600.0
    _state: dict[str, tuple[int, float]] = field(default_factory=dict)
    now: callable = time.monotonic

    def locked_for(self, key: str) -> float:
        _, until = self._state.get(key, (0, 0.0))
        return max(0.0, until - self.now())

    def miss(self, key: str) -> None:
        misses, _ = self._state.get(key, (0, 0.0))
        misses += 1
        until = 0.0
        if misses >= self.max_misses:
            lock = min(self.max_lock, self.base_lock * 2 ** (misses - self.max_misses))
            until = self.now() + lock
        self._state[key] = (misses, until)

    def success(self, key: str) -> None:
        self._state.pop(key, None)


def client_key(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def is_direct_local(request: Request) -> bool:
    """A request made on this PC straight to the app, not through tailscale serve."""
    if any(h in request.headers for h in ("x-forwarded-for", "x-forwarded-host", "forwarded")):
        return False
    if any(h.lower().startswith("tailscale-") for h in request.headers):
        return False
    host = request.client.host if request.client else ""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def same_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    if not origin or origin == "null":
        return origin is None
    netloc = urlparse(origin).netloc.lower()
    allowed = {
        request.headers.get("host", "").lower(),
        request.headers.get("x-forwarded-host", "").lower(),
    }
    return netloc in allowed


class GuardMiddleware(BaseHTTPMiddleware):
    """Login check (when a PIN is set), cross-site POST check, and security headers."""

    async def dispatch(self, request: Request, call_next) -> Response:
        path = request.url.path
        if request.method not in ("GET", "HEAD", "OPTIONS") and not same_origin(request):
            return PlainTextResponse("Cross-site request refused.", status_code=403)

        public = path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES)
        if not public and request.app.state.pin_required() and not request.session.get("auth"):
            if path in LOCAL_API and is_direct_local(request):
                pass
            elif path.startswith("/api/"):
                return JSONResponse({"error": "login required"}, status_code=401)
            elif request.headers.get("hx-request"):
                resp = Response(status_code=401)
                resp.headers["HX-Redirect"] = "/login"
                return resp
            else:
                return RedirectResponse("/login", status_code=303)

        response = await call_next(request)
        h = response.headers
        h.setdefault("Content-Security-Policy", CSP)
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("Referrer-Policy", "no-referrer")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        if not path.startswith(("/static/", "/icons/")):
            h.setdefault("Cache-Control", "no-store")
        return response
