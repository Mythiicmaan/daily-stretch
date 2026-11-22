"""Run the app: ``python -m stretch`` (loopback only, port 8767)."""

from __future__ import annotations

import ipaddress
import sys

import uvicorn

from .config import load_config


def main() -> int:
    cfg = load_config()
    if not ipaddress.ip_address(cfg.host).is_loopback:
        print(f"Refusing to bind to {cfg.host}: this app listens on loopback only.")
        return 1
    uvicorn.run(
        "stretch.app:create_app",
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
