import asyncio
import json
from pathlib import Path
from docx import Document
from sqlalchemy import select
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.parsers.pipeline import parse_and_store
from paper_splitter.services.paths import data_home, paper_dir


def test_pipeline_persists_answer_items(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)

    doc = Document()
    for i in range(1, 4):
        doc.add_paragraph(f"{i}. 题{i}")
    doc.add_paragraph("参考答案")
    doc.add_paragraph("一、选择题")
    tbl = doc.add_table(rows=2, cols=4)
    vals = [["题号", "1", "2", "3"], ["答案", "A", "B", "C"]]
    for r, row in enumerate(vals):
        for c, v in enumerate(row):
            tbl.rows[r].cells[c].text = v
    pid = "01ANSWERTEST00000000000000"
    src = paper_dir(pid) / "original.docx"
    src.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(src))

    with session_scope(engine) as s:
        s.add(Paper(id=pid, filename="t.docx", file_path=str(src),
                    file_type="docx", status="queued"))

    asyncio.run(parse_and_store(engine, pid, src))

    with session_scope(engine) as s:
        rows = s.execute(select(Block).where(Block.paper_id == pid)).scalars().all()
        groups = [r for r in rows if r.answer_items]
        assert len(groups) == 1
        items = json.loads(groups[0].answer_items)
        assert items == [
            {"num": 1, "content_text": "A"},
            {"num": 2, "content_text": "B"},
            {"num": 3, "content_text": "C"},
        ]
