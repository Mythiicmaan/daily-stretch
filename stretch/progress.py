"""Section sessions: start, resume, step through, swap, and finish.

Every action is saved immediately, so leaving the player midway (closing the app, a phone
call) loses nothing: opening the section again later the same day resumes at the same step.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from .clock import Clock
from .content import Content, Section
from .models import SessionLog
from .plan import Step, build_steps, estimate_minutes, expand_item

SINGLE_PREFIX = "single:"


@dataclass
class SectionStatus:
    section_id: str
    state: str  # done | in_progress | not_started
    done_steps: int = 0
    total_steps: int = 0
    log_id: int | None = None

    @property
    def fraction(self) -> float:
        return self.done_steps / self.total_steps if self.total_steps else 0.0


def section_for(content: Content, section_id: str) -> Section:
    """Routine sections, plus a one-exercise pseudo-section for 'do just this one'."""
    if section_id.startswith(SINGLE_PREFIX):
        from .content import Item

        ex_id = section_id[len(SINGLE_PREFIX) :]
        if ex_id not in content.exercises:
            raise KeyError(section_id)
        ex = content.exercises[ex_id]
        return Section(
            id=section_id,
            group="single",
            name=ex.name,
            blurb="",
            schedule="anytime",
            counts_for_streak=False,
            items=(Item(exercise=ex_id),),
        )
    return content.sections[section_id]


def logs_for_day(
    db: Session, profile_id: int, day: date, section_id: str | None = None
) -> list[SessionLog]:
    q = select(SessionLog).where(SessionLog.profile_id == profile_id, SessionLog.day == day)
    if section_id:
        q = q.where(SessionLog.section_id == section_id)
    return list(db.scalars(q.order_by(SessionLog.id)))


def open_log(db: Session, profile_id: int, day: date, section_id: str) -> SessionLog | None:
    """The latest unfinished run of a section today, if any."""
    for log in reversed(logs_for_day(db, profile_id, day, section_id)):
        if log.completed_at is None:
            return log
    return None


def start_or_resume(
    db: Session,
    clock: Clock,
    content: Content,
    profile_id: int,
    section_id: str,
    levels: dict[str, str],
    *,
    again: bool = False,
) -> SessionLog:
    """Resume today's unfinished run, or start a new one.

    The steps are snapshotted at the start, so a change of level later in the day doesn't
    reshuffle a half-done section. ``again`` starts a fresh run even if one is open.
    """
    day = clock.today()
    if not again:
        existing = open_log(db, profile_id, day, section_id)
        if existing is not None:
            return existing
    section = section_for(content, section_id)
    steps = build_steps(content, section, levels)
    now = clock.utcnow()
    log = SessionLog(
        profile_id=profile_id,
        day=day,
        section_id=section_id,
        started_at=now,
        updated_at=now,
        position=0,
    )
    log.steps = [s.to_dict() for s in steps]
    log.states = [None] * len(steps)
    db.add(log)
    db.flush()
    return log


def current_step(log: SessionLog) -> Step | None:
    steps = log.steps
    if 0 <= log.position < len(steps):
        return Step.from_dict(steps[log.position])
    return None


def _finish_if_past_end(log: SessionLog, clock: Clock) -> None:
    if log.position >= len(log.steps) and log.completed_at is None:
        log.completed_at = clock.utcnow()


def mark_and_advance(log: SessionLog, clock: Clock, state: str) -> None:
    """Mark the current step 'done' or 'skipped' and move on; finishing the last step
    completes the section."""
    if log.completed_at is not None:
        return
    states = log.states
    if 0 <= log.position < len(states):
        states[log.position] = state
        log.states = states
    log.position = min(log.position + 1, len(log.steps))
    log.updated_at = clock.utcnow()
    _finish_if_past_end(log, clock)


def go_back(log: SessionLog, clock: Clock) -> None:
    if log.completed_at is None and log.position > 0:
        log.position -= 1
        log.updated_at = clock.utcnow()


def swap_current(log: SessionLog, clock: Clock, content: Content, direction: str) -> str | None:
    """Swap the current exercise for its easier/harder neighbor for the rest of this run.

    Replaces the current group (this exercise, all its sides/sets) and the same item in later
    rounds; earlier steps keep their state. Returns the new exercise id, or None.
    """
    step = current_step(log)
    if step is None or log.completed_at is not None:
        return None
    ex = content.exercises[step.exercise_id]
    target = ex.easier if direction == "easier" else ex.harder
    if not target or target not in content.exercises:
        return None
    section = section_for(content, log.section_id)
    steps = [Step.from_dict(s) for s in log.steps]
    states = log.states
    new_steps: list[Step] = []
    new_states: list[str | None] = []
    new_position = log.position
    i = 0
    while i < len(steps):
        s = steps[i]
        j = i
        while j < len(steps) and (steps[j].round_no, steps[j].item) == (s.round_no, s.item):
            j += 1
        replace = s.item == step.item and s.round_no >= step.round_no
        if replace:
            group = expand_item(content, section, s.item, target, s.round_no)
            if s.round_no == step.round_no:
                new_position = len(new_steps)
            new_steps.extend(group)
            new_states.extend([None] * len(group))
        else:
            new_steps.extend(steps[i:j])
            new_states.extend(states[i:j])
        i = j
    log.steps = [s.to_dict() for s in new_steps]
    log.states = new_states
    log.position = new_position
    log.updated_at = clock.utcnow()
    return target


def status_for_day(
    db: Session, content: Content, profile_id: int, day: date
) -> dict[str, SectionStatus]:
    out: dict[str, SectionStatus] = {}
    logs = logs_for_day(db, profile_id, day)
    for sid in content.sections:
        mine = [lg for lg in logs if lg.section_id == sid]
        done = next((lg for lg in mine if lg.completed_at is not None), None)
        if done:
            n = len(done.steps)
            out[sid] = SectionStatus(sid, "done", n, n, done.id)
            continue
        open_ = next((lg for lg in reversed(mine) if lg.completed_at is None), None)
        if open_ and (open_.position > 0 or any(open_.states)):
            n_done = sum(1 for st in open_.states if st)
            out[sid] = SectionStatus(sid, "in_progress", n_done, len(open_.steps), open_.id)
        else:
            out[sid] = SectionStatus(sid, "not_started")
    return out


def sections_for_day(content: Content, prefs, day: date) -> list[Section]:
    """The sections shown on Today: daily ones, plus strength on strength days."""
    out = []
    for sec in content.sections.values():
        if sec.schedule == "daily" or (
            sec.schedule == "strength_days" and prefs.is_strength_day(day)
        ):
            out.append(sec)
    return out


def section_minutes(content: Content, section: Section, levels: dict[str, str]) -> int:
    return estimate_minutes(content, build_steps(content, section, levels))
