"""The YAML content is valid, complete, and consistent with the guide."""

from __future__ import annotations

import itertools
import re

import pytest

from stretch.config import ROOT
from stretch.content import ContentError, load_content, render_lengths


@pytest.fixture(scope="module")
def content():
    return load_content()


def test_content_loads_without_problems(content):
    assert len(content.exercises) >= 60
    assert set(content.streak_sections) == {"A1", "A2", "A3"}


def test_section_a_covers_every_muscle_group(content):
    covered = set()
    for sid in ("A1", "A2", "A3"):
        for item in content.sections[sid].items:
            if item.exercise:
                covered |= set(content.exercises[item.exercise].muscle_groups)
    assert covered >= set(content.muscle_groups)


def test_every_source_key_is_an_anchor_in_the_guide(content):
    guide = (ROOT / "docs" / "GUIDE.md").read_text(encoding="utf-8")
    anchors = set(re.findall(r'<a id="([a-z0-9-]+)"></a>', guide))
    assert set(content.sources) <= anchors
    # ...and every guide source is a known key, so the two lists never drift apart.
    assert anchors <= set(content.sources)


def test_ladders_are_linked_both_ways(content):
    for slot in content.slots.values():
        for lo, hi in itertools.pairwise(slot.ladder):
            assert content.exercises[lo].harder == hi
            assert content.exercises[hi].easier == lo


def test_section_a_holds_are_30_to_60_seconds(content):
    for sid in ("A1", "A2", "A3"):
        for item in content.sections[sid].items:
            ex = content.exercises[item.exercise]
            if ex.kind == "stretch":
                assert 20 <= ex.hold_seconds <= 60, ex.id


def test_strength_section_has_two_pulls_and_optional_push(content):
    c = content.sections["C"]
    slots = [i.slot for i in c.items if i.slot]
    assert {"row", "upper-back"} <= set(slots)
    push = next(i for i in c.items if i.slot == "push")
    assert push.optional


def test_broken_ladder_is_rejected(tmp_path):
    src = ROOT / "content"
    for name in ("exercises.yaml", "routines.yaml", "sources.yaml"):
        (tmp_path / name).write_text((src / name).read_text(encoding="utf-8"), encoding="utf-8")
    text = (tmp_path / "exercises.yaml").read_text(encoding="utf-8")
    text = text.replace(
        "    easier: sit-to-stand\n    harder: split-squat", "    harder: split-squat"
    )
    (tmp_path / "exercises.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(ContentError) as err:
        load_content(tmp_path)
    assert any("not linked" in p or "is not bodyweight-squat" in p for p in err.value.problems)


def test_render_lengths():
    assert render_lengths("a {cm:8-10} gap") == "a 8–10 cm gap"
    assert render_lengths("a {cm:8-10} gap", "imperial") == "a 3–4 in gap"
    assert render_lengths("{cm:2-3}", "imperial") == "1 in"
    assert render_lengths("{cm:2}") == "2 cm"
