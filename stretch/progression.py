"""Progression ladders driven by the optional Too easy / Good / Too hard tap.

Two "Too easy" ratings in a row on your current rung suggest the next rung up; one "Too
hard" suggests stepping down (both counts come from routines.yaml). A suggestion is only a
suggestion: nothing changes until you accept it, and "Not yet" hides it until you rate the
exercise again enough times. Levels and ratings belong to one profile.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .clock import Clock
from .content import Content
from .models import ExerciseFeedback, Progression

RATINGS = ("too_easy", "good", "too_hard")


@dataclass(frozen=True)
class Suggestion:
    slot_id: str
    direction: str  # up | down
    from_exercise: str
    to_exercise: str


def current_levels(db: Session, content: Content, profile_id: int) -> dict[str, str]:
    q = select(Progression).where(Progression.profile_id == profile_id)
    rows = {r.slot_id: r.current_exercise_id for r in db.scalars(q)}
    out = {}
    for slot in content.slots.values():
        ex = rows.get(slot.id)
        out[slot.id] = ex if ex in slot.ladder else slot.start
    return out


def set_level(
    db: Session, clock: Clock, content: Content, profile_id: int, slot_id: str, exercise_id: str
) -> None:
    slot = content.slots[slot_id]
    if exercise_id not in slot.ladder:
        raise ValueError(f"{exercise_id} is not on the {slot_id} ladder")
    row = db.get(Progression, (profile_id, slot_id))
    now = clock.utcnow()
    if row:
        row.current_exercise_id = exercise_id
        row.updated_at = now
        row.dismissed_at = None
    else:
        db.add(
            Progression(
                profile_id=profile_id,
                slot_id=slot_id,
                current_exercise_id=exercise_id,
                updated_at=now,
            )
        )
    db.flush()


def record_feedback(
    db: Session,
    clock: Clock,
    profile_id: int,
    day: date,
    exercise_id: str,
    slot_id: str | None,
    rating: str,
) -> None:
    if rating not in RATINGS:
        raise ValueError(f"unknown rating {rating!r}")
    db.add(
        ExerciseFeedback(
            profile_id=profile_id,
            day=day,
            exercise_id=exercise_id,
            slot_id=slot_id,
            rating=rating,
            created_at=clock.utcnow(),
        )
    )
    db.flush()


def _since(row: Progression | None) -> datetime | None:
    if row is None:
        return None
    stamps = [t for t in (row.updated_at, row.dismissed_at) if t is not None]
    return max(stamps) if stamps else None


def suggestion_for(
    db: Session, content: Content, profile_id: int, slot_id: str
) -> Suggestion | None:
    slot = content.slots[slot_id]
    current = current_levels(db, content, profile_id)[slot_id]
    ex = content.exercises[current]
    since = _since(db.get(Progression, (profile_id, slot_id)))
    need_up = int(content.progression.get("too_easy_to_step_up", 2))
    need_down = int(content.progression.get("too_hard_to_step_down", 1))
    q = select(ExerciseFeedback).where(
        ExerciseFeedback.profile_id == profile_id, ExerciseFeedback.exercise_id == current
    )
    if since is not None:
        q = q.where(ExerciseFeedback.created_at > since)
    recent = list(
        db.scalars(q.order_by(ExerciseFeedback.created_at.desc(), ExerciseFeedback.id.desc()))
    )
    ratings = [r.rating for r in recent[: max(need_up, need_down)]]
    if (
        len(ratings) >= need_up
        and all(r == "too_easy" for r in ratings[:need_up])
        and ex.harder in slot.ladder
    ):
        return Suggestion(slot_id, "up", current, ex.harder)
    if (
        len(ratings) >= need_down
        and all(r == "too_hard" for r in ratings[:need_down])
        and ex.easier in slot.ladder
    ):
        return Suggestion(slot_id, "down", current, ex.easier)
    return None


def all_suggestions(db: Session, content: Content, profile_id: int) -> list[Suggestion]:
    return [s for sid in content.slots if (s := suggestion_for(db, content, profile_id, sid))]


def accept(db: Session, clock: Clock, content: Content, profile_id: int, sug: Suggestion) -> None:
    set_level(db, clock, content, profile_id, sug.slot_id, sug.to_exercise)


def dismiss(db: Session, clock: Clock, content: Content, profile_id: int, slot_id: str) -> None:
    row = db.get(Progression, (profile_id, slot_id))
    now = clock.utcnow()
    if row:
        row.dismissed_at = now
    else:
        db.add(
            Progression(
                profile_id=profile_id,
                slot_id=slot_id,
                current_exercise_id=content.slots[slot_id].start,
                updated_at=now,
                dismissed_at=now,
            )
        )
    db.flush()
