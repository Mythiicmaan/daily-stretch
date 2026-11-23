"""Streak: a day counts when A1-A3 are all done that day, in one go or spread out."""

from __future__ import annotations

from datetime import date, timedelta

from stretch import progress
from stretch.streaks import compute_streak, everyone_done, get_streak

from .helpers import finish_a, finish_section, on_day, start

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


def test_spread_across_the_day_counts(db, clock, content, alex):
    on_day(clock, 0, hour=9)
    finish_section(db, clock, content, alex, "A1")
    on_day(clock, 0, hour=13)
    finish_section(db, clock, content, alex, "A2")
    assert get_streak(db, content, alex, clock.today()).today_counts is False
    on_day(clock, 0, hour=16)
    finish_section(db, clock, content, alex, "A3")
    s = get_streak(db, content, alex, clock.today())
    assert s.today_counts and s.current == 1


def test_partial_day_does_not_count(db, clock, content, alex):
    on_day(clock, -1)
    finish_section(db, clock, content, alex, "A1")
    finish_section(db, clock, content, alex, "A2")
    finish_section(db, clock, content, alex, "B")  # B and C don't stand in for A3
    on_day(clock, 1)
    assert get_streak(db, content, alex, clock.today()).current == 0


def test_sections_must_be_completed_on_the_same_day(db, clock, content, alex):
    on_day(clock, -1, hour=22)
    finish_section(db, clock, content, alex, "A1")
    finish_section(db, clock, content, alex, "A2")
    on_day(clock, 1, hour=8)  # next day
    finish_section(db, clock, content, alex, "A3")
    assert get_streak(db, content, alex, clock.today()).today_counts is False


def test_unfinished_section_does_not_count(db, clock, content, alex):
    finish_section(db, clock, content, alex, "A1")
    finish_section(db, clock, content, alex, "A2")
    log = start(db, clock, content, alex, "A3")
    progress.mark_and_advance(log, clock, "done")  # only one step of A3
    assert get_streak(db, content, alex, clock.today()).today_counts is False


def test_multi_day_streak_from_database(db, clock, content, alex):
    on_day(clock, -4)
    for _ in range(4):
        finish_a(db, clock, content, alex)
        on_day(clock, 1)
    s = get_streak(db, content, alex, clock.today())  # today, nothing done yet
    assert (s.current, s.best) == (4, 4)


def test_streaks_are_per_profile(db, clock, content, alex, sam):
    finish_a(db, clock, content, alex)
    assert get_streak(db, content, alex, clock.today()).current == 1
    assert get_streak(db, content, sam, clock.today()).current == 0


def test_everyone_done(db, clock, content, alex, sam):
    assert everyone_done(db, content, clock.today()) == (2, False)
    finish_a(db, clock, content, alex)
    assert everyone_done(db, content, clock.today()) == (2, False)
    finish_a(db, clock, content, sam)
    assert everyone_done(db, content, clock.today()) == (2, True)
    on_day(clock, 1)
    assert everyone_done(db, content, clock.today()) == (2, False)


def test_everyone_done_with_no_profiles(db, content, clock):
    assert everyone_done(db, content, clock.today()) == (0, False)
