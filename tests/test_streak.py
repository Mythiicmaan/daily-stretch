"""Streak: a day counts when A1-A3 are all done that day, in one go or spread out.

One missed day per Monday-to-Sunday week is a rest day that keeps the streak alive."""

from __future__ import annotations

from datetime import date, timedelta

from stretch import progress
from stretch.streaks import compute_streak, everyone_done, get_streak

from .helpers import finish_a, finish_section, on_day, start

D = date(2026, 11, 18)  # a Wednesday; this week is Mon 16 to Sun 22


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


def test_missed_day_beyond_the_rest_day_breaks_current_but_keeps_best():
    # Sun 8 to Wed 11 done (4), Thu 12 rest, Fri 13 missed: broken.
    # Sat 14 and Sun 15 done, Mon 16 rest, Tue 17 (yesterday) missed: broken.
    s = compute_streak(days(-10, -9, -8, -7, -4, -3), D)
    assert s.current == 0
    assert s.best == 4
    assert s.rest_days == {D + timedelta(days=-6), D + timedelta(days=-2)}


def test_one_missed_day_a_week_is_a_rest_day():
    # Mon 9 to Tue 17 with Fri 13 missed: the streak carries on through it.
    s = compute_streak(days(-9, -8, -7, -6, -4, -3, -2, -1), D)
    assert s.current == 8  # the rest day keeps the streak but doesn't add to it
    assert s.rest_days == {D + timedelta(days=-5)}
    assert s.rest_left  # last week's rest day doesn't use up this week's


def test_second_missed_day_in_a_week_ends_the_streak():
    # Mon 9 to Wed 11 done, Thu 12 rest, Fri 13 done, Sat 14 missed: broken.
    s = compute_streak(days(-9, -8, -7, -5, -3, -2, -1), D)
    assert s.best == 4
    assert s.current == 3  # Sun 15 to Tue 17
    assert s.rest_days == {D + timedelta(days=-6)}


def test_rest_days_reset_each_monday():
    # Sun 15 (last week) and Mon 16 (this week) both missed: one rest day in each week.
    s = compute_streak(days(-9, -8, -7, -6, -5, -4, -1), D)
    assert s.current == 7
    assert s.rest_days == {D + timedelta(days=-3), D + timedelta(days=-2)}
    assert not s.rest_left  # this week's was Monday


def test_yesterday_as_rest_day_keeps_the_streak_alive_today():
    s = compute_streak(days(-3, -2), D)  # Sun 15, Mon 16, then Tue 17 missed
    assert (s.current, s.today_counts) == (2, False)
    s = compute_streak(days(-3, -2, 0), D)
    assert (s.current, s.today_counts) == (3, True)


def test_today_is_never_a_rest_day():
    s = compute_streak(days(-2, -1), D)
    assert D not in s.rest_days and s.rest_left


def test_no_rest_days_without_a_streak_to_keep():
    # Mon 9 done, Tue 10 rest, Wed 11 missed: broken. Nothing after that is a rest day,
    # including Mon 16, the first missed day of a new week.
    s = compute_streak(days(-9), D)
    assert s.rest_days == {D + timedelta(days=-8)}
    assert (s.current, s.best) == (0, 1)
    assert compute_streak([], D).rest_days == set()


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


def test_rest_day_from_the_database(db, clock, content, alex):
    on_day(clock, -3)
    finish_a(db, clock, content, alex)
    on_day(clock, 2)  # skip a day
    finish_a(db, clock, content, alex)
    on_day(clock, 1)
    s = get_streak(db, content, alex, clock.today())
    assert s.current == 2
    assert s.rest_days == {clock.today() - timedelta(days=2)}
