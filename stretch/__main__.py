"""Run the app: ``python -m stretch`` (loopback only, port 8767), with reminders."""

from __future__ import annotations

import ipaddress
import logging
import sys
from logging.handlers import RotatingFileHandler

import uvicorn

from .config import load_config


def setup_logging(logs_dir) -> None:
    logs_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        logs_dir / "stretch.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger("stretch")
    root.setLevel(logging.INFO)
    root.addHandler(handler)


def main() -> int:
    cfg = load_config()
    if not ipaddress.ip_address(cfg.host).is_loopback:
        print(f"Refusing to bind to {cfg.host}: this app listens on loopback only.")
        return 1
    setup_logging(cfg.paths.logs)
    uvicorn.run(
        "stretch.app:create_server_app",
        factory=True,
        host=cfg.host,
        port=cfg.port,
        proxy_headers=True,
        forwarded_allow_ips="127.0.0.1",
        log_level="info",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
