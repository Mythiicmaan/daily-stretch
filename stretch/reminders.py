"""Reminders: each profile's reminder times, checked every minute while the app runs.

Rules (from the plan):
- A reminder fires at its time, or up to 2 hours later if the app was down (never later, so
  a restart in the evening doesn't send a pile of stale morning reminders).
- Each (person, day, time, method) is sent at most once, enforced by a unique row in
  ``reminder_log``.
- It's skipped if every section it mentions is already done today (or not scheduled today,
  like strength on a rest day).
- Nothing is sent for a time that passed before the person's profile existed (a new profile
  set up at 1 pm doesn't get a "failed" noon reminder before their phone is on).
- Every outcome is logged (sent / skipped / failed), and failures show as a banner on Home
  until a later reminder or a "Send a test now" goes through the same way.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import progress
from .clock import Clock
from .content import Content
from .mailer import MailNotConfigured, send_email
from .models import Profile, ReminderLog
from .prefs import Prefs, load_prefs
from .push import PushSender

log = logging.getLogger("stretch.reminders")
WINDOW = timedelta(hours=2)
METHODS = {"push": ("push",), "email": ("email",), "both": ("push", "email"), "off": ()}
TEST_SLOT = "test"  # reminder_log.slot for "Send a test now"


@dataclass(frozen=True)
class Message:
    title: str
    body: str
    url: str
    pending: tuple[str, ...]


def compose(content: Content, prefs: Prefs, day: date, reminder: dict, statuses) -> Message | None:
    """The notification for a reminder, or None if nothing it mentions is left today."""
    scheduled = {s.id for s in progress.sections_for_day(content, prefs, day)}
    pending = tuple(
        sid
        for sid in reminder.get("sections", [])
        if sid in scheduled and statuses.get(sid) and statuses[sid].state != "done"
    )
    if not pending:
        return None
    names = " + ".join(f"{sid} {content.sections[sid].name}" for sid in pending)
    body = (reminder.get("message") or "").strip() or f"Time for {names}"
    if "C" in pending and "strength" not in body.lower():
        body += " · Strength today"
    return Message("Daily Stretch", body, f"/play/{pending[0]}", pending)


def due(prefs: Prefs, now: datetime, since: datetime | None = None) -> list[dict]:
    """Reminders whose time has come within the last 2 hours. ``since`` (naive UTC, like
    ``Profile.created_at``) drops times before then."""
    if since is not None and since.tzinfo is not None:
        since = since.astimezone(UTC).replace(tzinfo=None)
    out = []
    for r in prefs.reminders:
        try:
            h, m = (int(x) for x in r["time"].split(":"))
        except (KeyError, ValueError):
            continue
        at = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if since is not None and at.astimezone(UTC).replace(tzinfo=None) < since:
            continue
        if at <= now < at + WINDOW:
            out.append(r)
    return out


def recipient_email(prefs: Prefs, profile: Profile, email_cfg: dict) -> str:
    if prefs.email:
        return prefs.email
    return email_cfg.get("to", "") if profile.is_admin else ""


def _already(db: Session, pid: int, day: date, slot: str, method: str) -> bool:
    q = select(ReminderLog.id).where(
        ReminderLog.profile_id == pid,
        ReminderLog.day == day,
        ReminderLog.slot == slot,
        ReminderLog.method == method,
    )
    return db.scalar(q) is not None


def deliver(
    db: Session,
    sender: PushSender,
    email_cfg: dict,
    profile: Profile,
    prefs: Prefs,
    method: str,
    msg: Message,
    *,
    smtp=None,
) -> tuple[str, str]:
    """Send one message one way. Returns (status, detail)."""
    if method == "push":
        res = sender.send(db, profile.id, msg.title, msg.body, msg.url, tag="reminder")
        if res.sent and not res.failed:
            return "sent", f"to {res.sent} phone{'s' if res.sent != 1 else ''}"
        return "failed", "; ".join(res.errors) or "not delivered"
    try:
        kw = {"smtp": smtp} if smtp else {}
        send_email(
            email_cfg,
            recipient_email(prefs, profile, email_cfg),
            msg.title,
            f"{msg.body}\n\nOpen the app to start.",
            **kw,
        )
        return "sent", "email"
    except MailNotConfigured as exc:
        return "failed", str(exc)
    except Exception as exc:  # SMTP and network errors
        return "failed", f"Email failed: {str(exc)[:200]}"


def run_once(
    db: Session,
    content: Content,
    clock: Clock,
    sender: PushSender,
    email_cfg: dict,
    *,
    smtp=None,
) -> list[ReminderLog]:
    """Check every profile and send whatever is due. Returns the new log rows."""
    now = clock.now()
    day = now.date()
    made: list[ReminderLog] = []
    for profile in db.scalars(select(Profile).order_by(Profile.id)):
        prefs = load_prefs(db, content, profile.id)
        methods = METHODS.get(prefs.notify_method, ())
        if not methods:
            continue
        reminders = due(prefs, now, since=profile.created_at)
        if not reminders:
            continue
        statuses = progress.status_for_day(db, content, profile.id, day)
        for r in reminders:
            for method in methods:
                if _already(db, profile.id, day, r["time"], method):
                    continue
                msg = compose(content, prefs, day, r, statuses)
                if msg is None:
                    status, detail = "skipped", "Already done today"
                else:
                    status, detail = deliver(
                        db, sender, email_cfg, profile, prefs, method, msg, smtp=smtp
                    )
                row = ReminderLog(
                    profile_id=profile.id,
                    day=day,
                    slot=r["time"],
                    method=method,
                    status=status,
                    detail=detail[:500],
                    created_at=clock.utcnow(),
                )
                try:
                    with db.begin_nested():
                        db.add(row)
                except IntegrityError:  # another check got there first
                    continue
                made.append(row)
                level = logging.WARNING if status == "failed" else logging.INFO
                log.log(
                    level,
                    "reminder %s %s for profile %s: %s (%s)",
                    r["time"],
                    method,
                    profile.id,
                    status,
                    detail,
                )
    db.commit()
    return made


def record_test(
    db: Session, clock: Clock, profile_id: int, method: str, status: str, detail: str
) -> ReminderLog:
    """Log a "Send a test now" result: one row per method per day, updated on each test.

    A test that goes through clears an earlier failure's banner (see ``latest_failure``).
    """
    day = clock.today()
    q = select(ReminderLog).where(
        ReminderLog.profile_id == profile_id,
        ReminderLog.day == day,
        ReminderLog.slot == TEST_SLOT,
        ReminderLog.method == method,
    )
    row = db.scalars(q).first()
    if row is None:
        row = ReminderLog(profile_id=profile_id, day=day, slot=TEST_SLOT, method=method)
        db.add(row)
    row.status, row.detail, row.created_at = status, detail[:500], clock.utcnow()
    db.commit()
    return row


def latest_failure(
    db: Session, profile_id: int, day: date, methods: tuple[str, ...] | None = None
) -> ReminderLog | None:
    """Today's most recent failure that still matters: the last real outcome (sent or failed,
    reminder or test) for its method was a failure. ``methods`` limits it to the ways this
    person is reminded now, so switching from phone to email drops an old phone failure."""
    q = (
        select(ReminderLog)
        .where(
            ReminderLog.profile_id == profile_id,
            ReminderLog.day == day,
            ReminderLog.status.in_(("sent", "failed")),
        )
        .order_by(ReminderLog.created_at, ReminderLog.id)
    )
    last: dict[str, ReminderLog] = {}
    for row in db.scalars(q):
        last[row.method] = row
    failed = [
        r for m, r in last.items() if r.status == "failed" and (methods is None or m in methods)
    ]
    return max(failed, key=lambda r: (r.created_at, r.id), default=None)


def todays_log(db: Session, profile_id: int, day: date) -> list[ReminderLog]:
    q = (
        select(ReminderLog)
        .where(ReminderLog.profile_id == profile_id, ReminderLog.day == day)
        .order_by(ReminderLog.created_at, ReminderLog.id)
    )
    return list(db.scalars(q))


async def loop(app, interval: float = 60.0) -> None:
    """Background task started with the server: check reminders every minute."""
    st = app.state
    while True:
        try:
            await asyncio.to_thread(_tick, st)
        except Exception:  # never let the loop die
            log.exception("reminder check failed")
        await asyncio.sleep(interval)


def _tick(st) -> None:
    with st.sessionmaker() as db:
        run_once(db, st.content, st.clock, st.push, st.cfg.email)
