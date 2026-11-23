"""Shared fixtures. Tests only ever use a throwaway data folder and fake users ("Alex", "Sam")."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from stretch.clock import FixedClock
from stretch.config import Paths, load_config
from stretch.content import load_content
from stretch.db import make_engine, make_sessionmaker, migrate
from stretch.profiles import create_profile

# A Wednesday (a default strength day), mid-morning.
ALEX_NOW = datetime(2026, 11, 18, 10, 0)
ALEX_PIN, SAM_PIN = "1234", "5678"
# Alex and Sam set up their profiles a week earlier, so today's reminders all apply to them.
JOINED = FixedClock(ALEX_NOW - timedelta(days=7))


@pytest.fixture
def cfg(tmp_path):
    return load_config(Paths(tmp_path / "data"))


@pytest.fixture(scope="session")
def content():
    return load_content()


@pytest.fixture
def clock():
    return FixedClock(ALEX_NOW)


@pytest.fixture
def engine(cfg):
    eng = make_engine(cfg.paths.db)
    migrate(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine):
    s = make_sessionmaker(engine)()
    yield s
    s.close()


@pytest.fixture
def alex(db) -> int:
    p = create_profile(db, JOINED, "Alex", ALEX_PIN, is_admin=True)
    db.commit()
    return p.id


@pytest.fixture
def sam(db, alex) -> int:
    p = create_profile(db, JOINED, "Sam", SAM_PIN)
    db.commit()
    return p.id
