"""Upgrading a pre-profiles database keeps its data and gives it to an owner profile."""

from __future__ import annotations

import json

from sqlalchemy import text

from stretch.auth import hash_pin
from stretch.db import make_engine, make_sessionmaker, migrate
from stretch.profiles import all_profiles, finish_owner_setup, needs_setup


def test_upgrade_from_0001_with_data(tmp_path, clock, content):
    eng = make_engine(tmp_path / "old.db")
    migrate(eng, "0001")
    old_pin = hash_pin("2468")
    with eng.begin() as c:
        c.execute(
            text(
                "INSERT INTO session_log (day, section_id, started_at, updated_at, completed_at,"
                " steps_json, states_json, position) VALUES ('2026-11-17', 'A1',"
                " '2026-11-17 10:00:00', '2026-11-17 10:05:00', '2026-11-17 10:05:00',"
                " '[]', '[]', 0)"
            )
        )
        c.execute(
            text(
                "INSERT INTO progression (slot_id, current_exercise_id, updated_at)"
                " VALUES ('squat', 'split-squat', '2026-11-17 10:00:00')"
            )
        )
        c.execute(text("INSERT INTO setting (key, value_json) VALUES ('units', '\"imperial\"')"))
        c.execute(
            text("INSERT INTO setting (key, value_json) VALUES ('pin_hash', :v)"),
            {"v": json.dumps(old_pin)},
        )
    migrate(eng)
    with eng.begin() as c:
        assert c.execute(text("SELECT profile_id FROM session_log")).scalar() == 1
        assert c.execute(text("SELECT profile_id, slot_id FROM progression")).one() == (1, "squat")
        keys = c.execute(text("SELECT profile_id, key FROM setting")).all()
        assert keys == [(1, "units")]  # the old PIN moved onto the profile
    db = make_sessionmaker(eng)()
    (owner,) = all_profiles(db)
    assert owner.is_admin and owner.pin_hash == old_pin
    assert not needs_setup(db)  # it had a PIN, so it's ready; the name can be changed later
    db.close()
    eng.dispose()


def test_upgrade_without_pin_asks_owner_to_finish_setup(tmp_path, clock):
    eng = make_engine(tmp_path / "old.db")
    migrate(eng, "0001")
    with eng.begin() as c:
        c.execute(text("INSERT INTO setting (key, value_json) VALUES ('units', '\"metric\"')"))
    migrate(eng)
    db = make_sessionmaker(eng)()
    assert needs_setup(db)
    owner = finish_owner_setup(db, clock, "Alex", "1357")
    assert owner.id == 1 and owner.name == "Alex" and not needs_setup(db)
    db.close()
    eng.dispose()


def test_fresh_install_has_no_profiles(db):
    assert all_profiles(db) == [] and needs_setup(db)
