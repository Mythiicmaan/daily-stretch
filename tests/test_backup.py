"""Nightly backups: the copy, retention, when it runs, status, restore, and the test restore."""

from __future__ import annotations

import dataclasses
import logging
import os
import sqlite3
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from stretch import backup
from stretch.__main__ import main, server_log_config
from stretch.app import create_app

from .conftest import ALEX_PIN
from .helpers import finish_section


@pytest.fixture
def bcfg(cfg, tmp_path):
    return dataclasses.replace(cfg, backup_dir=str(tmp_path / "backups"))


@pytest.fixture
def filled(db, clock, content, alex):
    finish_section(db, clock, content, alex, "A1")
    db.commit()


def at(clock, hh, mm=0, days=0):
    clock.when = (clock.when + timedelta(days=days)).replace(hour=hh, minute=mm, second=0)


def test_backup_is_a_checked_standalone_copy(bcfg, clock, engine, filled):
    path = backup.make_backup(bcfg, clock.today())
    assert path.name == "stretch-2026-11-18.db" and path.parent.name == "daily"
    assert (path.parent.parent / "monthly" / "stretch-2026-11.db").exists()
    conn = sqlite3.connect(path)
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    assert conn.execute("SELECT count(*) FROM session_log").fetchone()[0] == 1
    conn.close()
    assert not list(path.parent.glob("*.tmp"))


def test_retention_keeps_30_daily_and_12_monthly(bcfg, clock, engine):
    root = backup.backup_root(bcfg)
    (root / "daily").mkdir(parents=True)
    (root / "monthly").mkdir(parents=True)
    start = date(2026, 9, 1)
    for i in range(40):
        (root / "daily" / f"stretch-{start + timedelta(days=i)}.db").write_bytes(b"x")
    for m in range(1, 13):
        (root / "monthly" / f"stretch-2025-{m:02d}.db").write_bytes(b"x")
    (root / "daily" / "notes.txt").write_text("not a backup")
    backup.make_backup(bcfg, clock.today())
    daily = sorted(p.name for p in (root / "daily").glob("stretch-*.db"))
    assert len(daily) == 30 and daily[-1] == "stretch-2026-11-18.db"
    monthly = sorted(p.name for p in (root / "monthly").glob("stretch-*.db"))
    assert len(monthly) == 12
    assert monthly[0] == "stretch-2025-02.db" and monthly[-1] == "stretch-2026-11.db"
    assert (root / "daily" / "notes.txt").exists(), "only backup files are pruned"


def test_monthly_copy_is_the_first_of_the_month(bcfg, clock, engine):
    backup.make_backup(bcfg, date(2026, 11, 1))
    month = backup.backup_root(bcfg) / "monthly" / "stretch-2026-11.db"
    first = month.stat().st_mtime_ns
    backup.make_backup(bcfg, date(2026, 11, 2))
    assert month.stat().st_mtime_ns == first


def test_not_set_up(cfg, clock, engine):
    with pytest.raises(backup.BackupError, match="No backup folder"):
        backup.make_backup(cfg, clock.today())
    assert not backup.due(cfg, clock), "nothing to do until a folder is set"


@pytest.mark.skipif(os.name != "nt" or os.path.exists("Q:\\"), reason="needs a missing drive")
def test_missing_drive(cfg):
    gone = dataclasses.replace(cfg, backup_dir=r"Q:\Backups\Stretch")
    with pytest.raises(backup.BackupError, match="Q: isn't connected"):
        backup.backup_root(gone)


def test_due_once_a_day_after_3am(bcfg, clock, engine):
    at(clock, 2, 30)
    assert backup.due(bcfg, clock), "never backed up: catch up now"
    ok, _ = backup.run_backup(bcfg, clock)
    assert ok and not backup.due(bcfg, clock)
    at(clock, 3, 0)
    assert backup.due(bcfg, clock), "3:00 AM came: time for today's"
    backup.run_backup(bcfg, clock)
    at(clock, 23, 0)
    assert not backup.due(bcfg, clock)
    at(clock, 9, 0, days=1)  # the PC was off at 3:00; back up when it's up
    assert backup.due(bcfg, clock)


def test_failure_is_recorded_and_retried_hourly(bcfg, clock, engine):
    blocker = backup.backup_root(bcfg)
    blocker.write_text("a file where the backup folder should be")
    at(clock, 3, 5)
    ok, detail = backup.run_backup(bcfg, clock)
    assert not ok and detail
    s = backup.summary(bcfg, clock)
    assert s.configured and not s.ok and s.problem == detail
    at(clock, 3, 30)
    assert not backup.due(bcfg, clock), "wait an hour before retrying"
    at(clock, 4, 10)
    assert backup.due(bcfg, clock)
    blocker.unlink()
    assert backup.run_backup(bcfg, clock)[0]
    assert backup.summary(bcfg, clock).ok


def test_summary_states(cfg, bcfg, clock, engine):
    assert not backup.summary(cfg, clock).configured
    assert backup.summary(bcfg, clock).problem == "No backup has been made yet."
    backup.run_backup(bcfg, clock)
    s = backup.summary(bcfg, clock)
    assert s.ok and s.last_ok_at.endswith("Z")
    clock.advance(hours=27)
    assert "more than a day old" in backup.summary(bcfg, clock).problem


def test_restore_keeps_the_old_database(bcfg, clock, engine, db, content, alex, filled):
    path = backup.make_backup(bcfg, clock.today())
    finish_section(db, clock, content, alex, "A2")  # done after the backup
    db.commit()
    db.close()
    engine.dispose()
    kept = backup.restore(bcfg, path, clock)
    assert kept.name.startswith("stretch-before-restore-") and kept.exists()
    conn = sqlite3.connect(bcfg.paths.db)
    assert conn.execute("SELECT count(*) FROM session_log").fetchone()[0] == 1
    conn.close()


def test_restore_refuses_bad_files_and_a_running_app(bcfg, clock, engine, tmp_path):
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"not a database at all, just some bytes" * 50)
    with pytest.raises(backup.BackupError):
        backup.restore(bcfg, junk, clock)
    other = tmp_path / "other.db"
    sqlite3.connect(other).execute("CREATE TABLE t (x)").connection.close()
    with pytest.raises(backup.BackupError, match="isn't a Daily Stretch database"):
        backup.restore(bcfg, other, clock)
    with pytest.raises(backup.BackupError, match="not found"):
        backup.restore(bcfg, tmp_path / "missing.db", clock)
    good = backup.make_backup(bcfg, clock.today())
    busy = sqlite3.connect(bcfg.paths.db)
    busy.execute("BEGIN IMMEDIATE")  # the app in the middle of a write
    try:
        with pytest.raises(backup.BackupError, match="still running"):
            backup.restore(bcfg, good, clock)
    finally:
        busy.rollback()
        busy.close()
    assert bcfg.paths.db.exists()


def test_check_backup_is_a_test_restore(bcfg, clock, engine, filled):
    backup.make_backup(bcfg, clock.today())
    counts = backup.check_backup(backup.latest_backup(bcfg))
    assert counts == {"profiles": 1, "sessions": 1, "latest_day": "2026-11-18"}


@pytest.fixture
def no_log_leak():
    logger = logging.getLogger("stretch")
    before = list(logger.handlers)
    yield
    for h in logger.handlers[len(before) :]:
        logger.removeHandler(h)
        h.close()


def test_cli(bcfg, clock, engine, filled, monkeypatch, capsys, no_log_leak):
    monkeypatch.setenv("STRETCH_DATA_DIR", str(bcfg.paths.data_dir))
    cfg_text = bcfg.paths.config.read_text(encoding="utf-8")
    bcfg.paths.config.write_text(
        cfg_text.replace('dir = ""', f"dir = '{bcfg.backup_dir}'"), encoding="utf-8"
    )
    assert main(["backup"]) == 0
    assert "Backup written: stretch-" in capsys.readouterr().out
    assert main(["check-backup"]) == 0
    assert "Test restore OK" in capsys.readouterr().out
    assert main(["restore", str(bcfg.paths.db)]) == 1, "needs --yes"


def test_health_reports_backups_and_owner_sees_banner(bcfg, clock, content, alex, sam):
    app = create_app(bcfg, clock=clock, content=content)
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        h = c.get("/health").json()
        assert h["backup"] == {
            "configured": True,
            "ok": False,
            "last_ok_at": None,
            "problem": "No backup has been made yet.",
        }
        c.post(f"/who/{alex}", follow_redirects=False)
        c.post(f"/who/{alex}/pin", data={"pin": ALEX_PIN})
        assert "Backups need attention" in c.get("/").text
        backup.run_backup(bcfg, clock)
        assert "Backups need attention" not in c.get("/").text
        assert c.get("/health").json()["backup"]["ok"]


def test_server_errors_go_to_a_log_file(tmp_path):
    import logging.config

    conf = server_log_config(tmp_path)
    assert "file" in conf["loggers"]["uvicorn"]["handlers"]
    assert "file" not in conf["loggers"]["uvicorn.access"].get("handlers", [])
    logging.config.dictConfig(conf)
    try:
        logging.getLogger("uvicorn.error").error("boom")
        for h in logging.getLogger("uvicorn").handlers:
            h.flush()
        assert "boom" in (tmp_path / "server.log").read_text(encoding="utf-8")
    finally:
        for h in list(logging.getLogger("uvicorn").handlers):
            logging.getLogger("uvicorn").removeHandler(h)
            h.close()


def test_blank_setting_after_backups_worked_is_flagged(cfg, bcfg, clock, content, alex):
    assert backup.run_backup(bcfg, clock)[0]
    s = backup.summary(cfg, clock)  # same data folder, [backup] dir now blank
    assert not s.configured and not s.ok and s.last_ok_at
    assert "dir in config.toml is blank" in s.problem
    app = create_app(cfg, clock=clock, content=content)
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        c.post(f"/who/{alex}", follow_redirects=False)
        c.post(f"/who/{alex}/pin", data={"pin": ALEX_PIN})
        assert "Backups need attention" in c.get("/").text


def test_never_set_up_shows_no_banner(cfg, clock, content, alex):
    app = create_app(cfg, clock=clock, content=content)
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        c.post(f"/who/{alex}", follow_redirects=False)
        c.post(f"/who/{alex}/pin", data={"pin": ALEX_PIN})
        assert "Backups need attention" not in c.get("/").text
