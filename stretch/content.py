"""Load and validate the exercise and routine content in ``content/*.yaml``.

Content is data, not code: the app never hard-codes an exercise. Everything here is checked
at startup so a typo in the YAML fails loudly instead of showing a broken screen.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from .config import CONTENT_DIR, ROOT

KINDS = ("stretch", "mobility", "strength", "squat-practice")
SIDES = ("one", "each")
SCHEDULES = ("daily", "strength_days", "anytime")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_LEN_TOKEN = re.compile(r"\{cm:([\d.]+)(?:-([\d.]+))?\}")


class ContentError(ValueError):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("Invalid content:\n  - " + "\n  - ".join(problems))


@dataclass(frozen=True)
class Exercise:
    id: str
    name: str
    kind: str
    muscle_groups: tuple[str, ...]
    equipment: tuple[str, ...]
    dose: str
    sides: str
    steps: tuple[str, ...]
    cues: tuple[str, ...]
    mistakes: tuple[str, ...]
    image: tuple[str, ...]
    image_credit: str
    sources: tuple[str, ...]
    hold_seconds: int | None = None
    sets: int = 1
    est_seconds: int | None = None
    easier: str | None = None
    harder: str | None = None
    note: str | None = None

    @property
    def is_rated(self) -> bool:
        """Strength and squat-practice moves get the Too easy / Good / Too hard prompt."""
        return self.kind in ("strength", "squat-practice")


@dataclass(frozen=True)
class Item:
    exercise: str | None = None
    slot: str | None = None
    optional: bool = False
    once: bool = False


@dataclass(frozen=True)
class Section:
    id: str
    group: str
    name: str
    blurb: str
    schedule: str
    counts_for_streak: bool
    items: tuple[Item, ...]
    rounds: int = 1


@dataclass(frozen=True)
class Slot:
    id: str
    name: str
    ladder: tuple[str, ...]
    start: str


@dataclass(frozen=True)
class Content:
    muscle_groups: dict[str, str]
    equipment: dict[str, str]
    exercises: dict[str, Exercise]
    sections: dict[str, Section]
    slots: dict[str, Slot]
    sources: dict[str, str]
    progression: dict
    defaults: dict
    estimate: dict

    @property
    def streak_sections(self) -> list[str]:
        return [s.id for s in self.sections.values() if s.counts_for_streak]

    def slot_for(self, exercise_id: str) -> Slot | None:
        for slot in self.slots.values():
            if exercise_id in slot.ladder:
                return slot
        return None

    def exercises_for_group(self, group_id: str) -> list[Exercise]:
        return [e for e in self.exercises.values() if group_id in e.muscle_groups]


# ---------------------------------------------------------------- text helpers


def render_lengths(text: str, units: str = "metric") -> str:
    """Replace ``{cm:8-10}`` tokens with "8–10 cm" or "3–4 in"."""

    def fmt(n: float) -> str:
        return f"{n:g}"

    def repl(m: re.Match) -> str:
        lo = float(m.group(1))
        hi = float(m.group(2)) if m.group(2) else None
        if units == "imperial":
            lo_i = max(1, round(lo / 2.54))
            hi_i = max(1, round(hi / 2.54)) if hi is not None else None
            if hi_i is None or hi_i == lo_i:
                return f"{lo_i} in"
            return f"{lo_i}–{hi_i} in"
        return f"{fmt(lo)}–{fmt(hi)} cm" if hi is not None else f"{fmt(lo)} cm"

    return _LEN_TOKEN.sub(repl, text)


# ---------------------------------------------------------------- loading


def _tuple(v) -> tuple:
    if v is None:
        return ()
    if isinstance(v, list | tuple):
        return tuple(v)
    return (v,)


def _load_yaml(path: Path):
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_content(content_dir: Path = CONTENT_DIR, *, check_images: bool = False) -> Content:
    ex_raw = _load_yaml(content_dir / "exercises.yaml")
    rt_raw = _load_yaml(content_dir / "routines.yaml")
    sources = _load_yaml(content_dir / "sources.yaml") or {}
    problems: list[str] = []

    groups = {g["id"]: g["label"] for g in ex_raw.get("muscle_groups", [])}
    equipment = {e["id"]: e["label"] for e in ex_raw.get("equipment", [])}

    exercises: dict[str, Exercise] = {}
    for raw in ex_raw.get("exercises", []):
        eid = raw.get("id", "?")
        if eid in exercises:
            problems.append(f"{eid}: duplicate id")
            continue
        try:
            ex = Exercise(
                id=eid,
                name=raw["name"],
                kind=raw["kind"],
                muscle_groups=_tuple(raw.get("muscle_groups")),
                equipment=_tuple(raw.get("equipment")),
                dose=raw["dose"],
                sides=raw.get("sides", "one"),
                steps=_tuple(raw.get("steps")),
                cues=_tuple(raw.get("cues")),
                mistakes=_tuple(raw.get("mistakes")),
                image=_tuple(raw.get("image")),
                image_credit=raw.get("image_credit") or "",
                sources=_tuple(raw.get("sources")),
                hold_seconds=raw.get("hold_seconds"),
                sets=raw.get("sets", 1),
                est_seconds=raw.get("est_seconds"),
                easier=raw.get("easier"),
                harder=raw.get("harder"),
                note=raw.get("note"),
            )
        except KeyError as exc:
            problems.append(f"{eid}: missing field {exc}")
            continue
        exercises[eid] = ex

    for ex in exercises.values():
        p = f"exercise {ex.id}"
        if ex.kind not in KINDS:
            problems.append(f"{p}: unknown kind {ex.kind!r}")
        if ex.sides not in SIDES:
            problems.append(f"{p}: sides must be one of {SIDES}")
        if not 3 <= len(ex.steps) <= 6:
            problems.append(f"{p}: needs 3-6 steps (has {len(ex.steps)})")
        if not 1 <= len(ex.mistakes) <= 3:
            problems.append(f"{p}: needs 1-3 mistakes (has {len(ex.mistakes)})")
        if not ex.cues:
            problems.append(f"{p}: needs at least one cue")
        if not ex.muscle_groups and ex.kind != "mobility":
            problems.append(f"{p}: needs at least one muscle group")
        for g in ex.muscle_groups:
            if g not in groups:
                problems.append(f"{p}: unknown muscle group {g!r}")
        if not ex.equipment:
            problems.append(f"{p}: needs equipment (use [none])")
        for e in ex.equipment:
            if e not in equipment:
                problems.append(f"{p}: unknown equipment {e!r}")
        for key in ex.sources:
            if key not in sources:
                problems.append(f"{p}: unknown source key {key!r}")
        if not ex.image:
            problems.append(f"{p}: needs at least one image")
        if not ex.image_credit:
            problems.append(f"{p}: needs image_credit")
        if ex.hold_seconds is not None and (
            not isinstance(ex.hold_seconds, int) or ex.hold_seconds <= 0
        ):
            problems.append(f"{p}: hold_seconds must be a positive integer")
        if not isinstance(ex.sets, int) or ex.sets < 1:
            problems.append(f"{p}: sets must be >= 1")
        for direction, other_dir in (("easier", "harder"), ("harder", "easier")):
            target = getattr(ex, direction)
            if target is None:
                continue
            if target not in exercises:
                problems.append(f"{p}: {direction} -> unknown exercise {target!r}")
            elif getattr(exercises[target], other_dir) != ex.id:
                problems.append(
                    f"{p}: {direction} is {target} but {target}.{other_dir} is not {ex.id}"
                )
        if check_images:
            for img in ex.image:
                if not (ROOT / "static" / img).is_file():
                    problems.append(f"{p}: image file missing: static/{img}")

    slots: dict[str, Slot] = {}
    for raw in rt_raw.get("slots", []):
        slot = Slot(raw["id"], raw["name"], _tuple(raw["ladder"]), raw["start"])
        slots[slot.id] = slot
        for eid in slot.ladder:
            if eid not in exercises:
                problems.append(f"slot {slot.id}: unknown exercise {eid!r}")
        if slot.start not in slot.ladder:
            problems.append(f"slot {slot.id}: start {slot.start!r} not in ladder")
        known = [e for e in slot.ladder if e in exercises]
        for lo, hi in itertools.pairwise(known):
            if exercises[lo].harder != hi or exercises[hi].easier != lo:
                problems.append(f"slot {slot.id}: {lo} and {hi} are not linked easier/harder")
        if known:
            if exercises[known[0]].easier is not None:
                problems.append(f"slot {slot.id}: first rung {known[0]} has an easier neighbor")
            if exercises[known[-1]].harder is not None:
                problems.append(f"slot {slot.id}: last rung {known[-1]} has a harder neighbor")

    laddered = {e for s in slots.values() for e in s.ladder}
    for ex in exercises.values():
        if ex.kind == "strength" and ex.id not in laddered:
            problems.append(f"exercise {ex.id}: strength moves must be on a slot ladder")

    sections: dict[str, Section] = {}
    for raw in rt_raw.get("sections", []):
        items = []
        for it in raw.get("items", []):
            item = Item(
                exercise=it.get("exercise"),
                slot=it.get("slot"),
                optional=bool(it.get("optional", False)),
                once=bool(it.get("once", False)),
            )
            if (item.exercise is None) == (item.slot is None):
                problems.append(
                    f"section {raw['id']}: each item needs exactly one of exercise/slot"
                )
            elif item.exercise and item.exercise not in exercises:
                problems.append(f"section {raw['id']}: unknown exercise {item.exercise!r}")
            elif item.slot and item.slot not in slots:
                problems.append(f"section {raw['id']}: unknown slot {item.slot!r}")
            items.append(item)
        sec = Section(
            id=raw["id"],
            group=raw["group"],
            name=raw["name"],
            blurb=raw.get("blurb", ""),
            schedule=raw.get("schedule", "daily"),
            counts_for_streak=bool(raw.get("counts_for_streak", False)),
            items=tuple(items),
            rounds=int(raw.get("rounds", 1)),
        )
        if sec.schedule not in SCHEDULES:
            problems.append(f"section {sec.id}: unknown schedule {sec.schedule!r}")
        if sec.rounds < 1:
            problems.append(f"section {sec.id}: rounds must be >= 1")
        if sec.id in sections:
            problems.append(f"section {sec.id}: duplicate id")
        sections[sec.id] = sec

    # Section A must stretch every muscle group across A1-A3.
    covered: set[str] = set()
    for sec in sections.values():
        if sec.group != "A":
            continue
        for item in sec.items:
            if item.exercise and item.exercise in exercises:
                covered.update(exercises[item.exercise].muscle_groups)
    missing = [g for g in groups if g not in covered]
    if missing:
        problems.append(f"section A does not cover muscle groups: {', '.join(missing)}")
    for g in groups:
        if not any(g in e.muscle_groups and e.kind == "stretch" for e in exercises.values()):
            problems.append(f"muscle group {g} has no stretch in the library")

    defaults = rt_raw.get("defaults", {})
    for d in defaults.get("strength_days", []):
        if d not in WEEKDAYS:
            problems.append(f"defaults: unknown strength day {d!r}")

    if problems:
        raise ContentError(problems)
    return Content(
        muscle_groups=groups,
        equipment=equipment,
        exercises=exercises,
        sections=sections,
        slots=slots,
        sources=sources,
        progression=rt_raw.get("progression", {}),
        defaults=defaults,
        estimate=rt_raw.get("estimate", {}),
    )


@lru_cache(maxsize=1)
def get_content() -> Content:
    return load_content(check_images=True)
