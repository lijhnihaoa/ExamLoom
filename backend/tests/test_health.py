import tomllib
from pathlib import Path

from fastapi.testclient import TestClient
from paper_splitter.main import create_app


def test_health_returns_ok(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    client = TestClient(create_app())
    r = client.get("/api/health")
    assert r.status_code == 200
    with (Path(__file__).resolve().parents[1] / "pyproject.toml").open("rb") as f:
        version = tomllib.load(f)["project"]["version"]
    assert r.json() == {"status": "ok", "version": version}
