import io
import time
from pathlib import Path
from fastapi.testclient import TestClient

from paper_splitter.main import create_app

FIX = Path(__file__).parent / "fixtures" / "papers"


def test_upload_parse_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    c = TestClient(create_app())
    with c:  # 让 lifespan（startup/shutdown）生效，拉起 ParseQueue worker
        data = (FIX / "sample.docx").read_bytes()
        r = c.post(
            "/api/papers",
            files={"file": ("sample.docx", io.BytesIO(data), "application/octet-stream")},
        )
        assert r.status_code == 201
        pid = r.json()["id"]
        assert r.json()["status"] == "queued"

        # 轮询直到 done 或 failed
        final = None
        for _ in range(40):
            time.sleep(0.25)
            final = c.get(f"/api/papers/{pid}").json()["status"]
            if final in ("done", "failed"):
                break
        assert final == "done", f"status={final}"


def test_startup_recovers_splitting_paper_when_original_exists(tmp_path, monkeypatch):
    """重启自愈：原卷存在的 splitting 中间态试卷重新入队并完成至 done。"""
    import shutil
    from paper_splitter.db import Base, make_engine, session_scope
    from paper_splitter.models.paper import Paper

    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    pid = "01ORPHANRECOVER00000001"
    pdir = tmp_path / "papers" / pid
    pdir.mkdir(parents=True)
    dst = pdir / "original.docx"
    shutil.copy2(FIX / "sample.docx", dst)

    eng = make_engine(f"sqlite:///{tmp_path / 'paper_splitter.db'}")
    Base.metadata.create_all(eng)
    with session_scope(eng) as s:
        s.add(Paper(
            id=pid,
            filename="sample.docx",
            file_path=f"papers/{pid}/original.docx",
            file_type="docx",
            status="splitting",
            progress=30,
            content_hash="abc123recover",
        ))

    with TestClient(create_app()) as c:
        final = None
        for _ in range(40):
            time.sleep(0.25)
            final = c.get(f"/api/papers/{pid}").json()["status"]
            if final in ("done", "failed"):
                break
        assert final == "done", f"status={final}"


def test_startup_marks_missing_splitting_paper_failed_and_allows_reupload(tmp_path, monkeypatch):
    """重启自愈：原卷缺失的 splitting 试卷标记 failed，并允许同 Hash 重传重建。"""
    from paper_splitter.db import Base, make_engine, session_scope
    from paper_splitter.models.paper import Paper
    from paper_splitter.services.hashing import sha256_file

    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    pid = "01ORPHANMISSING00000001"
    data = (FIX / "sample.docx").read_bytes()
    tmp_src = tmp_path / "tmp_hash.docx"
    tmp_src.write_bytes(data)
    content_hash = sha256_file(tmp_src)
    tmp_src.unlink()

    eng = make_engine(f"sqlite:///{tmp_path / 'paper_splitter.db'}")
    Base.metadata.create_all(eng)
    with session_scope(eng) as s:
        s.add(Paper(
            id=pid,
            filename="missing.docx",
            file_path=f"papers/{pid}/original.docx",
            file_type="docx",
            status="splitting",
            progress=30,
            content_hash=content_hash,
        ))

    with TestClient(create_app()) as c:
        row = c.get(f"/api/papers/{pid}").json()
        assert row["status"] == "failed"
        assert "服务重启时原卷文件缺失" in (row["error_message"] or "")

        # 重传同 Hash 文件应重建任务
        r = c.post(
            "/api/papers",
            files={"file": ("sample.docx", io.BytesIO(data), "application/octet-stream")},
        )
        assert r.status_code == 201
        assert r.json()["reused"] is False
        assert r.json()["id"] != pid


def test_delete_paper_during_parse_cancels_and_leaves_no_orphan_dir(tmp_path, monkeypatch):
    """解析途中删卷：取消标记生效且磁盘 papers/{pid} 不残留孤儿目录。"""
    import threading
    from paper_splitter.parsers import pipeline

    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    started = threading.Event()
    proceed = threading.Event()
    orig_parse_word = pipeline.parse_word

    def slow_parse_word(path, out_dir=None):
        started.set()
        proceed.wait(timeout=5)
        if out_dir is not None:
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "late_orphan.png").write_bytes(b"orphan")
        return orig_parse_word(path, out_dir=out_dir)

    monkeypatch.setattr(pipeline, "parse_word", slow_parse_word)

    with TestClient(create_app()) as c:
        data = (FIX / "sample.docx").read_bytes()
        r = c.post(
            "/api/papers",
            files={"file": ("sample.docx", io.BytesIO(data), "application/octet-stream")},
        )
        assert r.status_code == 201
        pid = r.json()["id"]

        assert started.wait(timeout=5), "parse_word did not start"
        rd = c.delete(f"/api/papers/{pid}")
        assert rd.status_code == 204
        proceed.set()
        # 给后台线程收尾时间
        time.sleep(0.5)

    assert not (tmp_path / "papers" / pid).exists()


def test_pipeline_persists_stage_before_publishing_sse(tmp_path, monkeypatch):
    """SSE 广播时序：客户端收到 progress 事件立即查 DB 应已看到新状态。"""
    import asyncio
    from paper_splitter.db import Base, make_engine, session_scope
    from paper_splitter.models.paper import Paper
    from paper_splitter.parsers import pipeline
    from paper_splitter.services.progress import bus

    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    pid = "01SSEORDER000000000001"
    pdir = tmp_path / "papers" / pid
    pdir.mkdir(parents=True)
    src = pdir / "original.docx"
    src.write_bytes((FIX / "sample.docx").read_bytes())

    eng = make_engine(f"sqlite:///{tmp_path / 'paper_splitter.db'}")
    Base.metadata.create_all(eng)
    with session_scope(eng) as s:
        s.add(Paper(
            id=pid,
            filename="sample.docx",
            file_path=f"papers/{pid}/original.docx",
            file_type="docx",
            status="queued",
            progress=0,
        ))

    mismatches: list[tuple[str, str]] = []
    orig_publish = bus.publish

    async def checking_publish(paper_id, event):
        if paper_id == pid and event.get("stage"):
            with session_scope(eng) as s:
                row = s.get(Paper, pid)
                if row is None or row.status != event["stage"]:
                    mismatches.append((event["stage"], row.status if row else "missing"))
        await orig_publish(paper_id, event)

    monkeypatch.setattr(bus, "publish", checking_publish)
    asyncio.run(pipeline.parse_and_store(eng, pid, src))
    assert mismatches == [], f"DB state lagged behind SSE event: {mismatches}"


def test_startup_resumes_preview_ready_preserves_blocks_and_project_refs(tmp_path, monkeypatch):
    """重启恢复 preview_ready 试卷：绝不删既有 Block，保留 ProjectBlock 画布引用并收尾媒体状态。"""
    import shutil
    from paper_splitter.db import Base, make_engine, session_scope
    from paper_splitter.models.block import Block
    from paper_splitter.models.paper import Paper
    from paper_splitter.models.project import Project
    from paper_splitter.models.project_block import ProjectBlock

    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    pid = "01PREVIEWRESUME00000001"
    pdir = tmp_path / "papers" / pid
    pdir.mkdir(parents=True)
    shutil.copy2(FIX / "sample.docx", pdir / "original.docx")

    eng = make_engine(f"sqlite:///{tmp_path / 'paper_splitter.db'}")
    Base.metadata.create_all(eng)
    with session_scope(eng) as s:
        s.add(Paper(
            id=pid,
            filename="sample.docx",
            file_path=f"papers/{pid}/original.docx",
            file_type="docx",
            status="preview_ready",
            progress=88,
            content_hash="preview_resume_hash",
        ))
        s.add(Block(
            id="b_keep",
            paper_id=pid,
            region="question",
            type="structured",
            original_number=1,
            order_in_region=1,
            content_json="1. 已入库的题目",
            media_status="pending",
            missing_media_count=1,
            media_error="interrupted_before_finalize",
        ))
        proj = Project(id="proj_keep", name="我的组卷")
        s.add(proj)
        s.flush()
        s.add(ProjectBlock(
            id="pb_keep",
            project_id="proj_keep",
            block_id="b_keep",
            slot="question",
            sort_order=0,
        ))

    with TestClient(create_app()) as c:
        final = None
        for _ in range(40):
            time.sleep(0.1)
            final = c.get(f"/api/papers/{pid}").json()["status"]
            if final in ("done", "failed"):
                break
        assert final == "done", f"status={final}"

    with session_scope(eng) as s:
        paper = s.get(Paper, pid)
        assert paper is not None
        assert paper.status == "done"
        assert paper.progress == 100

        blocks = s.query(Block).filter_by(paper_id=pid).all()
        assert [b.id for b in blocks] == ["b_keep"]
        assert blocks[0].media_status == "ready"
        assert blocks[0].missing_media_count == 0
        assert blocks[0].media_error is None

        pb = s.get(ProjectBlock, "pb_keep")
        assert pb is not None
        assert pb.project_id == "proj_keep"
        assert pb.block_id == "b_keep"
