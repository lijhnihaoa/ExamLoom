"""验证 Project.student_answer_lines 字段: 默认 8, PATCH 接受 1-30, 拒绝越界。"""
from fastapi.testclient import TestClient
from paper_splitter.db import Base, make_engine
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home


def _setup(monkeypatch, tmp_path):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    return TestClient(create_app())


def test_create_project_default_lines_8(tmp_path, monkeypatch):
    c = _setup(monkeypatch, tmp_path)
    r = c.post("/api/projects", json={"name": "p"})
    assert r.status_code == 201
    assert r.json()["student_answer_lines"] == 8


def test_patch_lines_accepts_in_range(tmp_path, monkeypatch):
    c = _setup(monkeypatch, tmp_path)
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    for v in (1, 5, 30):
        r = c.patch(f"/api/projects/{pid}", json={"student_answer_lines": v})
        assert r.status_code == 200
        assert r.json()["student_answer_lines"] == v


def test_patch_lines_rejects_out_of_range(tmp_path, monkeypatch):
    c = _setup(monkeypatch, tmp_path)
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    for v in (0, -1, 31, 100):
        r = c.patch(f"/api/projects/{pid}", json={"student_answer_lines": v})
        assert r.status_code == 422  # Pydantic validation error


def test_patch_lines_other_fields_unaffected(tmp_path, monkeypatch):
    c = _setup(monkeypatch, tmp_path)
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    c.patch(f"/api/projects/{pid}", json={"student_answer_lines": 12})
    g = c.get(f"/api/projects/{pid}")
    assert g.json()["student_answer_lines"] == 12
    # 其他字段保持默认
    assert g.json()["name"] == "p"
    assert g.json()["drag_with_answer"] == 1
