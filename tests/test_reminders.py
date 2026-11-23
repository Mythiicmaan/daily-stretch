"""Reminders: composing, timing, once per slot, skipping done sections, and delivery.

Nothing here talks to a real push service or mail server: sending is faked.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import ClassVar

import pytest
from pywebpush import WebPushException
from sqlalchemy import select

from stretch import progress, reminders
from stretch.models import PushSubscription, ReminderLog
from stretch.prefs import Prefs, load_prefs, set_pref
from stretch.profiles import create_profile
from stretch.push import PushSender, generate_keys, save_subscription, write_keys_to_config

from .helpers import finish_section

WED = date(2026, 11, 18)


class FakeResponse:
    def __init__(self, status):
        self.status_code = status


class FakePush:
    def __init__(self, fail_status=None):
        self.calls = []
        self.fail_status = fail_status

    def __call__(self, **kw):
        self.calls.append(kw)
        if self.fail_status:
            raise WebPushException("push failed", response=FakeResponse(self.fail_status))


class FakeSMTP:
    sent: ClassVar[list] = []

    def __init__(self, host, port, timeout=None):
        self.host, self.port = host, port

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, context=None):
        pass

    def login(self, user, password):
        self.user = user

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)


@pytest.fixture
def keys():
    priv, pub = generate_keys()
    return {
        "vapid_private_key": priv,
        "vapid_public_key": pub,
        "vapid_subject": "mailto:a@example.com",
    }


@pytest.fixture
def phone(db, clock, alex):
    save_subscription(
        db,
        clock,
        alex,
        {"endpoint": "https://push.example/abc", "keys": {"p256dh": "BPk", "auth": "xyz"}},
        "test",
    )
    db.commit()


def at(clock, hh, mm=0):
    clock.when = clock.when.replace(hour=hh, minute=mm, second=0)


def statuses(db, content, pid, day):
    return progress.status_for_day(db, content, pid, day)


# ---------------------------------------------------------------- composing and timing


def test_compose_lists_pending_sections(db, content, alex):
    prefs = Prefs()
    msg = reminders.compose(
        content,
        prefs,
        WED,
        {"sections": ["A2", "B"], "message": ""},
        statuses(db, content, alex, WED),
    )
    assert msg.pending == ("A2", "B")
    assert "A2 Hips & back" in msg.body and msg.url == "/play/A2"


def test_compose_adds_strength_note_on_strength_days(db, content, alex):
    r = {"sections": ["A3", "C"], "message": "Afternoon reset: A3"}
    msg = reminders.compose(content, Prefs(), WED, r, statuses(db, content, alex, WED))
    assert msg.body == "Afternoon reset: A3 · Strength today"
    thu = date(2026, 11, 19)  # not a strength day: C isn't pending, so no note
    msg = reminders.compose(content, Prefs(), thu, r, statuses(db, content, alex, thu))
    assert msg.pending == ("A3",) and "Strength" not in msg.body


def test_compose_nothing_left(db, clock, content, alex):
    finish_section(db, clock, content, alex, "A1")
    msg = reminders.compose(
        content, Prefs(), WED, {"sections": ["A1"]}, statuses(db, content, alex, WED)
    )
    assert msg is None


def test_due_window():
    prefs = Prefs(reminders=[{"time": "09:00", "sections": ["A1"], "message": ""}])
    assert reminders.due(prefs, datetime(2026, 11, 18, 8, 59)) == []
    assert len(reminders.due(prefs, datetime(2026, 11, 18, 9, 0))) == 1
    assert len(reminders.due(prefs, datetime(2026, 11, 18, 10, 59))) == 1
    assert reminders.due(prefs, datetime(2026, 11, 18, 11, 0)) == []


# ---------------------------------------------------------------- run_once


def test_sends_once_per_slot(db, clock, content, alex, phone, keys):
    fake = FakePush()
    sender = PushSender(keys, send=fake)
    at(clock, 9, 5)
    rows = reminders.run_once(db, content, clock, sender, {})
    assert [(r.slot, r.method, r.status) for r in rows] == [("09:00", "push", "sent")]
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["vapid_claims"] == {"sub": "mailto:a@example.com"}
    assert '"url": "/play/A1"' in call["data"]
    at(clock, 9, 30)
    assert reminders.run_once(db, content, clock, sender, {}) == []
    assert len(fake.calls) == 1, "never twice for the same slot"


def test_skips_when_already_done(db, clock, content, alex, phone, keys):
    at(clock, 8)
    finish_section(db, clock, content, alex, "A1")
    db.commit()
    fake = FakePush()
    at(clock, 9, 1)
    rows = reminders.run_once(db, content, clock, PushSender(keys, send=fake), {})
    assert [(r.status, r.detail) for r in rows] == [("skipped", "Already done today")]
    assert fake.calls == []


def test_failure_is_logged_and_bannered(db, clock, content, alex, keys):
    at(clock, 9, 1)  # nobody has turned on notifications yet
    rows = reminders.run_once(db, content, clock, PushSender(keys, send=FakePush()), {})
    assert rows[0].status == "failed"
    assert "No phone" in rows[0].detail
    assert reminders.latest_failure(db, alex, clock.today()).id == rows[0].id


def subscribe(db, clock, pid, name="abc"):
    data = {"endpoint": f"https://push.example/{name}", "keys": {"p256dh": "a", "auth": "b"}}
    save_subscription(db, clock, pid, data, "test")
    db.commit()


def test_successful_test_clears_the_banner(db, clock, content, alex, keys):
    at(clock, 9, 1)  # fails: no phone yet
    reminders.run_once(db, content, clock, PushSender(keys, send=FakePush()), {})
    at(clock, 9, 30)
    reminders.record_test(db, clock, alex, "push", "failed", "still nothing")
    assert reminders.latest_failure(db, alex, clock.today()).detail == "still nothing"
    subscribe(db, clock, alex)
    at(clock, 9, 40)
    reminders.record_test(db, clock, alex, "push", "sent", "to 1 phone")
    assert reminders.latest_failure(db, alex, clock.today()) is None
    tests = [r for r in reminders.todays_log(db, alex, clock.today()) if r.slot == "test"]
    assert [(r.status, r.detail) for r in tests] == [("sent", "to 1 phone")], "one row, updated"


def test_later_reminder_that_goes_through_clears_the_banner(db, clock, content, alex, keys):
    sender = PushSender(keys, send=FakePush())
    at(clock, 9, 1)
    reminders.run_once(db, content, clock, sender, {})
    assert reminders.latest_failure(db, alex, clock.today()) is not None
    subscribe(db, clock, alex)
    at(clock, 12, 1)
    rows = reminders.run_once(db, content, clock, sender, {})
    assert [r.status for r in rows] == ["sent"]
    assert reminders.latest_failure(db, alex, clock.today()) is None


def test_banner_only_for_current_methods(db, clock, content, alex, keys):
    at(clock, 9, 1)
    reminders.run_once(db, content, clock, PushSender(keys, send=FakePush()), {})
    day = clock.today()
    assert reminders.latest_failure(db, alex, day, ("push",)) is not None
    assert reminders.latest_failure(db, alex, day, ("email",)) is None
    assert reminders.latest_failure(db, alex, day, ()) is None


def test_new_profile_gets_no_reminders_from_before_it_existed(db, clock, content, keys):
    at(clock, 13, 30)
    jo = create_profile(db, clock, "Jo", "4321").id  # set up at 1:30 pm, no phone yet
    db.commit()
    sender = PushSender(keys, send=FakePush())
    assert reminders.run_once(db, content, clock, sender, {}) == [], "12:00 was before Jo"
    assert reminders.latest_failure(db, jo, clock.today()) is None
    subscribe(db, clock, jo, "jo")
    at(clock, 15, 5)
    rows = reminders.run_once(db, content, clock, sender, {})
    assert [(r.slot, r.status) for r in rows] == [("15:00", "sent")]


def test_not_set_up_on_server(db, clock, content, alex, phone):
    at(clock, 9, 1)
    rows = reminders.run_once(db, content, clock, PushSender({}), {})
    assert rows[0].status == "failed" and "VAPID" in rows[0].detail


def test_gone_subscription_is_removed(db, clock, content, alex, phone, keys):
    at(clock, 9, 1)
    rows = reminders.run_once(db, content, clock, PushSender(keys, send=FakePush(410)), {})
    assert rows[0].status == "failed" and "expired" in rows[0].detail
    assert db.scalars(select(PushSubscription)).all() == []


def test_other_push_errors_are_reported(db, clock, content, alex, phone, keys):
    at(clock, 9, 1)
    rows = reminders.run_once(db, content, clock, PushSender(keys, send=FakePush(500)), {})
    assert rows[0].status == "failed" and "500" in rows[0].detail
    assert len(db.scalars(select(PushSubscription)).all()) == 1


def test_off_sends_nothing(db, clock, content, alex, keys):
    set_pref(db, alex, "notify_method", "off")
    at(clock, 9, 1)
    assert reminders.run_once(db, content, clock, PushSender(keys, send=FakePush()), {}) == []


def test_each_profile_gets_their_own(db, clock, content, alex, sam, keys):
    save_subscription(
        db,
        clock,
        sam,
        {"endpoint": "https://push.example/sam", "keys": {"p256dh": "a", "auth": "b"}},
        "t",
    )
    set_pref(db, sam, "reminders", [{"time": "12:00", "sections": ["A2"], "message": "Midday"}])
    db.commit()
    fake = FakePush()
    at(clock, 12, 5)
    rows = reminders.run_once(db, content, clock, PushSender(keys, send=fake), {})
    by_profile = {(r.profile_id, r.slot): r.status for r in rows}
    assert by_profile[(sam, "12:00")] == "sent"
    assert by_profile[(alex, "12:00")] == "failed"  # Alex has no phone subscribed
    assert [c["subscription_info"]["endpoint"] for c in fake.calls] == ["https://push.example/sam"]


def test_email_backup(db, clock, content, alex, keys):
    FakeSMTP.sent.clear()
    set_pref(db, alex, "notify_method", "email")
    set_pref(db, alex, "email", "alex@example.com")
    cfg = {
        "username": "sender@example.com",
        "app_password": "x",
        "smtp_host": "smtp.example.com",
        "smtp_port": 587,
    }
    at(clock, 9, 1)
    rows = reminders.run_once(db, content, clock, PushSender(keys), cfg, smtp=FakeSMTP)
    assert rows[0].status == "sent"
    msg = FakeSMTP.sent[0]
    assert msg["To"] == "alex@example.com" and msg["Subject"] == "Daily Stretch"


def test_email_not_configured(db, clock, content, alex, keys):
    set_pref(db, alex, "notify_method", "email")
    at(clock, 9, 1)
    rows = reminders.run_once(db, content, clock, PushSender(keys), {}, smtp=FakeSMTP)
    assert rows[0].status == "failed" and "app password" in rows[0].detail


def test_log_rows_are_unique_per_slot(db, clock, content, alex, keys):
    at(clock, 9, 1)
    reminders.run_once(db, content, clock, PushSender(keys, send=FakePush()), {})
    reminders.run_once(db, content, clock, PushSender(keys, send=FakePush()), {})
    assert len(db.scalars(select(ReminderLog)).all()) == 1


# ---------------------------------------------------------------- keys and subscriptions


def test_write_keys_to_config(cfg):
    assert write_keys_to_config(cfg.paths.config)
    text = cfg.paths.config.read_text(encoding="utf-8")
    assert 'vapid_private_key = ""' not in text and 'vapid_public_key = ""' not in text
    assert not write_keys_to_config(cfg.paths.config), "never overwrite without --force"


def test_subscription_validation_and_reassignment(db, clock, alex, sam):
    with pytest.raises(ValueError):
        save_subscription(
            db,
            clock,
            alex,
            {"endpoint": "http://insecure", "keys": {"p256dh": "a", "auth": "b"}},
            "",
        )
    with pytest.raises(ValueError):
        save_subscription(db, clock, alex, {"endpoint": "https://x"}, "")
    data = {"endpoint": "https://push.example/one", "keys": {"p256dh": "a", "auth": "b"}}
    save_subscription(db, clock, alex, data, "")
    save_subscription(db, clock, sam, data, "")  # the phone changed hands
    (sub,) = db.scalars(select(PushSubscription)).all()
    assert sub.profile_id == sam


def test_prefs_email_default(db, content, alex):
    assert load_prefs(db, content, alex).email == ""
