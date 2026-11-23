"""Create a FAKE sample user for development, tests, and screenshots.

    python scripts/make_sample_data.py                 # -> ./data/sample/
    python scripts/make_sample_data.py --force         # rebuild it
    $env:STRETCH_DATA_DIR = "$PWD\\data\\sample"; python -m stretch

Two made-up people: "Alex" (the owner, PIN 1234) with about two months of history (a current
streak, a longer best streak, partial days, strength sessions with ratings, a few progressed
levels, and one pending "move up?" suggestion), and "Sam" (PIN 5678) with a few weeks of
history. ``--both-done`` finishes section A for both today, to show the shared celebration.
It never touches the real data folder.
"""

from __future__ import annotations

import argparse
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from stretch import progress, progression  # noqa: E402
from stretch.clock import FixedClock  # noqa: E402
from stretch.config import DEFAULT_DATA_DIR, Paths, load_config  # noqa: E402
from stretch.content import load_content  # noqa: E402
from stretch.db import make_engine, make_sessionmaker, migrate, session_scope  # noqa: E402
from stretch.prefs import load_prefs  # noqa: E402
from stretch.profiles import create_profile  # noqa: E402

LEVELS = {
    "squat": "split-squat",
    "deep-squat": "squat-hold-heels-raised",
    "row": "band-standing-row",
    "core-front": "forearm-plank",
    "core-side": "side-plank",
    "upper-back": "band-pull-apart",
}


def refuse_real_dir(target: Path) -> None:
    real = Path(DEFAULT_DATA_DIR)
    if target.resolve() == real.resolve() or (target / "denylist.txt").exists():
        sys.exit(
            f"Refusing to write sample data into {target}: that looks like the real data folder."
        )


def run_section(db, clock, content, pid, sid, rng, *, finish=True, skip_rate=0.05, ratings=None):
    levels = progression.current_levels(db, content, pid)
    log = progress.start_or_resume(db, clock, content, pid, sid, levels, again=True)
    while log.completed_at is None:
        step = progress.current_step(log)
        if not finish and log.position >= len(log.steps) // 2:
            break
        if step.rate:
            r = (ratings or {}).get(step.slot_id) or rng.choice(
                ["good", "good", "good", "too_hard"]
            )
            progression.record_feedback(db, clock, pid, log.day, step.exercise_id, step.slot_id, r)
        state = "skipped" if (step.optional or rng.random() < skip_rate) else "done"
        progress.mark_and_advance(log, clock, state)
        clock.advance(seconds=40)
    db.flush()
    return log


def history(db, clock, content, pid, today, rng, *, days, best_run, current_run, odds, both_done):
    prefs = load_prefs(db, content, pid)
    for offset in range(-days, 1):
        day = today + timedelta(days=offset)
        clock.when = (
            datetime.combine(day, datetime.min.time()).replace(hour=9, minute=20).astimezone()
        )
        if offset == 0:
            run_section(db, clock, content, pid, "A1", rng)
            clock.when = clock.when.replace(hour=12, minute=40)
            if both_done:
                run_section(db, clock, content, pid, "A2", rng)
                run_section(db, clock, content, pid, "A3", rng)
            else:
                run_section(db, clock, content, pid, "A2", rng, finish=False)
            continue
        full = offset in best_run or offset in current_run or rng.random() < odds
        partial = not full and rng.random() < 0.5
        if full:
            for sid, hour in (("A1", 9), ("A2", 12), ("A3", 15)):
                clock.when = clock.when.replace(hour=hour, minute=rng.randint(5, 50))
                run_section(db, clock, content, pid, sid, rng)
        elif partial:
            clock.when = clock.when.replace(hour=12, minute=30)
            run_section(db, clock, content, pid, rng.choice(["A1", "A2", "A3"]), rng)
        if (full or partial) and rng.random() < 0.8:
            clock.when = clock.when.replace(hour=12, minute=55)
            good = {"deep-squat": "good"} if offset >= -5 else None
            run_section(db, clock, content, pid, "B", rng, ratings=good)
        if prefs.is_strength_day(day) and (full or rng.random() < 0.4):
            clock.when = clock.when.replace(hour=16, minute=10)
            # Recent strength days rate the split squat "too easy" -> one suggestion;
            # everything else is rated "good" lately so only that one shows.
            recent = offset >= -5
            ratings = {s: ("too_easy" if s == "squat" else "good") for s in content.slots}
            run_section(db, clock, content, pid, "C", rng, ratings=ratings if recent else None)


def build(data_dir: Path, today: date, *, both_done: bool = False) -> None:
    cfg = load_config(Paths(data_dir))
    engine = make_engine(cfg.paths.db)
    migrate(engine)
    content = load_content()
    rng = random.Random(20261122)
    clock = FixedClock(datetime.combine(today - timedelta(days=62), datetime.min.time()))
    with session_scope(make_sessionmaker(engine)) as db:
        alex = create_profile(db, clock, "Alex", "1234", is_admin=True).id
        sam = create_profile(db, clock, "Sam", "5678").id
        for slot, ex in LEVELS.items():
            progression.set_level(db, clock, content, alex, slot, ex)
        history(
            db,
            clock,
            content,
            alex,
            today,
            rng,
            days=60,
            best_run=set(range(-40, -24)),
            current_run=set(range(-9, 0)),
            odds=0.35,
            both_done=both_done,
        )
        history(
            db,
            clock,
            content,
            sam,
            today,
            rng,
            days=20,
            best_run=set(),
            current_run=set(range(-3, 0)),
            odds=0.5,
            both_done=both_done,
        )
    engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", default=str(ROOT / "data" / "sample"))
    parser.add_argument("--force", action="store_true", help="replace an existing sample database")
    parser.add_argument("--today", help="pretend today is YYYY-MM-DD (default: real today)")
    parser.add_argument("--both-done", action="store_true", help="finish section A for both today")
    args = parser.parse_args(argv)

    target = Path(args.data_dir)
    refuse_real_dir(target)
    db = target / "stretch.db"
    if db.exists():
        if not args.force:
            print(f"{db} already exists. Use --force to rebuild it.")
            return 1
        for p in target.glob("stretch.db*"):
            p.unlink()
    today = date.fromisoformat(args.today) if args.today else date.today()
    build(target, today, both_done=args.both_done)
    print(f"Sample users 'Alex' (PIN 1234) and 'Sam' (PIN 5678) written to {target}")
    print("Run it:  .\\.venv\\Scripts\\python scripts\\run_dev.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
