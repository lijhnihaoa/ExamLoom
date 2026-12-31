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


def test_upload_archived_paper_auto_restores_visible(tmp_path, monkeypatch):
    """已归档试卷重传同 Hash 时自动恢复为未归档，活跃列表可见。"""
    client = _client(tmp_path, monkeypatch)
    payload = b"PK\x03\x04archived paper " * 80

    r1 = client.post(
        "/api/papers",
        files={"file": ("arch.docx", io.BytesIO(payload), "application/octet-stream")},
    )
    assert r1.status_code == 201
    pid = r1.json()["id"]

    # 归档该试卷并确认活跃列表不可见
    ra = client.patch(f"/api/papers/{pid}/archive", json={"archived": True})
    assert ra.status_code == 200
    assert ra.json()["archived"] is True
    active_before = [p["id"] for p in client.get("/api/papers").json()]
    assert pid not in active_before

    # 重传同内容 docx
    r2 = client.post(
        "/api/papers",
        files={"file": ("arch.docx", io.BytesIO(payload), "application/octet-stream")},
    )
    assert r2.status_code == 200
    assert r2.json()["reused"] is True
    assert r2.json()["id"] == pid
    assert r2.json()["archived"] is False

    # 活跃列表能查到该试卷
    active_after = [p["id"] for p in client.get("/api/papers").json()]
    assert pid in active_after


def test_upload_concurrent_same_content_enqueues_once(tmp_path, monkeypatch):
    """并发上传同内容文件时，仅创建一行且仅入队一次。"""
    import asyncio
    import threading
    from concurrent.futures import ThreadPoolExecutor

    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    app = create_app()
    enqueued: list[str] = []
    eq_lock = threading.Lock()

    async def fake_enqueue(pid, path):
        await asyncio.sleep(0.02)
        with eq_lock:
            enqueued.append(pid)

    monkeypatch.setattr(app.state.parse_queue, "enqueue", fake_enqueue)
    payload = b"PK\x03\x04concurrent same " * 120
    barrier = threading.Barrier(2, timeout=5)

    def do_upload(_idx: int):
        c = TestClient(app)
        barrier.wait()
        return c.post(
            "/api/papers",
            files={"file": ("dup.docx", io.BytesIO(payload), "application/octet-stream")},
        )

    with ThreadPoolExecutor(max_workers=2) as ex:
        responses = list(ex.map(do_upload, range(2)))

    codes = sorted(r.status_code for r in responses)
    assert codes == [200, 201]
    assert sorted(r.json()["reused"] for r in responses) == [False, True]
    assert len(enqueued) == 1


def test_upload_exceeding_max_file_mb_returns_413_and_cleans_up(tmp_path, monkeypatch):
    """上传超过 max_file_mb 限额返回 HTTP 413 且不残留垃圾文件。"""
    from paper_splitter import config as cfg_mod
    from paper_splitter.config import Config, ParserCfg

    monkeypatch.setattr(
        cfg_mod,
        "load_config",
        lambda path=None: Config(parser=ParserCfg(max_file_mb=1)),
    )
    client = _client(tmp_path, monkeypatch)
    oversized = b"A" * (1024 * 1024 + 1024)
    r = client.post(
        "/api/papers",
        files={"file": ("big.docx", io.BytesIO(oversized), "application/octet-stream")},
    )
    assert r.status_code == 413
    papers_root = tmp_path / "papers"
    assert not papers_root.exists() or not any(papers_root.iterdir())


def test_paste_preview_enforces_max_file_mb_and_uses_thread(tmp_path, monkeypatch):
    """粘贴预览接口校验单文件/总图片体积上限(413)，且在工作线程调用 process_paste。"""
    import threading
    from paper_splitter import config as cfg_mod
    from paper_splitter.config import Config, ParserCfg
    from paper_splitter.routers import paste as paste_router
    from paper_splitter.services.paste_pipeline import PasteResult

    monkeypatch.setattr(
        cfg_mod,
        "load_config",
        lambda path=None: Config(parser=ParserCfg(max_file_mb=1)),
    )
    client = _client(tmp_path, monkeypatch)

    # 总图片超限
    half_plus = b"x" * (600 * 1024)
    r_imgs = client.post(
        "/api/papers/scratchpad/paste/preview",
        data={"mode": "paste"},
        files=[
            ("images", ("a.png", io.BytesIO(half_plus), "image/png")),
            ("images", ("b.png", io.BytesIO(half_plus), "image/png")),
        ],
    )
    assert r_imgs.status_code == 413

    # docx 文件超限
    big_docx = b"y" * (1024 * 1024 + 512)
    r_doc = client.post(
        "/api/papers/scratchpad/paste/preview",
        data={"mode": "docx_upload"},
        files={"file": ("big.docx", io.BytesIO(big_docx), "application/octet-stream")},
    )
    assert r_doc.status_code == 413

    # 正常请求必须在非事件循环线程调用 process_paste
    seen_threads: list[int] = []

    def fake_process(inp):
        seen_threads.append(threading.get_ident())
        return PasteResult(preview_id="01TEST", blocks=[], multi_detected=False, failed=False)

    monkeypatch.setattr(paste_router, "process_paste", fake_process)
    main_tid = threading.get_ident()
    r_ok = client.post(
        "/api/papers/scratchpad/paste/preview",
        data={"mode": "paste", "text": "1. 测试题目内容足够长"},
    )
    assert r_ok.status_code == 200
    assert len(seen_threads) == 1
    assert seen_threads[0] != main_tid
