"""Streak and calendar.

A day counts toward someone's streak when every streak section (A1, A2, A3) was completed
that day, in one go or spread across the day. One missed day a week (Monday to Sunday) is a
rest day: the streak carries on through it without counting it. The current streak is still
"alive" while today isn't finished yet. Each profile's streak is private; the only shared
signal is whether *everyone* finished today.
"""

from __future__ import annotations

import calendar as _cal
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .content import Content
from .models import Profile, SessionLog
from .prefs import Prefs


def completed_sections_by_day(
    db: Session, profile_id: int, start: date | None = None, end: date | None = None
) -> dict[date, set[str]]:
    q = select(SessionLog.day, SessionLog.section_id).where(
        SessionLog.profile_id == profile_id, SessionLog.completed_at.is_not(None)
    )
    if start:
        q = q.where(SessionLog.day >= start)
    if end:
        q = q.where(SessionLog.day <= end)
    out: dict[date, set[str]] = {}
    for day, sid in db.execute(q):
        out.setdefault(day, set()).add(sid)
    return out


def streak_days(db: Session, content: Content, profile_id: int) -> list[date]:
    need = set(content.streak_sections)
    by_day = completed_sections_by_day(db, profile_id)
    return sorted(d for d, secs in by_day.items() if need <= secs)


@dataclass
class Streak:
    current: int
    best: int
    today_counts: bool
    rest_days: frozenset[date] = frozenset()
    rest_left: bool = True  # this week's rest day is still unused


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def compute_streak(days: list[date], today: date) -> Streak:
    """Walk forward through history, one day at a time.

    A full day adds one to the run. While a run is alive, the first day missed in each
    Monday-to-Sunday week is a rest day: it keeps the run going but doesn't add to it. Any
    other missed day ends the run. Today is never a missed day; it isn't over yet."""
    counted = set(days)
    today_counts = today in counted
    rest: set[date] = set()
    run = best = 0
    rest_week: date | None = None  # the week whose rest day is already used
    if counted:
        d = min(counted)
        while d < today:
            if d in counted:
                run += 1
            elif run and rest_week != week_start(d):
                rest.add(d)
                rest_week = week_start(d)
            else:
                run = 0
            best = max(best, run)
            d += timedelta(days=1)
    current = run + 1 if today_counts else run
    return Streak(
        current=current,
        best=max(best, current),
        today_counts=today_counts,
        rest_days=frozenset(rest),
        rest_left=rest_week != week_start(today),
    )


def get_streak(db: Session, content: Content, profile_id: int, today: date) -> Streak:
    return compute_streak(streak_days(db, content, profile_id), today)


def everyone_done(db: Session, content: Content, day: date) -> tuple[int, bool]:
    """(number of profiles, whether every one of them finished section A on ``day``).

    This is the only cross-profile signal the app shows: no names, no streaks."""
    ids = list(db.scalars(select(Profile.id)))
    need = set(content.streak_sections)
    if not ids:
        return 0, False
    done = all(need <= completed_sections_by_day(db, pid, day, day).get(day, set()) for pid in ids)
    return len(ids), done


@dataclass
class CalendarDay:
    day: date
    in_month: bool
    status: str  # full | rest | partial | none | future
    strength_day: bool
    strength_done: bool
    is_today: bool


def month_grid(
    db: Session,
    content: Content,
    prefs: Prefs,
    profile_id: int,
    year: int,
    month: int,
    today: date,
) -> list[list[CalendarDay]]:
    """Weeks (Monday first) covering the month, each day with its status."""
    cal = _cal.Calendar(firstweekday=0)
    weeks = cal.monthdatescalendar(year, month)
    by_day = completed_sections_by_day(db, profile_id, weeks[0][0], weeks[-1][-1])
    rest = get_streak(db, content, profile_id, today).rest_days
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
            elif d in rest:
                status = "rest"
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
