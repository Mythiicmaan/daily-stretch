"""Shared fixtures. Tests only ever use a throwaway data folder and the fake user "Alex"."""

from __future__ import annotations

import pytest

from stretch.config import Paths, load_config


@pytest.fixture
def cfg(tmp_path):
    return load_config(Paths(tmp_path / "data"))
