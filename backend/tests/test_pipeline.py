from pathlib import Path
import asyncio
import json
from sqlalchemy import select
from ulid import ULID
from docx import Document
from docx.shared import Inches

from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.parsers.pipeline import parse_and_store

FIX = Path(__file__).parent / "fixtures" / "papers"


def test_pipeline_word(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{tmp_path/'t.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(
            id=pid, filename="sample.docx",
            file_path=str(FIX / "sample.docx"),
            file_type="docx", status="queued",
        ))
    asyncio.run(parse_and_store(engine, pid, FIX / "sample.docx"))
    with session_scope(engine) as s:
        p = s.get(Paper, pid)
        assert p.status == "done"
        assert p.progress == 100
        blocks = s.execute(select(Block).where(Block.paper_id == pid)).scalars().all()
        assert len(blocks) == 8   # 2 section_header + 3 题 + 3 答
        qs = [b for b in blocks if b.region == "question" and b.type == "structured"]
        ans = [b for b in blocks if b.region == "answer"]
        assert len(qs) == 3 and len(ans) == 3


def test_pipeline_persists_paired_block_id(tmp_path, monkeypatch):
    """pipeline 入库后,解答题题号同号的 question/answer 应该互相 paired_block_id。
    回归 #19: 修复前 paired_block_id 永远为 NULL,解答题拖到组卷区不带答案。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{tmp_path/'t.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(
            id=pid, filename="sample.docx",
            file_path=str(FIX / "sample.docx"),
            file_type="docx", status="queued",
        ))
    asyncio.run(parse_and_store(engine, pid, FIX / "sample.docx"))
    with session_scope(engine) as s:
        blocks = s.execute(select(Block).where(Block.paper_id == pid)).scalars().all()
        # 仅取 structured 块，排除 section_header（original_number=None 会造成 None key 冲突）
        qs = {b.original_number: b for b in blocks
              if b.region == "question" and b.type == "structured"}
        ans = {b.original_number: b for b in blocks if b.region == "answer"}
        for num, q in qs.items():
            a = ans.get(num)
            assert a is not None, f"题{num}没有对应答案块"
            assert q.paired_block_id == a.id, f"题{num} question.paired_block_id 未设"
            assert a.paired_block_id == q.id, f"题{num} answer.paired_block_id 未设"


def test_pipeline_persists_image_meta(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    img = tmp_path / "fig.png"
    from PIL import Image
    Image.new("RGB", (360, 280), "white").save(img, "PNG")
    docx = tmp_path / "paper.docx"
    doc = Document()
    p = doc.add_paragraph("1. 如图所示，求面积。")
    p.add_run().add_picture(str(img), width=Inches(1))
    doc.add_paragraph("2. 第二题。")
    doc.add_paragraph("3. 第三题。")
    doc.save(docx)
    engine = make_engine(f"sqlite:///{tmp_path/'t.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(
            id=pid, filename="paper.docx", file_path=str(docx),
            file_type="docx", status="queued",
        ))

    asyncio.run(parse_and_store(engine, pid, docx))

    with session_scope(engine) as s:
        q1 = s.execute(
            select(Block).where(Block.paper_id == pid, Block.original_number == 1)
        ).scalar_one()
        meta = json.loads(q1.image_meta)
        assert meta[0]["source_width_in"] == 1.0
        assert meta[0]["display_width_pct"] == 24
        assert meta[0]["display_width_in"] == 1.51


def test_pipeline_failure_marks_failed(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{tmp_path/'t.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(
            id=pid, filename="nope.xyz",
            file_path="nope.xyz",
            file_type="docx", status="queued",
        ))
    asyncio.run(parse_and_store(engine, pid, tmp_path / "nope.xyz"))
    with session_scope(engine) as s:
        p = s.get(Paper, pid)
        assert p.status == "failed"
        assert p.error_message
