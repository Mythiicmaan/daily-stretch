"""Two 'Too easy' ratings in a row suggest the next rung; one 'Too hard' suggests stepping down."""

from __future__ import annotations

import pytest

from stretch import progression as pg


def rate(db, clock, ex, rating, slot="squat"):
    clock.advance(minutes=1)
    pg.record_feedback(db, clock, clock.today(), ex, slot, rating)


def test_default_levels(db, content):
    levels = pg.current_levels(db, content)
    assert levels["squat"] == "bodyweight-squat"
    assert levels["deep-squat"] == "squat-hold-supported"


def test_two_too_easy_in_a_row_suggests_step_up(db, clock, content):
    rate(db, clock, "bodyweight-squat", "too_easy")
    assert pg.suggestion_for(db, content, "squat") is None
    rate(db, clock, "bodyweight-squat", "too_easy")
    sug = pg.suggestion_for(db, content, "squat")
    assert sug == pg.Suggestion("squat", "up", "bodyweight-squat", "split-squat")


def test_not_in_a_row_no_suggestion(db, clock, content):
    rate(db, clock, "bodyweight-squat", "too_easy")
    rate(db, clock, "bodyweight-squat", "good")
    rate(db, clock, "bodyweight-squat", "too_easy")
    assert pg.suggestion_for(db, content, "squat") is None


def test_one_too_hard_suggests_step_down(db, clock, content):
    rate(db, clock, "bodyweight-squat", "too_hard")
    sug = pg.suggestion_for(db, content, "squat")
    assert sug.direction == "down" and sug.to_exercise == "sit-to-stand"


def test_accept_moves_up_and_resets(db, clock, content):
    rate(db, clock, "bodyweight-squat", "too_easy")
    rate(db, clock, "bodyweight-squat", "too_easy")
    clock.advance(minutes=1)
    pg.accept(db, clock, content, pg.suggestion_for(db, content, "squat"))
    assert pg.current_levels(db, content)["squat"] == "split-squat"
    assert pg.suggestion_for(db, content, "squat") is None
    rate(db, clock, "split-squat", "too_easy")
    assert pg.suggestion_for(db, content, "squat") is None  # needs two on the new rung
    rate(db, clock, "split-squat", "too_easy")
    assert pg.suggestion_for(db, content, "squat").to_exercise == "rfe-split-squat"


def test_dismiss_hides_until_two_new_ratings(db, clock, content):
    rate(db, clock, "bodyweight-squat", "too_easy")
    rate(db, clock, "bodyweight-squat", "too_easy")
    clock.advance(minutes=1)
    pg.dismiss(db, clock, content, "squat")
    assert pg.suggestion_for(db, content, "squat") is None
    rate(db, clock, "bodyweight-squat", "too_easy")
    assert pg.suggestion_for(db, content, "squat") is None
    rate(db, clock, "bodyweight-squat", "too_easy")
    assert pg.suggestion_for(db, content, "squat") is not None
    assert pg.current_levels(db, content)["squat"] == "bodyweight-squat"


def test_top_and_bottom_of_ladder(db, clock, content):
    pg.set_level(db, clock, content, "squat", "rfe-split-squat")
    rate(db, clock, "rfe-split-squat", "too_easy")
    rate(db, clock, "rfe-split-squat", "too_easy")
    assert pg.suggestion_for(db, content, "squat") is None
    pg.set_level(db, clock, content, "squat", "sit-to-stand")
    rate(db, clock, "sit-to-stand", "too_hard")
    assert pg.suggestion_for(db, content, "squat") is None


def test_ratings_for_other_exercises_dont_count(db, clock, content):
    # e.g. the user swapped to a harder move for one session and rated that
    rate(db, clock, "split-squat", "too_easy")
    rate(db, clock, "split-squat", "too_easy")
    assert pg.suggestion_for(db, content, "squat") is None


def test_squat_practice_ladder(db, clock, content):
    rate(db, clock, "squat-hold-supported", "too_easy", slot="deep-squat")
    rate(db, clock, "squat-hold-supported", "too_easy", slot="deep-squat")
    assert pg.suggestion_for(db, content, "deep-squat").to_exercise == "squat-hold-heels-raised"


def test_bad_inputs(db, clock, content):
    with pytest.raises(ValueError):
        pg.record_feedback(db, clock, clock.today(), "push-up", "push", "meh")
    with pytest.raises(ValueError):
        pg.set_level(db, clock, content, "squat", "push-up")
