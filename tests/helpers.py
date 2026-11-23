"""Test helpers: complete sections quickly for a fake user."""

from __future__ import annotations

from datetime import timedelta

from stretch import progress
from stretch.progression import current_levels


def start(db, clock, content, pid, section_id, **kw):
    levels = current_levels(db, content, pid)
    return progress.start_or_resume(db, clock, content, pid, section_id, levels, **kw)


def finish_section(db, clock, content, pid, section_id, *, skip=False):
    log = start(db, clock, content, pid, section_id)
    while log.completed_at is None:
        progress.mark_and_advance(log, clock, "skipped" if skip else "done")
    db.flush()
    return log


def finish_a(db, clock, content, pid):
    for sid in ("A1", "A2", "A3"):
        finish_section(db, clock, content, pid, sid)
        clock.advance(minutes=30)


def on_day(clock, days_from_base, hour=10):
    """Move the fixed clock to a given day offset (relative to its current date) at an hour."""
    base = clock.when.replace(hour=hour, minute=0, second=0, microsecond=0)
    clock.when = base + timedelta(days=days_from_base)
