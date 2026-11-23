"""Per-profile preferences stored in the ``setting`` table, with defaults from routines.yaml."""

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
    email: str = ""

    def is_strength_day(self, day: date) -> bool:
        return WEEKDAYS[day.weekday()] in self.strength_days


def _get(db: Session, profile_id: int, key: str, default):
    row = db.get(Setting, (profile_id, key))
    return json.loads(row.value_json) if row else default


def set_pref(db: Session, profile_id: int, key: str, value) -> None:
    row = db.get(Setting, (profile_id, key))
    text = json.dumps(value)
    if row:
        row.value_json = text
    else:
        db.add(Setting(profile_id=profile_id, key=key, value_json=text))
    db.flush()


def load_prefs(db: Session, content: Content, profile_id: int) -> Prefs:
    d = content.defaults
    return Prefs(
        strength_days=_get(
            db, profile_id, "strength_days", list(d.get("strength_days", ["mon", "wed", "fri"]))
        ),
        units=_get(db, profile_id, "units", d.get("units", "metric")),
        notify_method=_get(db, profile_id, "notify_method", "push"),
        reminders=_get(db, profile_id, "reminders", list(d.get("reminders", []))),
        email=_get(db, profile_id, "email", ""),
    )


def validate_strength_days(days: list[str]) -> list[str]:
    return [d for d in WEEKDAYS if d in set(days)]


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
