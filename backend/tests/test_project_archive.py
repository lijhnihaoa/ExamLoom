"""组卷(project)归档端点测试。组卷删除无护栏,故不测 usage。"""
import pytest


def _create(client, name="组卷A"):
    r = client.post("/api/projects", json={"name": name})
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from paper_splitter.main import create_app
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    with TestClient(create_app()) as c:
        yield c


def test_create_has_archived_false(client):
    pid = _create(client)
    p = next(x for x in client.get("/api/projects").json() if x["id"] == pid)
    assert p["archived"] is False


def test_archive_then_listing_excludes_it(client):
    pid = _create(client)
    assert any(p["id"] == pid for p in client.get("/api/projects").json())
    r = client.patch(f"/api/projects/{pid}/archive", json={"archived": True})
    assert r.status_code == 200, r.text
    assert r.json()["archived"] is True
    assert all(p["id"] != pid for p in client.get("/api/projects").json())
    assert any(p["id"] == pid for p in client.get("/api/projects?archived=true").json())


def test_unarchive_restores_to_default_listing(client):
    pid = _create(client)
    client.patch(f"/api/projects/{pid}/archive", json={"archived": True})
    client.patch(f"/api/projects/{pid}/archive", json={"archived": False})
    assert any(p["id"] == pid for p in client.get("/api/projects").json())
    assert all(p["id"] != pid for p in client.get("/api/projects?archived=true").json())


def test_archive_nonexistent_returns_404(client):
    r = client.patch("/api/projects/nonexistent/archive", json={"archived": True})
    assert r.status_code == 404


def test_archive_does_not_block_delete(client):
    pid = _create(client)
    client.patch(f"/api/projects/{pid}/archive", json={"archived": True})
    assert client.delete(f"/api/projects/{pid}").status_code == 204
