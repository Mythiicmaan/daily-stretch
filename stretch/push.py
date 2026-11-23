"""Web Push (phone notifications) with VAPID keys from config.toml.

    python -m stretch.push --generate-keys     # writes keys into %STRETCH_DATA_DIR%\\config.toml

Payloads are encrypted end to end (aes128gcm), so the browser's push service (Apple's or
Google's) only relays them. Subscriptions that the push service reports as gone (404/410)
are deleted; every other failure is reported back so it can be shown and logged.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid02, b64urlencode
from pywebpush import WebPushException, webpush
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import PushSubscription

log = logging.getLogger("stretch.push")


def generate_keys() -> tuple[str, str]:
    """(private, public) as base64url. The public key is what the browser subscribes with."""
    v = Vapid02()
    v.generate_keys()
    priv = v.private_key.private_numbers().private_value.to_bytes(32, "big")
    pub = v.public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return b64urlencode(priv), b64urlencode(pub)


def write_keys_to_config(path: Path, *, force: bool = False) -> bool:
    """Fill in the [push] keys in config.toml. Returns False if keys were already there."""
    text = path.read_text(encoding="utf-8")
    if re.search(r'^vapid_private_key\s*=\s*"[^"]+"', text, re.M) and not force:
        return False
    priv, pub = generate_keys()
    for name, value in (("vapid_public_key", pub), ("vapid_private_key", priv)):
        text, n = re.subn(rf'^{name}\s*=\s*".*"$', f'{name} = "{value}"', text, count=1, flags=re.M)
        if n != 1:
            raise RuntimeError(f"{name} not found in {path}")
    path.write_text(text, encoding="utf-8")
    return True


@dataclass
class SendResult:
    sent: int = 0
    failed: int = 0
    removed: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.sent > 0 and self.failed == 0


class PushSender:
    def __init__(self, push_cfg: dict, send=webpush):
        self.public_key = push_cfg.get("vapid_public_key", "") or ""
        self.private_key = push_cfg.get("vapid_private_key", "") or ""
        self.subject = push_cfg.get("vapid_subject") or "mailto:owner@example.com"
        self._send = send

    @property
    def ready(self) -> bool:
        return bool(self.public_key and self.private_key)

    def send(
        self,
        db: Session,
        profile_id: int,
        title: str,
        body: str,
        url: str = "/",
        tag: str = "stretch",
    ) -> SendResult:
        res = SendResult()
        if not self.ready:
            res.errors.append(
                "Phone notifications aren't set up on the server yet (no VAPID keys)."
            )
            res.failed = 1
            return res
        subs = list(
            db.scalars(select(PushSubscription).where(PushSubscription.profile_id == profile_id))
        )
        if not subs:
            res.errors.append("No phone has notifications turned on for this profile.")
            res.failed = 1
            return res
        if not url.startswith("/") or url.startswith("//"):
            url = "/"
        payload = json.dumps({"title": title, "body": body, "url": url, "tag": tag})
        vapid = Vapid02.from_raw(self.private_key.encode())
        for sub in subs:
            try:
                self._send(
                    subscription_info={
                        "endpoint": sub.endpoint,
                        "keys": {"p256dh": sub.p256dh, "auth": sub.auth},
                    },
                    data=payload,
                    vapid_private_key=vapid,
                    vapid_claims={"sub": self.subject},
                    ttl=3600,
                    timeout=15,
                )
                res.sent += 1
            except WebPushException as exc:
                status = getattr(exc.response, "status_code", None)
                if status in (404, 410):
                    db.delete(sub)
                    res.removed += 1
                    log.info("push subscription %s is gone (%s); removed", sub.id, status)
                else:
                    res.failed += 1
                    res.errors.append(f"Push service said {status or 'error'}: {str(exc)[:160]}")
                    log.warning("push to subscription %s failed: %s", sub.id, exc)
            except Exception as exc:  # network errors, bad keys
                res.failed += 1
                res.errors.append(f"Couldn't reach the push service: {str(exc)[:160]}")
                log.warning("push to subscription %s failed: %s", sub.id, exc)
        if res.sent == 0 and res.removed and not res.errors:
            res.errors.append("This phone's subscription expired. Turn notifications on again.")
            res.failed = max(res.failed, 1)
        db.flush()
        return res


def save_subscription(db: Session, clock, profile_id: int, data: dict, user_agent: str) -> None:
    endpoint = str(data.get("endpoint", ""))
    keys = data.get("keys") or {}
    p256dh, auth = str(keys.get("p256dh", "")), str(keys.get("auth", ""))
    if not endpoint.startswith("https://") or len(endpoint) > 2000 or not p256dh or not auth:
        raise ValueError("That doesn't look like a push subscription.")
    if len(p256dh) > 200 or len(auth) > 100:
        raise ValueError("That doesn't look like a push subscription.")
    existing = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == endpoint))
    if existing:  # the same phone, maybe now used by a different profile
        existing.profile_id = profile_id
        existing.p256dh, existing.auth = p256dh, auth
        existing.user_agent = user_agent[:300]
    else:
        db.add(
            PushSubscription(
                profile_id=profile_id,
                endpoint=endpoint,
                p256dh=p256dh,
                auth=auth,
                user_agent=user_agent[:300],
                created_at=clock.utcnow(),
            )
        )
    db.flush()


def remove_subscription(db: Session, profile_id: int, endpoint: str) -> bool:
    sub = db.scalar(
        select(PushSubscription).where(
            PushSubscription.endpoint == endpoint, PushSubscription.profile_id == profile_id
        )
    )
    if sub:
        db.delete(sub)
        db.flush()
    return sub is not None


def subscription_count(db: Session, profile_id: int) -> int:
    return len(
        list(
            db.scalars(select(PushSubscription.id).where(PushSubscription.profile_id == profile_id))
        )
    )


def main(argv: list[str] | None = None) -> int:
    from .config import Paths, data_dir_from_env, ensure_config

    ap = argparse.ArgumentParser(description="Web Push key setup")
    ap.add_argument("--generate-keys", action="store_true")
    ap.add_argument(
        "--force", action="store_true", help="replace existing keys (re-subscribe phones)"
    )
    args = ap.parse_args(argv)
    if not args.generate_keys:
        ap.print_help()
        return 1
    paths = Paths(data_dir_from_env())
    ensure_config(paths)
    if write_keys_to_config(paths.config, force=args.force):
        print(f"VAPID keys written to {paths.config}. Restart the app to use them.")
    else:
        print(f"Keys already exist in {paths.config}; use --force to replace them.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
