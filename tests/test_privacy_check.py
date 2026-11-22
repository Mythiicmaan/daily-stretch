"""The private-data guard blocks what it should and allows licensed exercise images."""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("cpd", ROOT / "scripts" / "check_private_data.py")
cpd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cpd)


def problems(text: str, terms: list[str] | None = None) -> list[str]:
    return cpd.check_text(text, cpd.compile_terms(terms or []))


def test_denylist_terms_are_whole_token_and_case_insensitive():
    assert problems("Alex stretched today", ["alex"])
    assert not problems("Alexander stretched today", ["alex"])
    assert problems("hold the\n  big   stretch", ["big stretch"])


def ip(*octets: int) -> str:
    # Built at runtime so this file doesn't trip the very check it tests.
    return ".".join(str(o) for o in octets)


def test_private_and_public_addresses_blocked():
    assert problems("server at " + ip(192, 168, 1, 20))
    assert problems("tailnet " + ip(100, 101, 102, 103))
    assert problems("public " + ip(8, 8, 8, 8))
    assert problems("my-pc.tail1234." + "ts" + ".net")


def test_safe_addresses_allowed():
    assert not problems("bind 127.0.0.1:8767 and sample 192.0.2.10 in 192.168.0.0/16")
    assert not problems("version 1.2.3.4.5 and doc range 2001:db8::1")


def test_binary_and_spreadsheets_blocked(tmp_path):
    (tmp_path / "x.xlsx").write_bytes(b"PK")
    (tmp_path / "blob.txt").write_bytes(b"a\x00b")
    pats = cpd.compile_terms([])
    assert cpd.check_file(tmp_path / "x.xlsx", pats, {})
    assert cpd.check_file(tmp_path / "blob.txt", pats, {})


def test_exercise_image_needs_matching_allowlist_hash(tmp_path, monkeypatch):
    img_dir = tmp_path / "static" / "exercises"
    img_dir.mkdir(parents=True)
    img = img_dir / "calf.webp"
    img.write_bytes(b"RIFF\x00\x00WEBP")
    monkeypatch.setattr(cpd, "ROOT", tmp_path)
    pats = cpd.compile_terms([])
    digest = hashlib.sha256(img.read_bytes()).hexdigest()

    assert cpd.check_file(img, pats, {}), "unlisted image must be blocked"
    assert not cpd.check_file(img, pats, {"static/exercises/calf.webp": digest})
    assert cpd.check_file(img, pats, {"static/exercises/calf.webp": "0" * 64}), "stale hash"

    other = tmp_path / "static" / "photo.webp"
    other.write_bytes(img.read_bytes())
    assert cpd.check_file(other, pats, {"static/photo.webp": digest}), "only static/exercises/"


def test_mask_never_echoes_full_value():
    assert cpd.mask("secret") == "s****t"
