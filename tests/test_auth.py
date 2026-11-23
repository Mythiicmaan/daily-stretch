"""Profiles and sign-in: setup, PIN once per device, privacy, owner-only admin, guards."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from stretch.app import create_app
from stretch.auth import LoginLimiter, hash_pin, valid_new_pin, verify_pin

from .conftest import ALEX_PIN, SAM_PIN
from .test_web import finish, session_id, sign_in


@pytest.fixture
def app(cfg, clock, content):
    return create_app(cfg, clock=clock, content=content)


def device(app, ip="127.0.0.1"):
    return TestClient(app, client=(ip, 50000))


def test_pin_hashing():
    h = hash_pin("1234")
    assert h.startswith("scrypt$") and "1234" not in h
    assert verify_pin("1234", h)
    assert not verify_pin("1235", h)
    assert not verify_pin("1234", None)
    assert not verify_pin("1234", "garbage")
    assert valid_new_pin("0000") and not valid_new_pin("12") and not valid_new_pin("abcd")


def test_first_run_setup(app):
    with device(app) as c:
        r = c.get("/", follow_redirects=False)
        assert r.headers["location"] == "/setup"
        bad = c.post("/setup", data={"name": "Alex", "pin": "12", "confirm": "12"})
        assert bad.status_code == 400
        r = c.post(
            "/setup",
            data={"name": "Alex", "pin": "2468", "confirm": "2468"},
            follow_redirects=False,
        )
        assert r.headers["location"] == "/"
        assert "Hi, Alex" in c.get("/").text
        assert c.get("/setup", follow_redirects=False).headers["location"] == "/"
        assert (
            c.post(
                "/setup",
                data={"name": "X", "pin": "1111", "confirm": "1111"},
                follow_redirects=False,
            ).headers["location"]
            == "/"
        )


def test_pin_once_per_device_then_just_pick(app, alex, sam):
    with device(app) as phone:
        assert phone.get("/", follow_redirects=False).headers["location"] == "/who"
        assert "PIN needed on this device" in phone.get("/who").text
        r = phone.post(f"/who/{alex}", follow_redirects=False)
        assert r.headers["location"] == f"/who/{alex}/pin"
        assert phone.post(f"/who/{alex}/pin", data={"pin": "0000"}).status_code == 401
        sign_in(phone, alex, ALEX_PIN)
        assert "Hi, Alex" in phone.get("/").text
        # Switching away and back: no PIN again for Alex on this device...
        r = phone.post(f"/who/{alex}", follow_redirects=False)
        assert r.headers["location"] == "/"
        # ...but Sam still needs theirs here.
        assert (
            phone.post(f"/who/{sam}", follow_redirects=False).headers["location"].endswith("/pin")
        )
        # Signing out forgets this device for Alex.
        phone.post("/signout")
        assert (
            phone.post(f"/who/{alex}", follow_redirects=False).headers["location"].endswith("/pin")
        )


def test_htmx_and_api_without_sign_in(app, alex):
    with device(app) as c:
        r = c.post("/session/1/next", headers={"HX-Request": "true"})
        assert r.status_code == 401 and r.headers["hx-redirect"] == "/who"
        assert c.get("/static/css/app.css").status_code == 200
        assert c.get("/health").status_code == 200
        assert c.get("/manifest.webmanifest").status_code == 200


def test_progress_is_private_between_profiles(app, alex, sam):
    with device(app) as a:
        sign_in(a, alex, ALEX_PIN)
        a_log = session_id(a.get("/play/A2", follow_redirects=False))
        a.post(f"/session/{a_log}/next", headers={"HX-Request": "true"})
    with device(app, "127.0.0.2") as s:
        sign_in(s, sam, SAM_PIN)
        assert s.get(f"/session/{a_log}").status_code == 404  # can't open Alex's run
        assert s.post(f"/session/{a_log}/next").status_code == 404
        html = s.get("/").text
        assert "Hi, Sam" in html and "1/" not in html


def test_both_done_celebration(app, alex, sam):
    with device(app) as a, device(app, "127.0.0.2") as s:
        sign_in(a, alex, ALEX_PIN)
        sign_in(s, sam, SAM_PIN)
        for sid in ("A1", "A2", "A3"):
            finish(a, sid)
        assert "You both finished today" not in a.get("/").text
        for sid in ("A1", "A2"):
            finish(s, sid)
        last = finish(s, "A3")
        assert "You both finished today" in last
        assert "You both finished today" in a.get("/").text


def test_summary_api_shows_only_everyone_done(app, alex, sam):
    with device(app) as dashboard:  # direct, on this PC, no sign-in
        data = dashboard.get("/api/summary").json()
        assert data == {"date": "2026-11-18", "people": 2, "everyone_done_today": False}
        assert (
            dashboard.get("/api/summary", headers={"X-Forwarded-For": "192.0.2.7"}).status_code
            == 401
        )
    with device(app, "192.0.2.9") as remote:
        assert remote.get("/api/summary").status_code == 401


def test_only_owner_manages_people(app, alex, sam):
    with device(app) as owner:
        sign_in(owner, alex, ALEX_PIN)
        html = owner.get("/settings").text
        assert "People" in html and "Add a person" in html
        r = owner.post(
            "/settings/people/add", data={"name": "Kim", "pin": "4321"}, follow_redirects=False
        )
        assert r.headers["location"] == "/settings?saved=1"
        dup = owner.post(
            "/settings/people/add", data={"name": "kim", "pin": "4321"}, follow_redirects=False
        )
        assert dup.headers["location"] == "/settings?error=person"
        r = owner.post(f"/settings/people/{sam}/pin", data={"pin": "9999"}, follow_redirects=False)
        assert r.headers["location"] == "/settings?saved=1"
    with device(app, "127.0.0.2") as other:
        sign_in(other, sam, "9999")
        assert "Add a person" not in other.get("/settings").text
        assert (
            other.post("/settings/people/add", data={"name": "Eve", "pin": "1111"}).status_code
            == 403
        )
        assert other.post(f"/settings/people/{alex}/pin", data={"pin": "1111"}).status_code == 403


def test_change_own_pin_and_name(app, alex):
    with device(app) as c:
        sign_in(c, alex, ALEX_PIN)
        r = c.post(
            "/settings/pin",
            data={"current_pin": "0000", "new": "5555", "confirm": "5555"},
            follow_redirects=False,
        )
        assert r.headers["location"] == "/settings?error=pin-current"
        r = c.post(
            "/settings/pin",
            data={"current_pin": ALEX_PIN, "new": "55", "confirm": "55"},
            follow_redirects=False,
        )
        assert r.headers["location"] == "/settings?error=pin-new"
        r = c.post(
            "/settings/pin",
            data={"current_pin": ALEX_PIN, "new": "5555", "confirm": "5555"},
            follow_redirects=False,
        )
        assert r.headers["location"] == "/settings?saved=1"
        c.post("/settings/name", data={"name": "  Alexandra  "})
        assert "Hi, Alexandra" in c.get("/").text
    with device(app, "127.0.0.3") as fresh:
        sign_in(fresh, alex, "5555")


def test_lockout_after_repeated_misses(app, alex):
    with device(app) as c:
        for _ in range(5):
            assert c.post(f"/who/{alex}/pin", data={"pin": "1111"}).status_code == 401
        assert c.post(f"/who/{alex}/pin", data={"pin": ALEX_PIN}).status_code == 429


def test_limiter_backs_off():
    t = [0.0]
    lim = LoginLimiter(now=lambda: t[0])
    for _ in range(5):
        lim.miss("x")
    assert lim.locked_for("x") == pytest.approx(300)
    lim.miss("x")
    assert lim.locked_for("x") == pytest.approx(600)
    t[0] += 601
    assert lim.locked_for("x") == 0
    lim.success("x")
    assert lim.locked_for("x") == 0


def test_fetch_metadata_decides_first(app, alex):
    """Form posts under a strict referrer policy carry 'Origin: null'; Sec-Fetch-Site still
    tells us they came from our own page."""
    with device(app) as c:
        same = {"Sec-Fetch-Site": "same-origin", "Origin": "null"}
        r = c.post(f"/who/{alex}", headers=same, follow_redirects=False)
        assert r.status_code == 303
        cross = {"Sec-Fetch-Site": "cross-site", "Origin": "http://testserver"}
        assert c.post(f"/who/{alex}", headers=cross).status_code == 403
        assert c.post(f"/who/{alex}", headers={"Sec-Fetch-Site": "same-site"}).status_code == 403
        assert c.post(f"/who/{alex}", headers={"Origin": "null"}).status_code == 403


def test_cross_site_post_refused(app, alex):
    with device(app) as c:
        sign_in(c, alex, ALEX_PIN)
        assert (
            c.post("/settings", data={}, headers={"Origin": "https://evil.example"}).status_code
            == 403
        )
        ok = c.post(
            "/settings", data={}, headers={"Origin": "http://testserver"}, follow_redirects=False
        )
        assert ok.status_code == 303
        fwd = c.post(
            "/settings",
            data={},
            headers={"Origin": "https://pc.example", "X-Forwarded-Host": "pc.example"},
            follow_redirects=False,
        )
        assert fwd.status_code == 303


def test_security_headers(app, alex):
    with device(app) as c:
        r = c.get("/who")
        assert "default-src 'self'" in r.headers["content-security-policy"]
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["x-frame-options"] == "DENY"
        assert r.headers["cache-control"] == "no-store"
