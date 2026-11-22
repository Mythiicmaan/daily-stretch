"""Turn a section into the ordered list of player steps (screens).

A step is one screen in the player: one exercise, one side, one set, in one round. One-sided
moves become two steps ("switch sides"), multi-set holds become one step per set, and
multi-round sections repeat their items as a circuit. The list is snapshotted into the
session log when a section starts, so resuming later in the day shows exactly the same steps.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .content import Content, Section


@dataclass(frozen=True)
class Step:
    exercise_id: str
    item: int = 0  # index of the routine item this step came from
    slot_id: str | None = None
    side: int = 0  # 0 = both/none, 1 = first side, 2 = second side
    set_no: int = 1
    sets: int = 1
    round_no: int = 1
    rounds: int = 1
    optional: bool = False
    rate: bool = False  # show the Too easy / Good / Too hard prompt after this step

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> Step:
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})


def exercise_for_item(content: Content, section: Section, item_index: int, levels: dict) -> str:
    item = section.items[item_index]
    if item.slot:
        slot = content.slots[item.slot]
        ex_id = levels.get(slot.id) or slot.start
        return ex_id if ex_id in slot.ladder else slot.start
    return item.exercise


def expand_item(
    content: Content, section: Section, item_index: int, exercise_id: str, round_no: int
) -> list[Step]:
    """The steps for one item in one round, using ``exercise_id``."""
    item = section.items[item_index]
    ex = content.exercises[exercise_id]
    last_round = 1 if item.once else section.rounds
    sides = (1, 2) if ex.sides == "each" else (0,)
    out = []
    for set_no in range(1, ex.sets + 1):
        for side in sides:
            final_screen = set_no == ex.sets and side == sides[-1]
            out.append(
                Step(
                    exercise_id=exercise_id,
                    item=item_index,
                    slot_id=item.slot,
                    side=side,
                    set_no=set_no,
                    sets=ex.sets,
                    round_no=round_no,
                    rounds=section.rounds,
                    optional=item.optional,
                    rate=bool(item.slot)
                    and ex.is_rated
                    and round_no == last_round
                    and final_screen,
                )
            )
    return out


def build_steps(content: Content, section: Section, levels: dict[str, str]) -> list[Step]:
    """``levels`` maps slot id -> the user's current exercise id for that slot."""
    steps: list[Step] = []
    for round_no in range(1, section.rounds + 1):
        for idx, item in enumerate(section.items):
            if item.once and round_no > 1:
                continue
            ex_id = exercise_for_item(content, section, idx, levels)
            steps.extend(expand_item(content, section, idx, ex_id, round_no))
    return steps


def step_seconds(content: Content, step: Step, prev: Step | None = None) -> int:
    """Work time plus a transition: short when only switching sides or sets, longer for a
    new exercise (reading the screen and getting into position)."""
    ex = content.exercises[step.exercise_id]
    est = content.estimate
    work = ex.hold_seconds or ex.est_seconds or est.get("default_step_seconds", 40)
    same = prev is not None and prev.exercise_id == step.exercise_id
    transition = est.get("switch_seconds", 4) if same else est.get("transition_seconds", 8)
    return work + transition


def estimate_seconds(content: Content, steps: list[Step]) -> int:
    total, prev = 0, None
    for s in steps:
        if not s.optional:
            total += step_seconds(content, s, prev)
            prev = s
    return total


def estimate_minutes(content: Content, steps: list[Step]) -> int:
    """Rough minutes for the required (non-optional) steps, rounded to the nearest minute."""
    return max(1, round(estimate_seconds(content, steps) / 60))
