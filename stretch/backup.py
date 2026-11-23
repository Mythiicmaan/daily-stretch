"""Nightly database backups, restore, and a test restore.

- At 3:00 AM (or as soon as the app is up after that, if the PC was off), the app copies the
  database with SQLite's online backup API, so the copy is consistent even while it's in use.
- Layout under ``[backup] dir``: ``daily/stretch-YYYY-MM-DD.db`` (the newest 30 are kept) and
  ``monthly/stretch-YYYY-MM.db`` (the first backup of each month; the newest 12 are kept).
- Every copy is checked with ``PRAGMA integrity_check`` before it replaces anything.
- The last result is kept in ``backup_status.json`` in the data folder, reported by ``/health``,
  and shown to the owner on Home when something is wrong. A failure is retried hourly.
- ``restore`` puts a backup in place of the live database (the app must be stopped), keeping the
  current files aside as ``stretch-before-restore-<time>.db``. ``check`` is a test restore: it
  opens a copy of a backup in a temporary folder, upgrades it like the app would, and counts rows.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import sqlite3
import tempfile
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from .clock import Clock
from .config import Config

log = logging.getLogger("stretch.backup")

BACKUP_HOUR = 3
KEEP_DAILY = 30
KEEP_MONTHLY = 12
RETRY_AFTER = timedelta(hours=1)
STALE_AFTER = timedelta(hours=26)
STATUS_FILE = "backup_status.json"


class BackupError(Exception):
    """Something the owner needs to fix (no folder set, drive unplugged, bad file, ...)."""


# ---------------------------------------------------------------- making backups


def backup_root(cfg: Config) -> Path:
    if not cfg.backup_dir.strip():
        raise BackupError("No backup folder is set ([backup] dir in config.toml).")
    root = Path(cfg.backup_dir.strip())
    if root.drive and not Path(root.drive + "\\").exists():
        raise BackupError(f"The backup drive {root.drive} isn't connected.")
    return root


def _check(conn: sqlite3.Connection) -> None:
    result = conn.execute("PRAGMA integrity_check").fetchone()[0]
    if result != "ok":
        raise BackupError(f"The copy failed its integrity check: {result}")


def copy_database(src: Path, dest: Path) -> None:
    """Consistent copy of ``src`` to ``dest`` (a standalone file, not in WAL mode)."""
    if not src.exists():
        raise BackupError(f"There is no database at {src}.")
    tmp = dest.with_name(dest.name + ".tmp")
    tmp.unlink(missing_ok=True)
    source = sqlite3.connect(src, timeout=30)
    target = sqlite3.connect(tmp)
    try:
        source.backup(target)
        target.execute("PRAGMA journal_mode=DELETE")
        _check(target)
    finally:
        target.close()
        source.close()
    os.replace(tmp, dest)


def _prune(folder: Path, pattern: str, keep: int) -> list[Path]:
    old = sorted(folder.glob(pattern))[:-keep] if keep else []
    for p in old:
        p.unlink(missing_ok=True)
    return old


def make_backup(cfg: Config, today: date) -> Path:
    """Write today's backup (replacing an earlier one from today) and prune old ones."""
    root = backup_root(cfg)
    daily, monthly = root / "daily", root / "monthly"
    daily.mkdir(parents=True, exist_ok=True)
    monthly.mkdir(parents=True, exist_ok=True)
    dest = daily / f"stretch-{today.isoformat()}.db"
    copy_database(cfg.paths.db, dest)
    month = monthly / f"stretch-{today:%Y-%m}.db"
    if not month.exists():
        shutil.copy2(dest, month)
    _prune(daily, "stretch-????-??-??.db", KEEP_DAILY)
    _prune(monthly, "stretch-????-??.db", KEEP_MONTHLY)
    return dest


# ---------------------------------------------------------------- status


def _status_path(cfg: Config) -> Path:
    return cfg.paths.data_dir / STATUS_FILE


def read_status(cfg: Config) -> dict:
    try:
        return json.loads(_status_path(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_status(cfg: Config, status: dict) -> None:
    path = _status_path(cfg)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(status, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _when(value) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if value else None
    except ValueError:
        return None


def run_backup(cfg: Config, clock: Clock) -> tuple[bool, str]:
    """Make a backup and record the outcome. Returns (ok, file name or problem)."""
    status = read_status(cfg)
    stamp = clock.utcnow().isoformat(timespec="seconds")
    try:
        dest = make_backup(cfg, clock.today())
    except (BackupError, OSError, sqlite3.Error) as exc:
        detail = str(exc)[:300] or exc.__class__.__name__
        status.update(last_error_at=stamp, last_error=detail)
        _write_status(cfg, status)
        log.warning("backup failed: %s", detail)
        return False, detail
    status.update(last_ok_at=stamp, last_ok_file=dest.name, last_error_at=None, last_error=None)
    _write_status(cfg, status)
    log.info("backup written: %s", dest.name)
    return True, dest.name


def due(cfg: Config, clock: Clock) -> bool:
    """True when the most recent 3:00 AM has no successful backup after it yet."""
    if not cfg.backup_dir.strip():
        return False
    now = clock.now()
    target = now.replace(hour=BACKUP_HOUR, minute=0, second=0, microsecond=0)
    if now < target:
        target -= timedelta(days=1)
    target_utc = target.astimezone(UTC).replace(tzinfo=None)
    status = read_status(cfg)
    last_ok = _when(status.get("last_ok_at"))
    if last_ok and last_ok >= target_utc:
        return False
    last_err = _when(status.get("last_error_at"))
    return not (last_err and clock.utcnow() - last_err < RETRY_AFTER)


@dataclass(frozen=True)
class Summary:
    configured: bool
    ok: bool
    last_ok_at: str | None
    problem: str | None

    def as_dict(self) -> dict:
        return {
            "configured": self.configured,
            "ok": self.ok,
            "last_ok_at": self.last_ok_at,
            "problem": self.problem,
        }


def summary(cfg: Config, clock: Clock) -> Summary:
    """For /health and the owner's banner. Times are UTC."""
    status = read_status(cfg)
    last_ok = _when(status.get("last_ok_at"))
    last_err = _when(status.get("last_error_at"))
    ok_at = last_ok.isoformat(timespec="seconds") + "Z" if last_ok else None
    if not cfg.backup_dir.strip():
        if last_ok:  # backups were working, then the setting went blank
            return Summary(
                False, False, ok_at, "Backups stopped: [backup] dir in config.toml is blank."
            )
        return Summary(False, False, None, "No backup folder is set ([backup] dir in config.toml).")
    if last_err and (not last_ok or last_err > last_ok):
        return Summary(True, False, ok_at, status.get("last_error") or "The last backup failed.")
    if not last_ok:
        return Summary(True, False, None, "No backup has been made yet.")
    if clock.utcnow() - last_ok > STALE_AFTER:
        return Summary(True, False, ok_at, "The last backup is more than a day old.")
    return Summary(True, True, ok_at, None)


async def loop(app, interval: float = 300.0) -> None:
    """Background task started with the server: back up once a day after 3:00 AM."""
    st = app.state
    while True:
        try:
            if due(st.cfg, st.clock):
                await asyncio.to_thread(run_backup, st.cfg, st.clock)
        except Exception:  # never let the loop die
            log.exception("backup check failed")
        await asyncio.sleep(interval)


# ---------------------------------------------------------------- restore and test restore


def latest_backup(cfg: Config) -> Path:
    files = sorted((backup_root(cfg) / "daily").glob("stretch-????-??-??.db"))
    if not files:
        raise BackupError("There are no backups yet.")
    return files[-1]


def _open_checked(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise BackupError(f"Backup file not found: {path}")
    conn = sqlite3.connect(path)
    try:
        _check(conn)
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    except sqlite3.DatabaseError as exc:
        conn.close()
        raise BackupError(f"{path.name} isn't a usable database: {exc}") from exc
    if not {"alembic_version", "session_log"} <= tables:
        conn.close()
        raise BackupError(f"{path.name} isn't a Daily Stretch database.")
    return conn


def check_backup(path: Path) -> dict:
    """Test restore: upgrade a temporary copy the way the app would and count what's in it."""
    from .db import make_engine, migrate  # here, so the CLI stays light

    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "restore-test.db"
        shutil.copy2(path, copy)
        _open_checked(copy).close()
        engine = make_engine(copy)
        try:
            migrate(engine)
            with engine.connect() as conn:
                counts = {
                    "profiles": conn.exec_driver_sql("SELECT count(*) FROM profile").scalar(),
                    "sessions": conn.exec_driver_sql("SELECT count(*) FROM session_log").scalar(),
                    "latest_day": conn.exec_driver_sql("SELECT max(day) FROM session_log").scalar(),
                }
        finally:
            engine.dispose()
    return counts


def _assert_not_in_use(db: Path) -> None:
    if not db.exists():
        return
    conn = sqlite3.connect(db, timeout=1)
    try:
        conn.execute("BEGIN EXCLUSIVE")
        conn.rollback()
    except sqlite3.OperationalError as exc:
        raise BackupError("The app is still running. Stop it first (restore.ps1 does).") from exc
    finally:
        conn.close()


def restore(cfg: Config, backup_file: Path, clock: Clock) -> Path | None:
    """Replace the live database with ``backup_file``. Returns where the old one was kept."""
    _open_checked(backup_file).close()
    db = cfg.paths.db
    _assert_not_in_use(db)
    stamp = clock.now().strftime("%Y%m%d-%H%M%S")
    kept = db.with_name(f"stretch-before-restore-{stamp}.db")
    moved = None
    try:
        for suffix in ("", "-wal", "-shm"):
            cur = Path(f"{db}{suffix}")
            if cur.exists():
                os.replace(cur, Path(f"{kept}{suffix}"))
                moved = kept
    except PermissionError as exc:  # Windows won't move a file the app still has open
        raise BackupError("The app is still running. Stop it first (restore.ps1 does).") from exc
    tmp = db.with_name(db.name + ".restoring")
    shutil.copy2(backup_file, tmp)
    os.replace(tmp, db)
    return moved
