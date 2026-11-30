from fastapi.testclient import TestClient
from paper_splitter.main import create_app


def test_create_and_list(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    c = TestClient(create_app())
    r = c.post("/api/projects", json={"name": "期中复习"})
    assert r.status_code == 201
    pid = r.json()["id"]
    assert r.json()["name"] == "期中复习"
    assert r.json()["drag_with_answer"] == 1
    assert r.json()["answer_display_mode"] == "per_question"

    lst = c.get("/api/projects").json()
    assert any(p["id"] == pid for p in lst)


def test_get_404(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    c = TestClient(create_app())
    assert c.get("/api/projects/nonexistent").status_code == 404


def test_patch(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "原名"}).json()["id"]
    r = c.patch(f"/api/projects/{pid}", json={
        "name": "新名",
        "drag_with_answer": 0,
        "answer_display_mode": "append_end",
    })
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "新名"
    assert body["drag_with_answer"] == 0
    assert body["answer_display_mode"] == "append_end"


def test_delete(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "x"}).json()["id"]
    r = c.delete(f"/api/projects/{pid}")
    assert r.status_code == 204
    assert c.get(f"/api/projects/{pid}").status_code == 404
