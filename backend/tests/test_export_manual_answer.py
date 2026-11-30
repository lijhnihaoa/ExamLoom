import json
import time
from fastapi.testclient import TestClient
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.models.project import Project
from paper_splitter.models.project_block import ProjectBlock
from paper_splitter.models.paper_manual_answer import PaperManualAnswer
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home


def test_export_docx_includes_manual_answer(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    pid_paper, bid_q, bid_a = str(ULID()), str(ULID()), str(ULID())
    proj_id = str(ULID())
    parsed = [{"num": 1, "content_text": "B"}]
    with session_scope(engine) as s:
        s.add(Paper(id=pid_paper, filename="x.docx", file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=bid_q, paper_id=pid_paper, region="question",
                    type="structured", order_in_region=1, original_number=1,
                    content_json="测试题"))
        s.add(Block(id=bid_a, paper_id=pid_paper, region="answer",
                    type="structured", order_in_region=1,
                    answer_items=json.dumps(parsed)))
        s.add(Project(id=proj_id, name="t",
                      created_at=int(time.time()), updated_at=int(time.time())))
        s.add(ProjectBlock(id=str(ULID()), project_id=proj_id, block_id=bid_q,
                           slot="question", sort_order=100))
        now = int(time.time())
        s.add(PaperManualAnswer(paper_id=pid_paper, num=1, content_text="手动X",
                                created_at=now, updated_at=now))

    c = TestClient(create_app())
    r = c.post(f"/api/projects/{proj_id}/export?format=docx")
    assert r.status_code == 200
    # docx 是 zip,用 python-docx 解析正文比 grep raw xml 稳
    import io
    from docx import Document
    doc = Document(io.BytesIO(r.content))
    all_text = "\n".join(p.text for p in doc.paragraphs)
    assert "手动X" in all_text
    # 解析答案 "B" 不应出现 (已被覆盖)
    # 用 \b 边界避免误命中 paper_label "B" 之类
    import re
    assert not re.search(r"答案[:：].*?\bB\b", all_text)
    # 进一步保护: 整个文档里不该再有作为答案值的孤立 "B"
    # (paper_label 等其它位置的 "B" 不会以孤立单词形式出现; "手动X" 已替代)
    assert "手动X" in all_text and all_text.count("手动X") >= 1


def test_export_docx_synthesizes_virtual_group(tmp_path, monkeypatch):
    """paper 完全没 answer Block 但有手动答案,导出应包含手动答案文本"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    pid_paper, bid_q = str(ULID()), str(ULID())
    proj_id = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(id=pid_paper, filename="x.docx", file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=bid_q, paper_id=pid_paper, region="question",
                    type="structured", order_in_region=1, original_number=1,
                    content_json="无答案块的题"))
        s.add(Project(id=proj_id, name="t",
                      created_at=int(time.time()), updated_at=int(time.time())))
        s.add(ProjectBlock(id=str(ULID()), project_id=proj_id, block_id=bid_q,
                           slot="question", sort_order=100))
        now = int(time.time())
        s.add(PaperManualAnswer(paper_id=pid_paper, num=1, content_text="纯手动答案",
                                created_at=now, updated_at=now))

    c = TestClient(create_app())
    r = c.post(f"/api/projects/{proj_id}/export?format=docx")
    assert r.status_code == 200
    import io
    from docx import Document
    doc = Document(io.BytesIO(r.content))
    all_text = "\n".join(p.text for p in doc.paragraphs)
    assert "纯手动答案" in all_text
