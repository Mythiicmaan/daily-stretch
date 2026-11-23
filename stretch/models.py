"""Database tables. Exercise and routine content is NOT stored here; it comes from YAML.

Everything a person does belongs to a profile, so two people can share one install and
each keep their own private progress.
"""

from __future__ import annotations

import json
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Profile(Base):
    """One person. The first profile is the owner (admin), who can add others."""

    __tablename__ = "profile"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(40))
    pin_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def _owner() -> Mapped[int]:
    return mapped_column(Integer, ForeignKey("profile.id", ondelete="CASCADE"), index=True)


class SessionLog(Base):
    """One run of one section on one day. Progress is saved after every step, so a
    half-done section can be resumed later the same day."""

    __tablename__ = "session_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = _owner()
    day: Mapped[date] = mapped_column(Date, index=True)
    section_id: Mapped[str] = mapped_column(String(64), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    steps_json: Mapped[str] = mapped_column(Text, default="[]")
    states_json: Mapped[str] = mapped_column(Text, default="[]")  # "done" | "skipped" | null
    position: Mapped[int] = mapped_column(Integer, default=0)

    @property
    def steps(self) -> list[dict]:
        return json.loads(self.steps_json or "[]")

    @steps.setter
    def steps(self, value: list[dict]) -> None:
        self.steps_json = json.dumps(value, separators=(",", ":"))

    @property
    def states(self) -> list[str | None]:
        return json.loads(self.states_json or "[]")

    @states.setter
    def states(self, value: list[str | None]) -> None:
        self.states_json = json.dumps(value, separators=(",", ":"))

    @property
    def exercises_done(self) -> int:
        return sum(1 for s in self.states if s == "done")


class ExerciseFeedback(Base):
    """An optional Too easy / Good / Too hard tap. Used only to suggest progression."""

    __tablename__ = "exercise_feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = _owner()
    day: Mapped[date] = mapped_column(Date, index=True)
    exercise_id: Mapped[str] = mapped_column(String(64), index=True)
    slot_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rating: Mapped[str] = mapped_column(String(16))  # too_easy | good | too_hard
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Progression(Base):
    """A person's current rung on each progression ladder (slot)."""

    __tablename__ = "progression"

    profile_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("profile.id", ondelete="CASCADE"), primary_key=True
    )
    slot_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    current_exercise_id: Mapped[str] = mapped_column(String(64))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PushSubscription(Base):
    __tablename__ = "push_subscription"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = _owner()
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    p256dh: Mapped[str] = mapped_column(Text)
    auth: Mapped[str] = mapped_column(Text)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ReminderLog(Base):
    __tablename__ = "reminder_log"
    __table_args__ = (
        UniqueConstraint("profile_id", "day", "slot", "method", name="uq_reminder_once"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = _owner()
    day: Mapped[date] = mapped_column(Date, index=True)
    slot: Mapped[str] = mapped_column(String(16))  # e.g. "09:30"
    method: Mapped[str] = mapped_column(String(16))  # push | email
    status: Mapped[str] = mapped_column(String(16))  # sent | skipped | failed
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Setting(Base):
    """Per-profile preferences (strength days, units, reminders, ...)."""

    __tablename__ = "setting"

    profile_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("profile.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value_json: Mapped[str] = mapped_column(Text)
