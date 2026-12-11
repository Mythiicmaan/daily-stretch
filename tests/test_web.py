"""Pages, the player flow over HTTP, settings, and the PWA endpoints (signed in as Alex)."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from stretch.app import create_app
from stretch.models import ExerciseFeedback, SessionLog

from .conftest import ALEX_PIN
from .helpers import on_day

HX = {"HX-Request": "true"}


@pytest.fixture
def app(cfg, clock, content, alex, sam):
    return create_app(cfg, clock=clock, content=content)


def sign_in(c: TestClient, pid: int, pin: str) -> None:
    r = c.post(f"/who/{pid}", follow_redirects=False)
    if r.headers["location"].endswith("/pin"):
        r = c.post(f"/who/{pid}/pin", data={"pin": pin}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"


@pytest.fixture
def client(app, alex):
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        sign_in(c, alex, ALEX_PIN)
        yield c


def session_id(resp) -> int:
    return int(re.search(r"/session/(\d+)", resp.headers["location"]).group(1))


def test_pages_render(client):
    for path in [
        "/",
        "/library",
        "/library?group=hamstrings",
        "/library?equipment=band&kind=strength",
        "/exercise/butterfly",
        "/calendar",
        "/calendar?month=2026-10",
        "/calendar?month=garbage",
        "/settings",
        "/guide",
        "/health",
    ]:
        r = client.get(path)
        assert r.status_code == 200, path


def test_home_is_tiles_without_tab_bar(client):
    html = client.get("/").text
    assert "Hi, Alex" in html
    assert 'class="tiles-grid"' in html
    assert 'class="tabs"' not in html
    assert "C · Strength" not in html  # A1 comes first
    assert "A1 · Lower body" in html  # the hero tile


def test_unknown_things_404(client):
    assert client.get("/exercise/nope").status_code == 404
    assert client.get("/play/Z9", follow_redirects=False).status_code == 404
    assert client.get("/session/999").status_code == 404


def test_library_lists_every_group(client, content):
    html = client.get("/library").text
    for label in content.muscle_groups.values():
        assert label.replace("&", "&amp;") in html


def test_guide_renders_sources_with_anchors(client):
    html = client.get("/guide").text
    assert 'id="warneke-2025"' in html
    assert "not medical advice" in html


def finish(client, sid):
    log_id = session_id(client.get(f"/play/{sid}", follow_redirects=False))
    for _ in range(60):
        r = client.post(f"/session/{log_id}/next", headers=HX)
        assert r.status_code == 200
        if "done</h1>" in r.text:
            return r.text
    pytest.fail("section never finished")


def test_player_flow_and_streak(client):
    for sid in ("A1", "A2", "A3"):
        finish(client, sid)
    html = client.get("/").text
    assert re.search(r'stat-num">1<', html)  # streak counts once A1-A3 are done
    assert "B · Deep-squat practice" in html  # the hero moves on to what's left today
    for sid in ("B", "C"):
        finish(client, sid)
    assert "All done ✓" in client.get("/").text


def test_non_htmx_actions_redirect(client):
    log_id = session_id(client.get("/play/D", follow_redirects=False))
    r = client.post(f"/session/{log_id}/next", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/session/{log_id}"
    assert client.post(f"/session/{log_id}/back", follow_redirects=False).status_code == 303


def test_resume_after_leaving(client):
    log_id = session_id(client.get("/play/A2", follow_redirects=False))
    client.post(f"/session/{log_id}/next", headers=HX)
    client.post(f"/session/{log_id}/skip", headers=HX)
    assert session_id(client.get("/play/A2", follow_redirects=False)) == log_id
    assert "3/" in client.get(f"/session/{log_id}").text
    assert "2/" in client.get("/").text  # home shows the half-done section's progress


def test_rating_records_feedback(client, app):
    log_id = session_id(client.get("/play/C", follow_redirects=False))
    html = ""
    for _ in range(40):
        html = client.get(f"/session/{log_id}").text
        if "How was that?" in html:
            break
        client.post(f"/session/{log_id}/next", headers=HX)
    assert "How was that?" in html
    assert (
        client.post(f"/session/{log_id}/rate", data={"rating": "too_easy"}, headers=HX).status_code
        == 200
    )
    with app.state.sessionmaker() as s:
        fb = s.query(ExerciseFeedback).one()
        assert fb.rating == "too_easy" and fb.slot_id == "squat"
    assert client.post(f"/session/{log_id}/rate", data={"rating": "meh"}).status_code == 400


def test_swap_over_http(client, app):
    log_id = session_id(client.get("/play/C", follow_redirects=False))
    client.post(f"/session/{log_id}/next", headers=HX)  # past the warm-up, onto the squat
    r = client.post(f"/session/{log_id}/swap", data={"direction": "harder"}, headers=HX)
    assert "Split squat" in r.text
    with app.state.sessionmaker() as s:
        log = s.get(SessionLog, log_id)
        assert {st["exercise_id"] for st in log.steps if st["slot_id"] == "squat"} == {
            "split-squat"
        }


def test_single_exercise_player(client):
    log_id = session_id(client.get("/play/single:butterfly", follow_redirects=False))
    assert "Back to the exercise" in client.post(f"/session/{log_id}/next", headers=HX).text


def test_settings_save(client):
    form = {
        "strength_days": ["tue", "thu"],
        "units": "imperial",
        "notify_method": "push",
        "r0_time": "08:15",
        "r0_message": "Morning",
        "r0_sections": ["A1"],
        "r1_time": "99:99",
        "level_squat": "split-squat",
        "level_push": "not-on-ladder",
    }
    assert client.post("/settings", data=form, follow_redirects=False).status_code == 303
    html = client.get("/settings").text
    assert 'value="tue" checked' in html and 'value="mon" checked' not in html
    assert 'value="08:15"' in html and "99:99" not in html
    assert 'value="imperial" checked' in html
    assert re.search(r'<option value="split-squat"\s+selected', html)
    assert "3–4 in" in client.get("/exercise/ankle-rocks").text


def test_level_from_exercise_page(client):
    client.post("/exercise/hip-thrust/level")
    assert "This is your current level." in client.get("/exercise/hip-thrust").text
    assert client.post("/exercise/butterfly/level").status_code == 400


def test_suggestion_accept(client, app, clock, alex):
    from stretch import progression as pg

    with app.state.sessionmaker() as s:
        for _ in range(2):
            clock.advance(minutes=1)
            pg.record_feedback(
                s, clock, alex, clock.today(), "bodyweight-squat", "squat", "too_easy"
            )
        s.commit()
    assert "Ready to progress?" in client.get("/").text
    clock.advance(minutes=1)
    client.post("/suggestion/squat/accept")
    assert "Ready to progress?" not in client.get("/").text


def test_push_subscribe_and_test_button(client, app):
    bad = client.post("/push/subscribe", json={"endpoint": "nope"})
    assert bad.status_code == 400
    sub = {"endpoint": "https://push.example/phone", "keys": {"p256dh": "a", "auth": "b"}}
    r = client.post("/push/subscribe", json=sub)
    assert r.status_code == 200 and r.json()["phones"] == 1
    # The test cfg has no VAPID keys, so the test reports that clearly instead of failing silently.
    r = client.post("/notify/test", follow_redirects=False)
    assert r.headers["location"] == "/settings#phone"
    html = client.get("/settings").text
    assert (
        "aren&#39;t set up on the server yet" in html or "aren't set up on the server yet" in html
    )
    assert client.post("/push/unsubscribe", json={"endpoint": sub["endpoint"]}).json()["removed"]


def test_home_shows_delivery_failure(client, app, clock):
    from stretch import reminders
    from stretch.push import PushSender

    clock.when = clock.when.replace(hour=9, minute=5)
    with app.state.sessionmaker() as s:
        reminders.run_once(s, app.state.content, clock, PushSender({}), {})
    html = client.get("/").text
    assert "Reminder not delivered" in html and "09:00" in html


def test_successful_test_button_clears_home_banner(client, app, clock):
    from stretch import reminders
    from stretch.push import PushSender, generate_keys

    priv, pub = generate_keys()
    keys = {"vapid_private_key": priv, "vapid_public_key": pub, "vapid_subject": "mailto:a@x.io"}
    sent = []
    app.state.push = PushSender(keys, send=lambda **kw: sent.append(kw))
    clock.when = clock.when.replace(hour=9, minute=5)
    with app.state.sessionmaker() as s:  # no phone yet, so the 09:00 reminder fails
        reminders.run_once(s, app.state.content, clock, app.state.push, {})
    assert "Reminder not delivered" in client.get("/").text
    sub = {"endpoint": "https://push.example/phone", "keys": {"p256dh": "a", "auth": "b"}}
    client.post("/push/subscribe", json=sub)
    clock.advance(minutes=5)
    client.post("/notify/test", follow_redirects=False)
    assert len(sent) == 1
    assert "Reminder not delivered" not in client.get("/").text
    html = client.get("/settings").text
    assert "<b>Test</b> phone · sent" in html


def test_pwa_endpoints(client):
    m = client.get("/manifest.webmanifest").json()
    assert m["display"] == "standalone" and m["start_url"] == "/"
    sw = client.get("/sw.js")
    assert sw.headers["service-worker-allowed"] == "/"
    assert "__VERSION__" not in sw.text
    png = client.get("/icons/icon-192.png")
    assert png.content.startswith(b"\x89PNG") and png.headers["content-type"] == "image/png"
    assert client.get("/icons/icon-77.png").status_code == 404


def test_common_mistakes_always_shown(client):
    """No tap needed: the mistakes list is plain text on the exercise page and in the player."""
    page = client.get("/exercise/calf-wall-straight").text
    played = client.get("/play/single:calf-wall-straight", follow_redirects=True).text
    for html in (page, played):
        assert "<h3>Common mistakes</h3>" in html
        assert "Letting the back heel lift off the floor." in html
        assert '<details class="mistakes"' not in html


def test_rest_day_shown_on_home_and_calendar(client, clock):
    for sid in ("A1", "A2", "A3"):
        finish(client, sid)
    html = client.get("/").text
    assert "Rest day free this week" in html
    assert "The first day you miss each week" in html
    on_day(clock, 2)  # skip a day: it becomes this week's rest day
    html = client.get("/").text
    assert re.search(r'stat-num">1<', html)  # the streak carries on
    assert "Rest day used this week" in html
    assert 'class="dot rest"' in html
    cal = client.get("/calendar").text
    assert "rest day, streak kept" in cal and "Rest day (streak kept): 1" in cal
