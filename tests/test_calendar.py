"""Month view: full (all of A), rest, partial (some sections), strength days marked."""

from __future__ import annotations

from datetime import date, timedelta

from stretch.prefs import load_prefs
from stretch.streaks import month_grid

from .helpers import finish_a, finish_section, on_day


def grid_for(db, content, pid, clock):
    return month_grid(db, content, load_prefs(db, content, pid), pid, 2026, 11, clock.today())


def cell(grid, d):
    return next(c for week in grid for c in week if c.day == d)


def test_month_statuses(db, clock, content, alex):
    on_day(clock, -2)  # Mon 16 Nov
    finish_a(db, clock, content, alex)
    finish_section(db, clock, content, alex, "C")
    on_day(clock, 1)  # Tue 17 Nov
    finish_section(db, clock, content, alex, "B")
    on_day(clock, 1)  # Wed 18 Nov = today, nothing yet
    grid = grid_for(db, content, alex, clock)
    mon, tue, wed, thu = (date(2026, 11, d) for d in (16, 17, 18, 19))
    assert cell(grid, mon).status == "full"
    assert cell(grid, mon).strength_day and cell(grid, mon).strength_done
    assert cell(grid, tue).status == "rest"  # A missed, but it's this week's rest day
    assert not cell(grid, tue).strength_day
    assert cell(grid, wed).status == "none" and cell(grid, wed).is_today
    assert cell(grid, thu).status == "future"


def test_grid_starts_monday_and_covers_month(db, clock, content, alex):
    grid = grid_for(db, content, alex, clock)
    assert all(len(w) == 7 for w in grid)
    assert grid[0][0].day.weekday() == 0
    in_month = [c.day.day for w in grid for c in w if c.in_month]
    assert in_month == list(range(1, 31))


def test_desk_snack_alone_is_not_partial(db, clock, content, alex):
    finish_section(db, clock, content, alex, "D")
    assert cell(grid_for(db, content, alex, clock), clock.today()).status == "none"


def test_calendar_is_per_profile(db, clock, content, alex, sam):
    finish_a(db, clock, content, alex)
    assert cell(grid_for(db, content, alex, clock), clock.today()).status == "full"
    assert cell(grid_for(db, content, sam, clock), clock.today()).status == "none"


def test_partial_day_without_a_streak_is_partial(db, clock, content, alex):
    on_day(clock, -1)
    finish_section(db, clock, content, alex, "B")
    on_day(clock, 1)
    yesterday = clock.today() - timedelta(days=1)
    assert cell(grid_for(db, content, alex, clock), yesterday).status == "partial"


def test_second_missed_day_is_not_rest(db, clock, content, alex):
    on_day(clock, -2)  # Mon 16
    finish_a(db, clock, content, alex)
    on_day(clock, 3)  # Thu 19: Tue and Wed missed
    grid = grid_for(db, content, alex, clock)
    assert cell(grid, date(2026, 11, 17)).status == "rest"
    assert cell(grid, date(2026, 11, 18)).status == "none"
