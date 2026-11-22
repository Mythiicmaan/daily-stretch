"""Leaving a section midway saves progress; reopening it later the same day resumes it."""

from __future__ import annotations

from stretch import progress
from stretch.progression import current_levels, set_level

from .helpers import finish_section, on_day


def start(db, clock, content, sid, **kw):
    return progress.start_or_resume(db, clock, content, sid, current_levels(db, content), **kw)


def test_resume_returns_same_run_and_position(db, clock, content):
    log = start(db, clock, content, "A2")
    for _ in range(3):
        progress.mark_and_advance(log, clock, "done")
    db.commit()
    clock.advance(hours=3)  # later the same day
    again = start(db, clock, content, "A2")
    assert again.id == log.id
    assert again.position == 3
    assert progress.status_for_day(db, content, clock.today())["A2"].state == "in_progress"


def test_new_day_starts_fresh(db, clock, content):
    log = start(db, clock, content, "A2")
    progress.mark_and_advance(log, clock, "done")
    on_day(clock, 1)
    fresh = start(db, clock, content, "A2")
    assert fresh.id != log.id and fresh.position == 0


def test_steps_are_snapshotted(db, clock, content):
    log = start(db, clock, content, "C")
    before = [s["exercise_id"] for s in log.steps]
    set_level(db, clock, content, "squat", "split-squat")
    resumed = start(db, clock, content, "C")
    assert [s["exercise_id"] for s in resumed.steps] == before


def test_finishing_marks_done_and_records_skips(db, clock, content):
    log = start(db, clock, content, "B")
    progress.mark_and_advance(log, clock, "skipped")
    while log.completed_at is None:
        progress.mark_and_advance(log, clock, "done")
    assert log.states[0] == "skipped"
    assert log.exercises_done == len(log.steps) - 1
    status = progress.status_for_day(db, content, clock.today())["B"]
    assert status.state == "done" and status.fraction == 1.0


def test_back_and_completed_runs_are_frozen(db, clock, content):
    log = start(db, clock, content, "D")
    progress.go_back(log, clock)
    assert log.position == 0
    progress.mark_and_advance(log, clock, "done")
    progress.go_back(log, clock)
    assert log.position == 0
    log = finish_section(db, clock, content, "D")
    pos = log.position
    progress.mark_and_advance(log, clock, "done")
    progress.go_back(log, clock)
    assert log.position == pos, "a finished run doesn't move"


def test_again_starts_a_second_run(db, clock, content):
    first = finish_section(db, clock, content, "A1")
    second = start(db, clock, content, "A1", again=True)
    assert second.id != first.id
    assert progress.status_for_day(db, content, clock.today())["A1"].state == "done"


def test_not_started_status(db, clock, content):
    start(db, clock, content, "A3")  # opened but nothing done yet
    assert progress.status_for_day(db, content, clock.today())["A3"].state == "not_started"


def test_swap_harder_rebuilds_rest_of_run(db, clock, content):
    log = start(db, clock, content, "C")
    # Advance to the first squat step (after the warm-up).
    while progress.current_step(log).slot_id != "squat":
        progress.mark_and_advance(log, clock, "done")
    done_before = log.position
    new = progress.swap_current(log, clock, content, "harder")
    assert new == "split-squat"
    assert log.position == done_before
    squat_steps = [s for s in log.steps if s["slot_id"] == "squat"]
    # split squat is one-sided: 2 sides x 2 rounds, rating on the very last one
    assert [s["exercise_id"] for s in squat_steps] == ["split-squat"] * 4
    assert [s["rate"] for s in squat_steps] == [False, False, False, True]
    assert log.states[:done_before] == ["done"] * done_before
    assert len(log.states) == len(log.steps)


def test_swap_mid_run_keeps_earlier_round(db, clock, content):
    log = start(db, clock, content, "C")
    # Finish round 1 entirely, then swap the squat in round 2.
    while not (
        progress.current_step(log).slot_id == "squat" and progress.current_step(log).round_no == 2
    ):
        progress.mark_and_advance(log, clock, "done")
    progress.swap_current(log, clock, content, "easier")
    squat = [(s["round_no"], s["exercise_id"]) for s in log.steps if s["slot_id"] == "squat"]
    assert squat == [(1, "bodyweight-squat"), (2, "sit-to-stand")]


def test_swap_without_neighbor_is_noop(db, clock, content):
    log = start(db, clock, content, "A1")  # starts with the optional warm-up (no neighbors)
    assert progress.swap_current(log, clock, content, "harder") is None


def test_single_exercise_session(db, clock, content):
    log = start(db, clock, content, "single:split-squat")
    assert [s["side"] for s in log.steps] == [1, 2]
    statuses = progress.status_for_day(db, content, clock.today())
    assert "single:split-squat" not in statuses
