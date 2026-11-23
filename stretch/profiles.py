"""People who use this install. Only the owner (admin) can add profiles."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import hash_pin, valid_new_pin, verify_pin
from .clock import Clock
from .models import Profile

MAX_NAME = 40


class ProfileError(ValueError):
    pass


def clean_name(name: str) -> str:
    name = " ".join((name or "").split())
    if not 1 <= len(name) <= MAX_NAME:
        raise ProfileError(f"A name needs 1–{MAX_NAME} characters.")
    return name


def all_profiles(db: Session) -> list[Profile]:
    return list(db.scalars(select(Profile).order_by(Profile.id)))


def get_profile(db: Session, profile_id: int | None) -> Profile | None:
    return db.get(Profile, profile_id) if profile_id else None


def create_profile(
    db: Session, clock: Clock, name: str, pin: str, *, is_admin: bool = False
) -> Profile:
    name = clean_name(name)
    if not valid_new_pin(pin):
        raise ProfileError("A PIN must be 4–8 digits.")
    if any(p.name.lower() == name.lower() for p in all_profiles(db)):
        raise ProfileError("There's already a profile with that name.")
    p = Profile(name=name, pin_hash=hash_pin(pin), is_admin=is_admin, created_at=clock.utcnow())
    db.add(p)
    db.flush()
    return p


def needs_setup(db: Session) -> bool:
    """True before the owner has a usable profile (none yet, or one left by a migration
    without a PIN)."""
    profiles = all_profiles(db)
    return not profiles or any(p.is_admin and not p.pin_hash for p in profiles)


def finish_owner_setup(db: Session, clock: Clock, name: str, pin: str) -> Profile:
    """First run: create the owner, or complete the placeholder a migration made."""
    name = clean_name(name)
    if not valid_new_pin(pin):
        raise ProfileError("A PIN must be 4–8 digits.")
    placeholder = next((p for p in all_profiles(db) if p.is_admin and not p.pin_hash), None)
    if placeholder:
        placeholder.name = name
        placeholder.pin_hash = hash_pin(pin)
        db.flush()
        return placeholder
    if all_profiles(db):
        raise ProfileError("Setup is already done.")
    return create_profile(db, clock, name, pin, is_admin=True)


def set_pin(db: Session, profile: Profile, pin: str) -> None:
    if not valid_new_pin(pin):
        raise ProfileError("A PIN must be 4–8 digits.")
    profile.pin_hash = hash_pin(pin)
    db.flush()


def check_pin(profile: Profile, pin: str) -> bool:
    return verify_pin(pin, profile.pin_hash)
