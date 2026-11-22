"""User preferences stored in the ``setting`` table, with defaults from routines.yaml."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy.orm import Session

from .content import WEEKDAYS, Content
from .models import Setting

NOTIFY_METHODS = ("push", "email", "both", "off")
UNITS = ("metric", "imperial")


@dataclass
class Prefs:
    strength_days: list[str] = field(default_factory=lambda: ["mon", "wed", "fri"])
    units: str = "metric"
    notify_method: str = "push"
    reminders: list[dict] = field(default_factory=list)
    pin_hash: str | None = None

    def is_strength_day(self, day: date) -> bool:
        return WEEKDAYS[day.weekday()] in self.strength_days


def _get(db: Session, key: str, default):
    row = db.get(Setting, key)
    return json.loads(row.value_json) if row else default


def set_pref(db: Session, key: str, value) -> None:
    row = db.get(Setting, key)
    text = json.dumps(value)
    if row:
        row.value_json = text
    else:
        db.add(Setting(key=key, value_json=text))
    db.flush()


def load_prefs(db: Session, content: Content) -> Prefs:
    d = content.defaults
    return Prefs(
        strength_days=_get(
            db, "strength_days", list(d.get("strength_days", ["mon", "wed", "fri"]))
        ),
        units=_get(db, "units", d.get("units", "metric")),
        notify_method=_get(db, "notify_method", "push"),
        reminders=_get(db, "reminders", list(d.get("reminders", []))),
        pin_hash=_get(db, "pin_hash", None),
    )


def validate_strength_days(days: list[str]) -> list[str]:
    clean = [d for d in WEEKDAYS if d in set(days)]
    return clean


def validate_reminders(items: list[dict]) -> list[dict]:
    """Keep well-formed HH:MM reminders, sorted by time."""
    out = []
    for it in items:
        t = str(it.get("time", "")).strip()
        try:
            hh, mm = t.split(":")
            h, m = int(hh), int(mm)
        except ValueError:
            continue
        if not (0 <= h < 24 and 0 <= m < 60):
            continue
        out.append(
            {
                "time": f"{h:02d}:{m:02d}",
                "sections": list(it.get("sections", [])),
                "message": str(it.get("message", "")).strip()[:120],
            }
        )
    return sorted(out, key=lambda r: r["time"])
