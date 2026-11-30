import asyncio
import json
from pathlib import Path

from ulid import ULID

from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.block import Block
from paper_splitter.models.paper import Paper

FIX = Path(__file__).parent / "fixtures" / "papers"


def test_collect_first_batch_wmfs_picks_only_ole_image_wmfs():
    from paper_splitter.parsers.pipeline import _collect_first_batch_wmfs

    def pb(region, type_, formulas):
        return type("PB", (), {"region": region, "type": type_, "formulas": formulas})()

    blocks = [
        pb("question", "section_header",
           [{"kind": "ole", "media": [{"role": "image", "path": "/x/a.wmf"}]}]),
        pb("question", "structured",
           [{"kind": "ole", "media": [{"role": "image", "path": "/x/b.wmf"}]}]),
        pb("question", "structured",
           [{"kind": "omml", "mathml": "<math/>"}]),
        pb("question", "structured",
           [{"kind": "inline_img", "preview_png_path": "/x/i.png"},
            {"kind": "ole", "media": [{"role": "image", "path": "/x/c.wmf"}]}]),
    ]

    wmfs = _collect_first_batch_wmfs(blocks, limit=8)
    assert wmfs == [Path("/x/b.wmf"), Path("/x/c.wmf")]


def test_pipeline_publishes_structure_preview_media_done(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{tmp_path / 't.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(
            id=pid,
            filename="sample.docx",
            file_path=str(FIX / "sample.docx"),
            file_type="docx",
            status="queued",
        ))

    from paper_splitter.parsers.pipeline import parse_and_store
    from paper_splitter.services.progress import bus

    async def run():
        q = bus.subscribe(pid)
        try:
            await parse_and_store(engine, pid, FIX / "sample.docx")
            events = []
            while not q.empty():
                events.append((await q.get())["event"])
            return events
        finally:
            bus.unsubscribe(pid, q)

    events = asyncio.run(run())
    assert "structure_ready" in events
    assert "preview_ready" in events
    assert "media_ready" in events
    assert "done" in events
    assert events.index("structure_ready") < events.index("preview_ready")
    assert events.index("preview_ready") < events.index("media_ready")
    assert events.index("media_ready") < events.index("done")

    with session_scope(engine) as s:
        p = s.get(Paper, pid)
        assert p.status == "done"
        assert s.query(Block).filter_by(paper_id=pid).count() > 0


def test_first_batch_failure_marks_failed_and_emits_partial_ready(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{tmp_path / 't.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID())
    wmf = tmp_path / "papers" / pid / "formulas" / "f.wmf"
    wmf.parent.mkdir(parents=True)
    wmf.write_bytes(b"wmf")

    from paper_splitter.parsers.word import ParsedBlock
    parsed = [
        ParsedBlock(
            region="question",
            type="structured",
            original_number=1,
            order_in_region=1,
            content_text="1. test ⟦F1⟧",
            formulas=[{"kind": "ole", "media": [{"role": "image", "path": str(wmf)}]}],
        )
    ]

    with session_scope(engine) as s:
        s.add(Paper(
            id=pid,
            filename="ole.docx",
            file_path="ole.docx",
            file_type="docx",
            status="queued",
        ))

    def fake_sniff(_src):
        return "docx"

    def fake_parse_word(_src, out_dir=None):
        return parsed

    def boom(*a, **kw):
        raise RuntimeError("soffice exploded")

    monkeypatch.setattr("paper_splitter.parsers.pipeline.sniff", fake_sniff)
    monkeypatch.setattr("paper_splitter.parsers.pipeline.parse_word", fake_parse_word)
    monkeypatch.setattr("paper_splitter.parsers.pipeline.ensure_previews_for_wmfs", boom)
    # rest 批次也置空:否则它会对 fixture 里的假 wmf 真跑 soffice 生成 preview png,
    # 把首批失败状态覆盖成 ready(本用例只验证首批失败的标记,不依赖 soffice 行为)。
    monkeypatch.setattr(
        "paper_splitter.parsers.pipeline.ensure_previews_for_paper",
        lambda *a, **kw: None,
    )

    from paper_splitter.parsers.pipeline import parse_and_store
    from paper_splitter.services.progress import bus

    async def run():
        q = bus.subscribe(pid)
        try:
            await parse_and_store(engine, pid, tmp_path / "ole.docx")
            events = []
            while not q.empty():
                events.append(await q.get())
            return events
        finally:
            bus.unsubscribe(pid, q)

    events = asyncio.run(run())
    preview = [e for e in events if e["event"] == "preview_ready"]
    assert preview, "expected preview_ready event"
    assert preview[0]["stage"] == "partial_ready"
    assert preview[0].get("warning") is not None

    with session_scope(engine) as s:
        blocks = s.query(Block).filter_by(paper_id=pid).all()
        assert len(blocks) == 1
        assert blocks[0].media_status == "failed"
        assert blocks[0].media_error == "first_batch_soffice_failed"


def test_recompute_preserves_failed_until_preview_exists(tmp_path):
    from paper_splitter.parsers.pipeline import _recompute_media_status

    engine = make_engine(f"sqlite:///{tmp_path / 't.db'}")
    Base.metadata.create_all(engine)
    wmf = tmp_path / "f.wmf"
    wmf.write_bytes(b"wmf")
    with session_scope(engine) as s:
        s.add(Paper(
            id="p1",
            filename="a.docx",
            file_path="a.docx",
            file_type="docx",
            status="partial_ready",
        ))
        s.add(Block(
            id="b1",
            paper_id="p1",
            region="question",
            type="structured",
            order_in_region=1,
            formulas=json.dumps([{"kind": "ole", "media": [{"role": "image", "path": str(wmf)}]}]),
            media_status="failed",
            media_error="first_batch_soffice_failed",
        ))

    _recompute_media_status(engine, "p1", limit=None)

    with session_scope(engine) as s:
        b = s.get(Block, "b1")
        assert b.media_status == "failed"
        assert b.media_error == "first_batch_soffice_failed"

    (tmp_path / "preview").mkdir()
    (tmp_path / "preview" / "f.png").write_bytes(b"png")

    _recompute_media_status(engine, "p1", limit=None)

    with session_scope(engine) as s:
        b = s.get(Block, "b1")
        assert b.media_status == "ready"
        assert b.media_error is None


def test_structure_ready_carries_displayable_flag(tmp_path, monkeypatch):
    """structure_ready event data 含 displayable=True (sample.docx 无 image 缺失)。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{tmp_path / 't.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(id=pid, filename="sample.docx", file_path=str(FIX / "sample.docx"),
                    file_type="docx", status="queued"))

    from paper_splitter.parsers.pipeline import parse_and_store
    from paper_splitter.services.progress import bus

    async def run():
        q = bus.subscribe(pid)
        try:
            await parse_and_store(engine, pid, FIX / "sample.docx")
            events = []
            while not q.empty():
                events.append(await q.get())
            return events
        finally:
            bus.unsubscribe(pid, q)

    events = asyncio.run(run())
    struct = next(e for e in events if e["event"] == "structure_ready")
    assert struct.get("displayable") is True

    preview = next((e for e in events if e["event"] == "preview_ready"), None)
    if preview is not None:
        ids = preview.get("ready_block_ids")
        assert isinstance(ids, list)
        assert all(isinstance(b, str) for b in ids)


def test_recompute_can_mark_remaining_partial_as_failed_after_final_media(tmp_path):
    from paper_splitter.parsers.pipeline import _recompute_media_status

    engine = make_engine(f"sqlite:///{tmp_path / 't.db'}")
    Base.metadata.create_all(engine)
    wmf = tmp_path / "f.wmf"
    wmf.write_bytes(b"wmf")
    with session_scope(engine) as s:
        s.add(Paper(
            id="p1",
            filename="a.docx",
            file_path="a.docx",
            file_type="docx",
            status="media_ready",
        ))
        s.add(Block(
            id="b1",
            paper_id="p1",
            region="question",
            type="structured",
            order_in_region=1,
            formulas=json.dumps([{"kind": "ole", "media": [{"role": "image", "path": str(wmf)}]}]),
            media_status="partial",
            missing_media_count=1,
        ))

    _recompute_media_status(
        engine,
        "p1",
        limit=None,
        mark_remaining_partial_failed=True,
        failed_error="media_preview_missing_after_convert",
    )

    with session_scope(engine) as s:
        b = s.get(Block, "b1")
        assert b.media_status == "failed"
        assert b.media_error == "media_preview_missing_after_convert"
