"""Month view: full (all of A), partial (some sections), strength days marked."""

from __future__ import annotations

from datetime import date

from stretch.prefs import load_prefs
from stretch.streaks import month_grid

from .helpers import finish_a, finish_section, on_day


def cell(grid, d):
    return next(c for week in grid for c in week if c.day == d)


def test_month_statuses(db, clock, content):
    on_day(clock, -2)  # Mon 16 Nov
    finish_a(db, clock, content)
    finish_section(db, clock, content, "C")
    on_day(clock, 1)  # Tue 17 Nov
    finish_section(db, clock, content, "B")
    on_day(clock, 1)  # Wed 18 Nov = today, nothing yet
    grid = month_grid(db, content, load_prefs(db, content), 2026, 11, clock.today())
    mon, tue, wed, thu = (date(2026, 11, d) for d in (16, 17, 18, 19))
    assert cell(grid, mon).status == "full"
    assert cell(grid, mon).strength_day and cell(grid, mon).strength_done
    assert cell(grid, tue).status == "partial"
    assert not cell(grid, tue).strength_day
    assert cell(grid, wed).status == "none" and cell(grid, wed).is_today
    assert cell(grid, thu).status == "future"


def test_grid_starts_monday_and_covers_month(db, clock, content):
    grid = month_grid(db, content, load_prefs(db, content), 2026, 11, clock.today())
    assert all(len(w) == 7 for w in grid)
    assert grid[0][0].day.weekday() == 0
    in_month = [c.day.day for w in grid for c in w if c.in_month]
    assert in_month == list(range(1, 31))


def test_desk_snack_alone_is_not_partial(db, clock, content):
    finish_section(db, clock, content, "D")
    grid = month_grid(db, content, load_prefs(db, content), 2026, 11, clock.today())
    assert cell(grid, clock.today()).status == "none"
