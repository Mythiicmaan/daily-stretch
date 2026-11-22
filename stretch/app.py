"""FastAPI application factory."""

from __future__ import annotations

import hashlib

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from . import __version__
from .auth import GuardMiddleware, LoginLimiter
from .clock import Clock
from .config import STATIC_DIR, TEMPLATES_DIR, Config, load_config
from .content import Content, get_content
from .db import make_engine, make_sessionmaker, migrate
from .prefs import load_prefs
from .web import router


def static_version() -> str:
    """A short hash of the app shell, so browsers and the service worker pick up changes."""
    h = hashlib.sha256(__version__.encode())
    for rel in ("css/app.css", "js/app.js", "js/sw.js"):
        h.update((STATIC_DIR / rel).read_bytes())
    return h.hexdigest()[:10]


def create_app(
    cfg: Config | None = None, *, clock: Clock | None = None, content: Content | None = None
) -> FastAPI:
    cfg = cfg or load_config()
    app = FastAPI(
        title="Daily Stretch", version=__version__, docs_url=None, redoc_url=None, openapi_url=None
    )
    engine = make_engine(cfg.paths.db)
    migrate(engine)
    st = app.state
    st.cfg = cfg
    st.engine = engine
    st.sessionmaker = make_sessionmaker(engine)
    st.content = content or get_content()
    st.clock = clock or Clock(cfg.timezone)
    st.limiter = LoginLimiter()
    st.templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
    st.static_version = static_version()
    st.templates.env.globals["static_v"] = st.static_version

    def pin_required() -> bool:
        with st.sessionmaker() as s:
            return bool(load_prefs(s, st.content).pin_hash)

    st.pin_required = pin_required

    app.add_middleware(GuardMiddleware)
    app.add_middleware(
        SessionMiddleware,
        secret_key=cfg.session_secret,
        session_cookie="stretch_session",
        max_age=60 * 60 * 24 * 90,
        same_site="lax",
        https_only=False,  # the desktop uses http://localhost; the phone reaches it over HTTPS
    )
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    app.include_router(router)

    @app.get("/health")
    def health(request: Request) -> dict:
        return {"status": "ok", "app": "daily-stretch", "version": __version__}

    return app
