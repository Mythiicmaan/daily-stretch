from fastapi.testclient import TestClient

from stretch.app import create_app


def test_health(cfg):
    client = TestClient(create_app(cfg))
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_first_run_creates_config_with_secret(cfg):
    text = cfg.paths.config.read_text(encoding="utf-8")
    assert 'session_secret = ""' not in text
    assert cfg.session_secret
