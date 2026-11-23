"""Who is using the app, cross-site POST refusal, and security headers.

- Before the owner has set up a profile, every page leads to ``/setup``.
- Each device remembers which profiles have entered their PIN on it (a signed, long-lived
  cookie). After the first PIN on a device, picking your profile is enough.
- ``/api/summary`` is readable by direct local requests (the family dashboard on this PC)
  without a profile; through ``tailscale serve`` it needs a signed-in profile.
"""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response

from .auth import CSP, is_direct_local, same_origin
from .models import Profile
from .profiles import needs_setup

PUBLIC_PATHS = ("/setup", "/health", "/manifest.webmanifest", "/sw.js", "/favicon.ico")
PUBLIC_PREFIXES = ("/static/", "/icons/", "/who")
LOCAL_API = ("/api/summary",)


def trusted_ids(request: Request) -> list[int]:
    return [int(i) for i in request.session.get("trusted", []) if str(i).isdigit()]


def sign_in(request: Request, profile_id: int, *, trust: bool) -> None:
    trusted = trusted_ids(request)
    if trust and profile_id not in trusted:
        trusted.append(profile_id)
    request.session["trusted"] = trusted
    request.session["pid"] = profile_id


def sign_out(request: Request) -> None:
    """Forget the current profile on this device (its PIN is needed again next time)."""
    pid = request.session.get("pid")
    request.session["trusted"] = [i for i in trusted_ids(request) if i != pid]
    request.session.pop("pid", None)


def current(request: Request) -> dict:
    """The signed-in profile, set by the middleware: {'id', 'name', 'is_admin'}."""
    return request.scope.get("profile") or {}


def _deny(request: Request, to: str) -> Response:
    path = request.url.path
    if path.startswith("/api/"):
        return JSONResponse({"error": "sign in first"}, status_code=401)
    if request.headers.get("hx-request"):
        resp = Response(status_code=401)
        resp.headers["HX-Redirect"] = to
        return resp
    return RedirectResponse(to, status_code=303)


class GuardMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        path = request.url.path
        if request.method not in ("GET", "HEAD", "OPTIONS") and not same_origin(request):
            return PlainTextResponse("Cross-site request refused.", status_code=403)

        public = path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES)
        if not public:
            with request.app.state.sessionmaker() as s:
                if needs_setup(s):
                    return _deny(request, "/setup")
                pid = request.session.get("pid")
                profile = s.get(Profile, pid) if isinstance(pid, int) else None
                ok = profile is not None and pid in trusted_ids(request)
                if ok:
                    request.scope["profile"] = {
                        "id": profile.id,
                        "name": profile.name,
                        "is_admin": profile.is_admin,
                    }
            if not ok and not (path in LOCAL_API and is_direct_local(request)):
                return _deny(request, "/who")

        response = await call_next(request)
        h = response.headers
        h.setdefault("Content-Security-Policy", CSP)
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("Referrer-Policy", "same-origin")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        if not path.startswith(("/static/", "/icons/")):
            h.setdefault("Cache-Control", "no-store")
        return response
