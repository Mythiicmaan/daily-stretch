"""Streak: a day counts when A1-A3 are all done that day, in one go or spread out."""

from __future__ import annotations

from datetime import date, timedelta

from stretch.streaks import compute_streak, get_streak

from .helpers import finish_a, finish_section, on_day

D = date(2026, 11, 18)


def days(*offsets):
    return [D + timedelta(days=o) for o in offsets]


def test_empty_history():
    s = compute_streak([], D)
    assert (s.current, s.best, s.today_counts) == (0, 0, False)


def test_streak_includes_today_when_done():
    s = compute_streak(days(-2, -1, 0), D)
    assert (s.current, s.best, s.today_counts) == (3, 3, True)


def test_streak_alive_until_today_is_over():
    # Today isn't finished yet, but yesterday was: the streak is still 2, not 0.
    s = compute_streak(days(-2, -1), D)
    assert (s.current, s.today_counts) == (2, False)


def test_missed_day_breaks_current_but_keeps_best():
    s = compute_streak(days(-10, -9, -8, -7, -3, -2), D)
    assert s.current == 0  # yesterday (-1) missed
    assert s.best == 4


def test_spread_across_the_day_counts(db, clock, content):
    on_day(clock, 0, hour=9)
    finish_section(db, clock, content, "A1")
    on_day(clock, 0, hour=13)
    finish_section(db, clock, content, "A2")
    assert get_streak(db, content, clock.today()).today_counts is False
    on_day(clock, 0, hour=16)
    finish_section(db, clock, content, "A3")
    s = get_streak(db, content, clock.today())
    assert s.today_counts and s.current == 1


def test_partial_day_does_not_count(db, clock, content):
    on_day(clock, -1)
    finish_section(db, clock, content, "A1")
    finish_section(db, clock, content, "A2")
    finish_section(db, clock, content, "B")  # B and C don't stand in for A3
    on_day(clock, 1)
    assert get_streak(db, content, clock.today()).current == 0


def test_sections_must_be_completed_on_the_same_day(db, clock, content):
    on_day(clock, -1, hour=22)
    finish_section(db, clock, content, "A1")
    finish_section(db, clock, content, "A2")
    on_day(clock, 1, hour=8)  # next day
    finish_section(db, clock, content, "A3")
    assert get_streak(db, content, clock.today()).today_counts is False


def test_unfinished_section_does_not_count(db, clock, content):
    from stretch import progress
    from stretch.progression import current_levels

    finish_section(db, clock, content, "A1")
    finish_section(db, clock, content, "A2")
    log = progress.start_or_resume(db, clock, content, "A3", current_levels(db, content))
    progress.mark_and_advance(log, clock, "done")  # only one step of A3
    assert get_streak(db, content, clock.today()).today_counts is False


def test_multi_day_streak_from_database(db, clock, content):
    for offset in (-4, -3, -2, -1):
        on_day(clock, offset if offset == -4 else 1)
        finish_a(db, clock, content)
    on_day(clock, 1)  # today, nothing done yet
    s = get_streak(db, content, clock.today())
    assert (s.current, s.best) == (4, 4)
