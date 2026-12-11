"""Run the app, or one of its maintenance commands.

python -m stretch                  run the app under the watcher, which restarts it when a
                                   new commit lands on main (what the scheduled task runs)
python -m stretch serve            run the app once (loopback only, port 8767), with
                                   reminders and the nightly backup
python -m stretch backup           make a backup now
python -m stretch check-backup [FILE]
                                   test restore: open a copy of the newest backup (or FILE)
python -m stretch restore FILE --yes
                                   put FILE in place of the database (stop the app first)
"""

from __future__ import annotations

import argparse
import copy
import ipaddress
import logging
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config import load_config


def setup_logging(logs_dir) -> None:
    logs_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        logs_dir / "stretch.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger("stretch")
    root.setLevel(logging.INFO)
    root.addHandler(handler)


def server_log_config(logs_dir: Path) -> dict:
    """Uvicorn's own logging, plus its startup and error messages in ``logs/server.log``
    (a scheduled task has no console). Access logs stay off the disk."""
    from uvicorn.config import LOGGING_CONFIG

    conf = copy.deepcopy(LOGGING_CONFIG)
    conf["formatters"]["file"] = {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}
    conf["handlers"]["file"] = {
        "class": "logging.handlers.RotatingFileHandler",
        "filename": str(logs_dir / "server.log"),
        "maxBytes": 1_000_000,
        "backupCount": 3,
        "encoding": "utf-8",
        "formatter": "file",
    }
    conf["loggers"]["uvicorn"]["handlers"].append("file")
    return conf


def serve(cfg, *, watched: bool = False) -> int:
    import uvicorn

    if not ipaddress.ip_address(cfg.host).is_loopback:
        print(f"Refusing to bind to {cfg.host}: this app listens on loopback only.")
        return 1
    server = uvicorn.Server(
        uvicorn.Config(
            "stretch.app:create_server_app",
            factory=True,
            host=cfg.host,
            port=cfg.port,
            proxy_headers=True,
            forwarded_allow_ips="127.0.0.1",
            log_level="info",
            log_config=server_log_config(cfg.paths.logs),
            timeout_graceful_shutdown=10,
        )
    )
    if watched:
        threading.Thread(target=exit_when_stdin_closes, args=(server,), daemon=True).start()
    try:
        server.run()
    except Exception:
        logging.getLogger("stretch").exception("the server stopped with an error")
        raise
    return 0 if server.started else 3  # 3: uvicorn's "could not start" code


def exit_when_stdin_closes(server) -> None:
    """Under the watcher, stdin is a pipe that it closes to ask for a clean stop."""
    try:
        while sys.stdin.buffer.read(1024):
            pass
    except (OSError, ValueError, AttributeError):
        pass
    server.should_exit = True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m stretch")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("watch", help="run the app and restart it on new commits (the default)")
    srv = sub.add_parser("serve", help="run the app once, without the watcher")
    srv.add_argument("--watched", action="store_true", help=argparse.SUPPRESS)
    sub.add_parser("backup", help="make a backup now")
    chk = sub.add_parser("check-backup", help="test restore of the newest backup (or FILE)")
    chk.add_argument("file", nargs="?", type=Path)
    res = sub.add_parser("restore", help="replace the database with a backup (app stopped)")
    res.add_argument("file", type=Path)
    res.add_argument("--yes", action="store_true", help="really do it")
    args = parser.parse_args(argv)

    cfg = load_config()
    if args.cmd in (None, "watch"):
        from . import watch

        return watch.run(cfg.paths.logs)  # its own log: the server writes stretch.log

    from . import backup  # here, so the watcher loads as little of the app as it can
    from .clock import Clock

    setup_logging(cfg.paths.logs)
    clock = Clock(cfg.timezone)
    try:
        if args.cmd == "serve":
            return serve(cfg, watched=args.watched)
        if args.cmd == "backup":
            ok, detail = backup.run_backup(cfg, clock)
            print(f"Backup written: {detail}" if ok else f"Backup failed: {detail}")
            return 0 if ok else 1
        if args.cmd == "check-backup":
            path = args.file or backup.latest_backup(cfg)
            c = backup.check_backup(path)
            print(
                f"Test restore OK: {path.name} opens and upgrades cleanly "
                f"({c['profiles']} profiles, {c['sessions']} sessions, latest {c['latest_day']})."
            )
            return 0
        if args.cmd == "restore":
            if not args.yes:
                print("Add --yes to replace the database (restore.ps1 asks for you).")
                return 1
            kept = backup.restore(cfg, args.file, clock)
            old = f" The old database is {kept.name}." if kept else ""
            print(f"Restored {args.file.name}.{old}")
            return 0
    except backup.BackupError as exc:
        print(f"Stopped: {exc}")
        return 1
    return 1


if __name__ == "__main__":
    sys.exit(main())
