"""Every exercise has its picture frames, and every picture is safe, self-contained SVG."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import pytest

from stretch.config import ROOT
from stretch.content import load_content

IMG_DIR = ROOT / "static" / "exercises"
SVGS = sorted(IMG_DIR.glob("*.svg"))


def test_every_exercise_image_exists():
    load_content(check_images=True)  # raises ContentError listing any missing file


def test_no_orphan_images():
    content = load_content()
    listed = {img for ex in content.exercises.values() for img in ex.image}
    on_disk = {f"exercises/{p.name}" for p in SVGS}
    assert on_disk == listed


def test_credits_cover_the_illustrations():
    credits = (ROOT / "CREDITS.md").read_text(encoding="utf-8")
    assert "static/exercises/" in credits
    assert "CC0" in credits


@pytest.mark.parametrize("path", SVGS, ids=lambda p: p.name)
def test_svg_is_self_contained(path):
    text = path.read_text(encoding="utf-8")
    root = ET.fromstring(text)  # well-formed XML
    assert root.tag.endswith("svg")
    assert root.get("viewBox") == "0 0 320 240"
    lowered = text.lower()
    for bad in ("<script", "<image", "<foreignobject", "href=", "javascript:", "@import"):
        assert bad not in lowered, f"{path.name} contains {bad}"
    assert not re.search(r"https?://(?!www\.w3\.org/2000/svg)", text)
