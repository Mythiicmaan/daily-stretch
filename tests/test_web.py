"""Pages, the player flow over HTTP, settings, and the PWA endpoints."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from stretch.app import create_app
from stretch.models import ExerciseFeedback, SessionLog


@pytest.fixture
def app(cfg, clock, content):
    return create_app(cfg, clock=clock, content=content)


@pytest.fixture
def client(app):
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        yield c


HX = {"HX-Request": "true"}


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


def test_unknown_things_404(client):
    assert client.get("/exercise/nope").status_code == 404
    assert client.get("/play/Z9", follow_redirects=False).status_code == 404
    assert client.get("/session/999").status_code == 404


def test_today_shows_strength_on_strength_day(client):
    html = client.get("/").text  # fixture clock is a Wednesday
    assert "Strength" in html and "Start next section: A1" in html


def test_library_lists_every_group(client, content):
    html = client.get("/library").text
    for label in content.muscle_groups.values():
        assert label.replace("&", "&amp;") in html


def test_guide_renders_sources_with_anchors(client):
    html = client.get("/guide").text
    assert 'id="warneke-2025"' in html
    assert "not medical advice" in html


def test_player_flow_and_streak(client, app):
    for sid in ("A1", "A2", "A3"):
        r = client.get(f"/play/{sid}", follow_redirects=False)
        assert r.status_code == 303
        log_id = session_id(r)
        page = client.get(f"/session/{log_id}")
        assert page.status_code == 200 and 'id="player"' in page.text
        for _ in range(60):
            r = client.post(f"/session/{log_id}/next", headers=HX)
            assert r.status_code == 200
            if "done</h1>" in r.text:
                break
        else:
            pytest.fail("section never finished")
    summary = client.get("/api/summary").json()
    assert summary["today"]["complete"] is True
    assert summary["streak"]["current"] == 1
    assert summary["today"]["sections"]["A1"] == "done"


def test_non_htmx_actions_redirect(client):
    log_id = session_id(client.get("/play/D", follow_redirects=False))
    r = client.post(f"/session/{log_id}/next", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/session/{log_id}"
    r = client.post(f"/session/{log_id}/back", follow_redirects=False)
    assert r.status_code == 303


def test_resume_after_leaving(client):
    log_id = session_id(client.get("/play/A2", follow_redirects=False))
    client.post(f"/session/{log_id}/next", headers=HX)
    client.post(f"/session/{log_id}/skip", headers=HX)
    again = session_id(client.get("/play/A2", follow_redirects=False))
    assert again == log_id
    assert "3/" in client.get(f"/session/{log_id}").text
    assert "2/" in client.get("/").text  # Today shows the half-done section's progress


def test_rating_records_feedback(client, app):
    log_id = session_id(client.get("/play/C", follow_redirects=False))
    html = ""
    for _ in range(40):
        html = client.get(f"/session/{log_id}").text
        if "How was that?" in html:
            break
        client.post(f"/session/{log_id}/next", headers=HX)
    assert "How was that?" in html
    r = client.post(f"/session/{log_id}/rate", data={"rating": "too_easy"}, headers=HX)
    assert r.status_code == 200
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
    r = client.get("/play/single:butterfly", follow_redirects=False)
    log_id = session_id(r)
    done = client.post(f"/session/{log_id}/next", headers=HX).text
    assert "Back to the exercise" in done
    assert "single:" not in client.get("/").text


def test_settings_save(client):
    form = {
        "strength_days": ["tue", "thu"],
        "units": "imperial",
        "notify_method": "email",
        "r0_time": "08:15",
        "r0_message": "Morning",
        "r0_sections": ["A1"],
        "r1_time": "99:99",
        "level_squat": "split-squat",
        "level_push": "not-on-ladder",
    }
    r = client.post("/settings", data=form, follow_redirects=False)
    assert r.status_code == 303
    html = client.get("/settings").text
    assert 'value="tue" checked' in html and 'value="mon" checked' not in html
    assert 'value="08:15"' in html and "99:99" not in html
    assert 'value="imperial" checked' in html
    assert re.search(r'<option value="split-squat"\s+selected', html)
    # Units apply to content: the ankle rocks distance shows in inches.
    assert "3–4 in" in client.get("/exercise/ankle-rocks").text


def test_level_from_exercise_page(client):
    client.post("/exercise/hip-thrust/level")
    assert "This is your current level." in client.get("/exercise/hip-thrust").text
    assert client.post("/exercise/butterfly/level").status_code == 400


def test_suggestion_accept(client, app, clock):
    from stretch import progression as pg

    with app.state.sessionmaker() as s:
        for _ in range(2):
            clock.advance(minutes=1)
            pg.record_feedback(s, clock, clock.today(), "bodyweight-squat", "squat", "too_easy")
        s.commit()
    assert "Ready to progress?" in client.get("/").text
    clock.advance(minutes=1)
    client.post("/suggestion/squat/accept")
    assert "Ready to progress?" not in client.get("/").text
    with app.state.sessionmaker() as s:
        assert pg.current_levels(s, app.state.content)["squat"] == "split-squat"


def test_pwa_endpoints(client):
    m = client.get("/manifest.webmanifest").json()
    assert m["display"] == "standalone" and m["start_url"] == "/"
    sw = client.get("/sw.js")
    assert sw.headers["service-worker-allowed"] == "/"
    assert "__VERSION__" not in sw.text
    png = client.get("/icons/icon-192.png")
    assert png.content.startswith(b"\x89PNG") and png.headers["content-type"] == "image/png"
    assert client.get("/icons/icon-77.png").status_code == 404
