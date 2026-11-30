import os
from pathlib import Path

from fastapi.testclient import TestClient

from paper_splitter.main import create_app


def test_frontend_dist_env_override(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<h1>BUNDLED</h1>", encoding="utf-8")
    monkeypatch.setenv("PAPER_SPLITTER_FRONTEND_DIST", str(dist))
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))

    app = create_app()
    client = TestClient(app)
    resp = client.get("/")
    assert resp.status_code == 200
    assert "BUNDLED" in resp.text
