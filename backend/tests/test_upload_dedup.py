import io
import time
from fastapi.testclient import TestClient
from sqlalchemy import select
from paper_splitter.main import create_app
from paper_splitter.db import make_engine
from paper_splitter.models.paper import Paper
from paper_splitter.services.paths import data_home, paper_dir


def _client(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    return TestClient(create_app())


def _engine():
    return make_engine(f"sqlite:///{data_home() / 'paper_splitter.db'}")


def test_upload_same_content_reuses_and_promotes(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    payload = b"PK\x03\x04same content " * 100
    files = {"file": ("x.docx", io.BytesIO(payload), "application/octet-stream")}

    r1 = client.post("/api/papers", files=files)
    assert r1.status_code == 201
    pid = r1.json()["id"]
    assert r1.json()["reused"] is False

    # 在 papers 表中手动把旧条目的 created_at 改小，便于验证置顶
    eng = _engine()
    with eng.begin() as c:
        c.exec_driver_sql("UPDATE papers SET created_at = 100 WHERE id = ?", (pid,))

    files2 = {"file": ("x.docx", io.BytesIO(payload), "application/octet-stream")}
    r2 = client.post("/api/papers", files=files2)
    assert r2.status_code == 200
    assert r2.json()["reused"] is True
    assert r2.json()["id"] == pid

    # DB 仍然只有一行（不含散题集虚拟卷）
    with eng.connect() as c:
        rows = c.exec_driver_sql(
            "SELECT id, created_at FROM papers WHERE id != 'scratchpad'"
        ).all()
    assert len(rows) == 1
    assert rows[0][0] == pid
    assert rows[0][1] > 100  # created_at 已被刷新


def test_upload_failed_old_is_replaced(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    payload = b"PK\x03\x04failed old " * 50

    r1 = client.post("/api/papers", files={"file": ("y.docx", io.BytesIO(payload), "application/octet-stream")})
    assert r1.status_code == 201
    old_pid = r1.json()["id"]

    # 把旧条目状态改成 failed
    eng = _engine()
    with eng.begin() as c:
        c.exec_driver_sql("UPDATE papers SET status = 'failed' WHERE id = ?", (old_pid,))

    # 此时旧目录还在
    assert paper_dir(old_pid).exists()

    r2 = client.post("/api/papers", files={"file": ("y.docx", io.BytesIO(payload), "application/octet-stream")})
    assert r2.status_code == 201
    assert r2.json()["reused"] is False
    new_pid = r2.json()["id"]
    assert new_pid != old_pid

    # 旧目录 + 旧行被清理
    assert not (data_home() / "papers" / old_pid).exists()
    with eng.connect() as c:
        rows = c.exec_driver_sql(
            "SELECT id, status FROM papers WHERE id != 'scratchpad'"
        ).all()
    assert len(rows) == 1
    assert rows[0][0] == new_pid
    assert rows[0][1] == "queued"


def test_upload_different_content_creates_new(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    r1 = client.post("/api/papers", files={"file": ("a.docx", io.BytesIO(b"AAA"), "application/octet-stream")})
    r2 = client.post("/api/papers", files={"file": ("b.docx", io.BytesIO(b"BBB"), "application/octet-stream")})
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()["reused"] is False
    assert r2.json()["reused"] is False
    assert r1.json()["id"] != r2.json()["id"]
    eng = _engine()
    with eng.connect() as c:
        rows = c.exec_driver_sql(
            "SELECT COUNT(*) FROM papers WHERE id != 'scratchpad'"
        ).all()
    assert rows[0][0] == 2


def test_upload_done_paper_reuse_does_not_clear_blocks(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    payload = b"done paper " * 200
    r1 = client.post("/api/papers", files={"file": ("z.docx", io.BytesIO(payload), "application/octet-stream")})
    pid = r1.json()["id"]

    # 模拟 done + 一个 block
    eng = _engine()
    with eng.begin() as c:
        c.exec_driver_sql("UPDATE papers SET status = 'done', progress = 100 WHERE id = ?", (pid,))
        c.exec_driver_sql(
            "INSERT INTO blocks (id, paper_id, region, type, order_in_region, editable, created_at) "
            "VALUES ('blk1', ?, 'question', 'structured', 0, 0, strftime('%s','now'))",
            (pid,),
        )

    # 复用上传
    r2 = client.post("/api/papers", files={"file": ("z.docx", io.BytesIO(payload), "application/octet-stream")})
    assert r2.json()["reused"] is True
    assert r2.json()["id"] == pid

    # blocks 仍在
    with eng.connect() as c:
        cnt = c.exec_driver_sql("SELECT COUNT(*) FROM blocks WHERE paper_id = ?", (pid,)).scalar()
    assert cnt == 1
