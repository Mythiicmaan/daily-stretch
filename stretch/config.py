"""Paths and configuration. Everything private lives under ``STRETCH_DATA_DIR``."""

from __future__ import annotations

import os
import secrets
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = r"C:\StretchData"
EXAMPLE_CONFIG = ROOT / "config.example.toml"
CONTENT_DIR = ROOT / "content"
STATIC_DIR = ROOT / "static"
TEMPLATES_DIR = ROOT / "stretch" / "templates"


@dataclass(frozen=True)
class Paths:
    data_dir: Path

    @property
    def db(self) -> Path:
        return self.data_dir / "stretch.db"

    @property
    def config(self) -> Path:
        return self.data_dir / "config.toml"

    @property
    def logs(self) -> Path:
        return self.data_dir / "logs"


@dataclass(frozen=True)
class Config:
    paths: Paths
    host: str = "127.0.0.1"
    port: int = 8767
    timezone: str = ""
    session_secret: str = ""
    push: dict = field(default_factory=dict)
    email: dict = field(default_factory=dict)
    backup_dir: str = ""


def data_dir_from_env() -> Path:
    return Path(os.environ.get("STRETCH_DATA_DIR", DEFAULT_DATA_DIR))


def ensure_config(paths: Paths) -> None:
    """Create ``config.toml`` from the example on first run, with a fresh session secret."""
    paths.data_dir.mkdir(parents=True, exist_ok=True)
    paths.logs.mkdir(parents=True, exist_ok=True)
    if paths.config.exists():
        return
    text = EXAMPLE_CONFIG.read_text(encoding="utf-8")
    text = text.replace('session_secret = ""', f'session_secret = "{secrets.token_urlsafe(32)}"', 1)
    paths.config.write_text(text, encoding="utf-8")


def load_config(paths: Paths | None = None) -> Config:
    paths = paths or Paths(data_dir_from_env())
    ensure_config(paths)
    raw = tomllib.loads(paths.config.read_text(encoding="utf-8"))
    server = raw.get("server", {})
    app = raw.get("app", {})
    secret = app.get("session_secret") or ""
    if not secret:
        raise RuntimeError(f"session_secret is empty in {paths.config}; delete it to regenerate")
    return Config(
        paths=paths,
        host=server.get("host", "127.0.0.1"),
        port=int(server.get("port", 8767)),
        timezone=app.get("timezone", ""),
        session_secret=secret,
        push=raw.get("push", {}),
        email=raw.get("email", {}),
        backup_dir=raw.get("backup", {}).get("dir", ""),
    )
