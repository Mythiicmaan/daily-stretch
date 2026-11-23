"""Which sections show up on a given day, and how sections expand into steps."""

from __future__ import annotations

from datetime import date

from stretch.plan import build_steps
from stretch.prefs import Prefs, load_prefs, set_pref
from stretch.progress import sections_for_day

WED, THU = date(2026, 11, 18), date(2026, 11, 19)


def ids(sections):
    return [s.id for s in sections]


def test_default_strength_days(content, db, alex):
    prefs = load_prefs(db, content, alex)
    assert prefs.strength_days == ["mon", "wed", "fri"]
    assert ids(sections_for_day(content, prefs, WED)) == ["A1", "A2", "A3", "B", "C"]
    assert ids(sections_for_day(content, prefs, THU)) == ["A1", "A2", "A3", "B"]


def test_custom_strength_days_are_per_profile(content, db, alex, sam):
    set_pref(db, sam, "strength_days", ["tue", "thu", "sat"])
    sam_prefs, alex_prefs = load_prefs(db, content, sam), load_prefs(db, content, alex)
    assert "C" in ids(sections_for_day(content, sam_prefs, THU))
    assert "C" not in ids(sections_for_day(content, sam_prefs, WED))
    assert "C" in ids(sections_for_day(content, alex_prefs, WED))


def test_desk_snack_is_never_scheduled(content):
    prefs = Prefs()
    assert "D" not in ids(sections_for_day(content, prefs, WED))


def test_one_sided_moves_become_two_steps(content):
    steps = build_steps(content, content.sections["A1"], {})
    calf = [s for s in steps if s.exercise_id == "calf-wall-straight"]
    assert [s.side for s in calf] == [1, 2]
    butterfly = [s for s in steps if s.exercise_id == "butterfly"]
    assert [s.side for s in butterfly] == [0]


def test_strength_circuit_rounds_and_rating(content):
    steps = build_steps(content, content.sections["C"], {})
    warmups = [s for s in steps if s.exercise_id == "dynamic-warm-up"]
    assert len(warmups) == 1, "warm-up only in round 1"
    squat = [s for s in steps if s.slot_id == "squat"]
    assert [s.round_no for s in squat] == [1, 2]
    # Rating prompt only after the last round of each laddered move.
    assert [s.rate for s in squat] == [False, True]
    push = [s for s in steps if s.slot_id == "push"]
    assert all(s.optional for s in push)


def test_rating_on_last_side_only(content):
    steps = build_steps(content, content.sections["C"], {"squat": "split-squat"})
    split = [s for s in steps if s.slot_id == "squat"]
    assert [(s.round_no, s.side, s.rate) for s in split] == [
        (1, 1, False),
        (1, 2, False),
        (2, 1, False),
        (2, 2, True),
    ]


def test_squat_practice_uses_level_and_sets(content):
    steps = build_steps(content, content.sections["B"], {"deep-squat": "squat-hold-long"})
    holds = [s for s in steps if s.slot_id == "deep-squat"]
    assert all(s.exercise_id == "squat-hold-long" for s in holds)
    assert [s.set_no for s in holds] == [1, 2]
    assert [s.rate for s in holds] == [False, True]


def test_unknown_level_falls_back_to_start(content):
    steps = build_steps(content, content.sections["C"], {"squat": "not-a-real-move"})
    assert next(s for s in steps if s.slot_id == "squat").exercise_id == "bodyweight-squat"
