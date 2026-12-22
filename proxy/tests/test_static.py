from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app

from helpers import make_settings


def test_proxy_serves_built_taskpane_and_keeps_api_routes(tmp_path) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "taskpane.html").write_text("<!doctype html><title>Word AI Assist</title>", encoding="utf-8")
    (dist / "assets" / "taskpane.js").write_text("console.log('pane');", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("must not be served", encoding="utf-8")

    app = create_app(make_settings(), addin_dist_dir=dist)
    with TestClient(app) as client:
        page = client.get("/taskpane.html")
        assert page.status_code == 200
        assert "Word AI Assist" in page.text

        root = client.get("/", follow_redirects=False)
        assert root.status_code in {302, 307}
        assert root.headers["location"] == "/taskpane.html"

        asset = client.get("/assets/taskpane.js")
        assert asset.status_code == 200
        assert "console.log('pane')" in asset.text

        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        traversal = client.get("/%2e%2e/secret.txt")
        assert traversal.status_code in {400, 404}
        assert "must not be served" not in traversal.text


def test_missing_taskpane_bundle_returns_helpful_503(tmp_path) -> None:
    app = create_app(make_settings(), addin_dist_dir=tmp_path / "missing-dist")
    with TestClient(app) as client:
        response = client.get("/taskpane.html")
        root = client.get("/")
        health = client.get("/health")

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "taskpane_not_built"
    assert "npm run build" in response.json()["detail"]["message"]
    assert root.status_code == 503
    assert health.status_code == 200
