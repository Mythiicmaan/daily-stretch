"""Leaving a section midway saves progress; reopening it later the same day resumes it."""

from __future__ import annotations

from stretch import progress
from stretch.progression import set_level

from .helpers import finish_section, on_day, start


def test_resume_returns_same_run_and_position(db, clock, content, alex):
    log = start(db, clock, content, alex, "A2")
    for _ in range(3):
        progress.mark_and_advance(log, clock, "done")
    db.commit()
    clock.advance(hours=3)  # later the same day
    again = start(db, clock, content, alex, "A2")
    assert again.id == log.id
    assert again.position == 3
    assert progress.status_for_day(db, content, alex, clock.today())["A2"].state == "in_progress"


def test_runs_are_per_profile(db, clock, content, alex, sam):
    mine = start(db, clock, content, alex, "A2")
    progress.mark_and_advance(mine, clock, "done")
    theirs = start(db, clock, content, sam, "A2")
    assert theirs.id != mine.id and theirs.position == 0
    assert progress.status_for_day(db, content, sam, clock.today())["A2"].state == "not_started"


def test_new_day_starts_fresh(db, clock, content, alex):
    log = start(db, clock, content, alex, "A2")
    progress.mark_and_advance(log, clock, "done")
    on_day(clock, 1)
    fresh = start(db, clock, content, alex, "A2")
    assert fresh.id != log.id and fresh.position == 0


def test_steps_are_snapshotted(db, clock, content, alex):
    log = start(db, clock, content, alex, "C")
    before = [s["exercise_id"] for s in log.steps]
    set_level(db, clock, content, alex, "squat", "split-squat")
    resumed = start(db, clock, content, alex, "C")
    assert [s["exercise_id"] for s in resumed.steps] == before


def test_finishing_marks_done_and_records_skips(db, clock, content, alex):
    log = start(db, clock, content, alex, "B")
    progress.mark_and_advance(log, clock, "skipped")
    while log.completed_at is None:
        progress.mark_and_advance(log, clock, "done")
    assert log.states[0] == "skipped"
    assert log.exercises_done == len(log.steps) - 1
    status = progress.status_for_day(db, content, alex, clock.today())["B"]
    assert status.state == "done" and status.fraction == 1.0


def test_back_and_completed_runs_are_frozen(db, clock, content, alex):
    log = start(db, clock, content, alex, "D")
    progress.go_back(log, clock)
    assert log.position == 0
    progress.mark_and_advance(log, clock, "done")
    progress.go_back(log, clock)
    assert log.position == 0
    log = finish_section(db, clock, content, alex, "D")
    pos = log.position
    progress.mark_and_advance(log, clock, "done")
    progress.go_back(log, clock)
    assert log.position == pos, "a finished run doesn't move"


def test_again_starts_a_second_run(db, clock, content, alex):
    first = finish_section(db, clock, content, alex, "A1")
    second = start(db, clock, content, alex, "A1", again=True)
    assert second.id != first.id
    assert progress.status_for_day(db, content, alex, clock.today())["A1"].state == "done"


def test_not_started_status(db, clock, content, alex):
    start(db, clock, content, alex, "A3")  # opened but nothing done yet
    assert progress.status_for_day(db, content, alex, clock.today())["A3"].state == "not_started"


def _advance_to(log, clock, pred):
    while not pred(progress.current_step(log)):
        progress.mark_and_advance(log, clock, "done")


def test_swap_harder_rebuilds_rest_of_run(db, clock, content, alex):
    log = start(db, clock, content, alex, "C")
    _advance_to(log, clock, lambda s: s.slot_id == "squat")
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


def test_swap_mid_run_keeps_earlier_round(db, clock, content, alex):
    log = start(db, clock, content, alex, "C")
    _advance_to(log, clock, lambda s: s.slot_id == "squat" and s.round_no == 2)
    progress.swap_current(log, clock, content, "easier")
    squat = [(s["round_no"], s["exercise_id"]) for s in log.steps if s["slot_id"] == "squat"]
    assert squat == [(1, "bodyweight-squat"), (2, "sit-to-stand")]


def test_swap_without_neighbor_is_noop(db, clock, content, alex):
    log = start(db, clock, content, alex, "A1")  # starts with the optional warm-up
    assert progress.swap_current(log, clock, content, "harder") is None


def test_single_exercise_session(db, clock, content, alex):
    log = start(db, clock, content, alex, "single:split-squat")
    assert [s["side"] for s in log.steps] == [1, 2]
    statuses = progress.status_for_day(db, content, alex, clock.today())
    assert "single:split-squat" not in statuses
