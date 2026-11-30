"""端到端：导出 docx / PDF HTML 中题号后含来源括号。"""
import json
from io import BytesIO

import pytest
from docx import Document
from fastapi.testclient import TestClient
from ulid import ULID

from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.main import create_app
from paper_splitter.models.block import Block
from paper_splitter.models.paper import Paper
from paper_splitter.services.paths import data_home


def _seed(monkeypatch, tmp_path) -> tuple[str, str, str]:
    """造一份 paper（filename → label='src'）+ 1 个 question (original_number=25) + 配对 answer。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    paper_id = str(ULID())
    qid = str(ULID())
    aid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(id=paper_id, filename="src.docx", file_path="src.docx",
                    file_type="docx", status="done"))
        s.add(Block(id=qid, paper_id=paper_id, region="question",
                    type="structured", order_in_region=1,
                    original_number=25,
                    content_json="求 f(x) = x² + 2x 的最小值"))
        s.add(Block(id=aid, paper_id=paper_id, region="answer",
                    type="structured", order_in_region=1,
                    original_number=25,
                    content_json="最小值为 -1"))
    with session_scope(engine) as s:
        s.get(Block, qid).paired_block_id = aid
        s.get(Block, aid).paired_block_id = qid
    return paper_id, qid, aid


def test_export_docx_question_has_source_label(tmp_path, monkeypatch):
    _, qid, _ = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "卷"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid, "drag_with_answer": True})

    r = c.post(f"/api/projects/{pid}/export?format=docx")
    assert r.status_code == 200
    text = "\n".join(p.text for p in Document(BytesIO(r.content)).paragraphs)
    # 题号 + 来源括号；答号 + 同来源
    assert "1.（src,25）" in text
    assert "答 1.（src,25）" in text


def test_export_docx_no_project_name_heading(tmp_path, monkeypatch):
    """导出 docx 不应在第一行出现 project name（用户拒绝标题）。"""
    _, qid, _ = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "我的卷"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid})

    r = c.post(f"/api/projects/{pid}/export?format=docx")
    assert r.status_code == 200
    text = "\n".join(p.text for p in Document(BytesIO(r.content)).paragraphs)
    assert "我的卷" not in text


def test_export_docx_source_label_matches_canvas_comma_format(tmp_path, monkeypatch):
    """导出来源标签与组卷区完全一致:逗号分段(含考试类型)+题号。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    paper_id = str(ULID())
    qid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(id=paper_id, filename="2025北京高考真题数学（教师版）.docx",
                    file_path="x.docx", file_type="docx", status="done"))
        s.add(Block(id=qid, paper_id=paper_id, region="question",
                    type="structured", order_in_region=1, original_number=1,
                    content_json="题干"))
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "卷"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid})

    r = c.post(f"/api/projects/{pid}/export?format=docx")
    assert r.status_code == 200
    text = "\n".join(p.text for p in Document(BytesIO(r.content)).paragraphs)
    assert "1.（2025,高考真题,1）" in text


def test_pdf_html_no_project_name_heading():
    """PDF body 不应输出 <h1 class=\"title\">project.name</h1>（HTML head <title> 元数据保留）。"""
    from paper_splitter.exporters.pdf import _render_html
    project = {"name": "我的卷", "answer_display_mode": "per_question"}
    html = _render_html(project, [], effective_mode="per_question", answer_groups=[])
    assert '<h1 class="title">' not in html
    body = html.split("<body>", 1)[1].split("</body>", 1)[0]
    assert "我的卷" not in body


def test_export_docx_append_end_answer_section_has_source_label(tmp_path, monkeypatch):
    """append_end 模式下,'参考答案' 段里的答案块也要带来源括号。"""
    _, qid, _ = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "卷"}).json()["id"]
    c.patch(f"/api/projects/{pid}", json={"answer_display_mode": "append_end"})
    c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid, "drag_with_answer": True})

    r = c.post(f"/api/projects/{pid}/export?format=docx")
    assert r.status_code == 200
    text = "\n".join(p.text for p in Document(BytesIO(r.content)).paragraphs)
    assert "1.（src,25）" in text       # 题
    assert "答 1.（src,25）" in text    # 参考答案区里的答号


def test_pdf_html_includes_source_label_for_both_slots(tmp_path, monkeypatch):
    """直接调 _render_html，验证 question 和 answer 都有 src label。
    不走 weasyprint（系统库可能缺失）。"""
    from paper_splitter.exporters.pdf import _render_html

    project = {"name": "卷", "answer_display_mode": "per_question"}
    rows = [
        {
            "id": "q1", "slot": "question", "sort_order": 1, "display_number": 1,
            "block": {
                "type": "structured", "content_text": "题干",
                "image_path": "", "paper_id": "p1",
                "paper_filename": "src.docx", "paper_label": "src",
                "original_number": 25, "num_label": "25", "source_label": "src,25",
                "formulas": None, "tables": None,
            },
        },
        {
            "id": "a1", "slot": "answer", "sort_order": 2, "display_number": 1,
            "block": {
                "type": "structured", "content_text": "答内容",
                "image_path": "", "paper_id": "p1",
                "paper_filename": "src.docx", "paper_label": "src",
                "original_number": 25, "num_label": "25", "source_label": "src,25",
                "formulas": None, "tables": None,
            },
        },
    ]
    html = _render_html(project, rows, effective_mode="per_question", answer_groups=[])

    # question 与 answer 各带一份来源括号 → 至少出现 2 次
    assert html.count("（src,25）") >= 2
    # 旧格式 [src #25] 不应再出现
    assert "[src.docx" not in html
    assert " #25]" not in html
