"""试卷归档 + 删除护栏 usage 计数。

设计：docs/design/local-storage.md
"""
from fastapi.testclient import TestClient
from ulid import ULID
from paper_splitter.db import make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.models.project import Project
from paper_splitter.models.project_block import ProjectBlock
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home


def _engine():
    return make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")


def _client(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    client = TestClient(create_app())  # create_all 建表
    return client


def _seed_paper(engine, pid, filename="x.docx", archived=0):
    with session_scope(engine) as s:
        s.add(Paper(id=pid, filename=filename, file_path="x",
                    file_type="docx", status="done", archived=archived))


def _seed_block(engine, bid, pid):
    with session_scope(engine) as s:
        s.add(Block(id=bid, paper_id=pid, region="question", type="structured",
                    order_in_region=1))


def _seed_project_block(engine, project_id, block_id, name="P"):
    with session_scope(engine) as s:
        if s.get(Project, project_id) is None:
            s.add(Project(id=project_id, name=name))
        s.flush()
        s.add(ProjectBlock(id=str(ULID()), project_id=project_id,
                           block_id=block_id, slot="question", sort_order=1))


# ── 归档 / 恢复 ──

def test_archive_excludes_from_default_list_includes_with_flag(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    eng = _engine()
    pid = str(ULID())
    _seed_paper(eng, pid)

    # 归档
    r = client.patch(f"/api/papers/{pid}/archive", json={"archived": True})
    assert r.status_code == 200
    assert r.json()["archived"] is True

    # 默认列表不含已归档
    ids = [p["id"] for p in client.get("/api/papers").json()]
    assert pid not in ids
    # ?archived=true 含
    ids_arch = [p["id"] for p in client.get("/api/papers", params={"archived": "true"}).json()]
    assert pid in ids_arch


def test_unarchive_restores_to_default_list(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    eng = _engine()
    pid = str(ULID())
    _seed_paper(eng, pid, archived=1)

    assert pid not in [p["id"] for p in client.get("/api/papers").json()]
    r = client.patch(f"/api/papers/{pid}/archive", json={"archived": False})
    assert r.status_code == 200
    assert r.json()["archived"] is False
    assert pid in [p["id"] for p in client.get("/api/papers").json()]


def test_archive_scratchpad_rejected(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    r = client.patch("/api/papers/scratchpad/archive", json={"archived": True})
    assert r.status_code == 400


def test_list_response_exposes_archived_field(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    eng = _engine()
    pid = str(ULID())
    _seed_paper(eng, pid)
    row = next(p for p in client.get("/api/papers").json() if p["id"] == pid)
    assert row["archived"] is False


# ── 删除护栏 usage 计数 ──

def test_usage_counts_distinct_projects_referencing_paper_blocks(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    eng = _engine()
    pid = str(ULID())
    _seed_paper(eng, pid)
    bid = str(ULID())
    _seed_block(eng, bid, pid)
    # 同一块被两个成品引用 + 其中一个引用两次 → 去重后 project_count=2
    _seed_project_block(eng, "proj-A", bid)
    _seed_project_block(eng, "proj-A", bid)  # 同项目再引用一次
    _seed_project_block(eng, "proj-B", bid)

    r = client.get(f"/api/papers/{pid}/usage")
    assert r.status_code == 200
    assert r.json()["project_count"] == 2


def test_usage_zero_when_unreferenced(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    eng = _engine()
    pid = str(ULID())
    _seed_paper(eng, pid)
    _seed_block(eng, str(ULID()), pid)
    assert client.get(f"/api/papers/{pid}/usage").json()["project_count"] == 0
