"""Shared fixtures. Tests only ever use a throwaway data folder and the fake user "Alex"."""

from __future__ import annotations

from datetime import datetime

import pytest

from stretch.clock import FixedClock
from stretch.config import Paths, load_config
from stretch.content import load_content
from stretch.db import make_engine, make_sessionmaker, migrate

# A Wednesday (a default strength day), mid-morning.
ALEX_NOW = datetime(2026, 11, 18, 10, 0)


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
