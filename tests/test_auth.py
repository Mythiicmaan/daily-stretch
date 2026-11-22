"""Optional PIN, lockout, local-only API access, cross-site POST refusal, headers."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from stretch.app import create_app
from stretch.auth import LoginLimiter, hash_pin, valid_new_pin, verify_pin


@pytest.fixture
def app(cfg, clock, content):
    return create_app(cfg, clock=clock, content=content)


def local_client(app):
    return TestClient(app, client=("127.0.0.1", 50000))


def set_pin(c, pin="2468"):
    r = c.post("/settings/pin", data={"new": pin, "confirm": pin}, follow_redirects=False)
    assert r.headers["location"] == "/settings?saved=1"


def test_pin_hashing():
    h = hash_pin("1234")
    assert h.startswith("scrypt$") and "1234" not in h
    assert verify_pin("1234", h)
    assert not verify_pin("1235", h)
    assert not verify_pin("1234", None)
    assert not verify_pin("1234", "garbage")
    assert valid_new_pin("0000") and not valid_new_pin("12") and not valid_new_pin("abcd")


def test_no_pin_means_open(app):
    with local_client(app) as c:
        assert c.get("/").status_code == 200
        assert c.get("/login", follow_redirects=False).status_code == 303


def test_pin_protects_pages(app):
    with local_client(app) as owner:
        set_pin(owner)
        assert owner.get("/").status_code == 200  # setting the PIN signs you in
    with local_client(app) as stranger:
        r = stranger.get("/", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/login"
        r = stranger.post("/session/1/next", headers={"HX-Request": "true"})
        assert r.status_code == 401 and r.headers["hx-redirect"] == "/login"
        assert stranger.get("/static/css/app.css").status_code == 200
        assert stranger.get("/health").status_code == 200
        assert stranger.get("/manifest.webmanifest").status_code == 200
        assert stranger.post("/login", data={"pin": "0000"}).status_code == 401
        r = stranger.post("/login", data={"pin": "2468"}, follow_redirects=False)
        assert r.status_code == 303
        assert stranger.get("/").status_code == 200


def test_lockout_after_repeated_misses(app):
    with local_client(app) as owner:
        set_pin(owner)
    with local_client(app) as c:
        for _ in range(5):
            assert c.post("/login", data={"pin": "1111"}).status_code == 401
        r = c.post("/login", data={"pin": "2468"})
        assert r.status_code == 429  # locked even with the right PIN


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


def test_change_and_remove_pin_need_current(app):
    with local_client(app) as c:
        set_pin(c)
        r = c.post("/settings/pin", data={"current": "0000", "remove": "1"}, follow_redirects=False)
        assert r.headers["location"] == "/settings?error=pin-current"
        r = c.post(
            "/settings/pin",
            data={"current": "2468", "new": "12", "confirm": "12"},
            follow_redirects=False,
        )
        assert r.headers["location"] == "/settings?error=pin-new"
        r = c.post("/settings/pin", data={"current": "2468", "remove": "1"}, follow_redirects=False)
        assert r.headers["location"] == "/settings?saved=1"
    with local_client(app) as stranger:
        assert stranger.get("/").status_code == 200


def test_summary_api_local_only_without_login(app):
    with local_client(app) as owner:
        set_pin(owner)
    with local_client(app) as dashboard:
        assert dashboard.get("/api/summary").status_code == 200
        via_tailscale = dashboard.get("/api/summary", headers={"X-Forwarded-For": "192.0.2.7"})
        assert via_tailscale.status_code == 401
    with TestClient(app, client=("192.0.2.9", 50000)) as remote:
        assert remote.get("/api/summary").status_code == 401


def test_cross_site_post_refused(app):
    with local_client(app) as c:
        r = c.post("/settings", data={}, headers={"Origin": "https://evil.example"})
        assert r.status_code == 403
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


def test_security_headers(app):
    with local_client(app) as c:
        r = c.get("/")
        assert "default-src 'self'" in r.headers["content-security-policy"]
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["x-frame-options"] == "DENY"
        assert r.headers["cache-control"] == "no-store"
        assert (
            "stretch_session" not in r.headers.get("set-cookie", "")
            or "samesite=lax" in r.headers["set-cookie"].lower()
        )
