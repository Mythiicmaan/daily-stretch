"""FastAPI application factory."""

from __future__ import annotations

from fastapi import FastAPI

from . import __version__
from .config import Config, load_config


def create_app(cfg: Config | None = None) -> FastAPI:
    cfg = cfg or load_config()
    app = FastAPI(title="Daily Stretch", version=__version__, docs_url=None, redoc_url=None)
    app.state.cfg = cfg

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "app": "daily-stretch", "version": __version__}

    return app
