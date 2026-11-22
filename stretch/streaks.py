"""Streak and calendar.

A day counts toward the streak when every streak section (A1, A2, A3) was completed that
day, in one go or spread across the day. The current streak is still "alive" if today isn't
finished yet but yesterday was.
"""

from __future__ import annotations

import calendar as _cal
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .content import Content
from .models import SessionLog
from .prefs import Prefs


def completed_sections_by_day(
    db: Session, start: date | None = None, end: date | None = None
) -> dict[date, set[str]]:
    q = select(SessionLog.day, SessionLog.section_id).where(SessionLog.completed_at.is_not(None))
    if start:
        q = q.where(SessionLog.day >= start)
    if end:
        q = q.where(SessionLog.day <= end)
    out: dict[date, set[str]] = {}
    for day, sid in db.execute(q):
        out.setdefault(day, set()).add(sid)
    return out


def streak_days(db: Session, content: Content) -> list[date]:
    need = set(content.streak_sections)
    by_day = completed_sections_by_day(db)
    return sorted(d for d, secs in by_day.items() if need <= secs)


@dataclass
class Streak:
    current: int
    best: int
    today_counts: bool


def compute_streak(days: list[date], today: date) -> Streak:
    counted = set(days)
    today_counts = today in counted
    cursor = today if today_counts else today - timedelta(days=1)
    current = 0
    while cursor in counted:
        current += 1
        cursor -= timedelta(days=1)
    best = run = 0
    prev: date | None = None
    for d in sorted(counted):
        run = run + 1 if prev is not None and d - prev == timedelta(days=1) else 1
        best = max(best, run)
        prev = d
    return Streak(current=current, best=max(best, current), today_counts=today_counts)


def get_streak(db: Session, content: Content, today: date) -> Streak:
    return compute_streak(streak_days(db, content), today)


@dataclass
class CalendarDay:
    day: date
    in_month: bool
    status: str  # full | partial | none | future
    strength_day: bool
    strength_done: bool
    is_today: bool


def month_grid(
    db: Session, content: Content, prefs: Prefs, year: int, month: int, today: date
) -> list[list[CalendarDay]]:
    """Weeks (Monday first) covering the month, each day with its status."""
    cal = _cal.Calendar(firstweekday=0)
    weeks = cal.monthdatescalendar(year, month)
    by_day = completed_sections_by_day(db, weeks[0][0], weeks[-1][-1])
    need = set(content.streak_sections)
    routine = set(content.sections) - {s.id for s in content.sections.values() if s.group == "D"}
    strength_ids = {s.id for s in content.sections.values() if s.schedule == "strength_days"}
    out = []
    for week in weeks:
        row = []
        for d in week:
            secs = by_day.get(d, set())
            if d > today:
                status = "future"
            elif need <= secs:
                status = "full"
            elif secs & routine:
                status = "partial"
            else:
                status = "none"
            row.append(
                CalendarDay(
                    day=d,
                    in_month=d.month == month,
                    status=status,
                    strength_day=prefs.is_strength_day(d),
                    strength_done=bool(secs & strength_ids),
                    is_today=d == today,
                )
            )
        out.append(row)
    return out
