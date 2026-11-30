import json
from io import BytesIO
from docx import Document
from fastapi.testclient import TestClient
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home


def _setup(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)

    pid_paper = str(ULID()); q1 = str(ULID()); q2 = str(ULID()); ag = str(ULID())
    ag_items = [{"num": 1, "content_text": "A"}, {"num": 2, "content_text": "C"}]
    with session_scope(engine) as s:
        s.add(Paper(id=pid_paper, filename="x.docx", file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=q1, paper_id=pid_paper, region="question",
                    type="structured", original_number=1, order_in_region=1,
                    content_json="题 1 正文"))
        s.add(Block(id=q2, paper_id=pid_paper, region="question",
                    type="structured", original_number=2, order_in_region=2,
                    content_json="题 2 正文"))
        s.add(Block(id=ag, paper_id=pid_paper, region="answer",
                    type="structured", order_in_region=1,
                    content_json="⟦T1⟧",
                    answer_items=json.dumps(ag_items)))
    c = TestClient(create_app())
    pid_proj = c.post("/api/projects", json={"name": "T"}).json()["id"]
    c.post(f"/api/projects/{pid_proj}/blocks", json={"block_id": q1})
    c.post(f"/api/projects/{pid_proj}/blocks", json={"block_id": q2})
    return c, pid_proj


def _paragraphs(body: bytes) -> list[str]:
    doc = Document(BytesIO(body))
    return [p.text for p in doc.paragraphs]


def test_per_question_mode_writes_answer_line(tmp_path, monkeypatch):
    c, pid_proj = _setup(tmp_path, monkeypatch)
    r = c.post(f"/api/projects/{pid_proj}/export?format=docx")
    assert r.status_code == 200
    paras = _paragraphs(r.content)
    assert any("答案：A" in p for p in paras), paras
    assert any("答案：C" in p for p in paras), paras


def test_hide_answers_true_strips_answer_lines(tmp_path, monkeypatch):
    c, pid_proj = _setup(tmp_path, monkeypatch)
    r = c.post(f"/api/projects/{pid_proj}/export?format=docx&hide_answers=true")
    paras = _paragraphs(r.content)
    assert all("答案：" not in p for p in paras), paras


def test_append_end_writes_summary(tmp_path, monkeypatch):
    c, pid_proj = _setup(tmp_path, monkeypatch)
    c.patch(f"/api/projects/{pid_proj}", json={"answer_display_mode": "append_end"})
    r = c.post(f"/api/projects/{pid_proj}/export?format=docx")
    paras = _paragraphs(r.content)
    joined = "\n".join(paras)
    assert "1. A" in joined and "2. C" in joined, joined


def test_hidden_mode_no_answers(tmp_path, monkeypatch):
    c, pid_proj = _setup(tmp_path, monkeypatch)
    c.patch(f"/api/projects/{pid_proj}", json={"answer_display_mode": "hidden"})
    r = c.post(f"/api/projects/{pid_proj}/export?format=docx")
    paras = _paragraphs(r.content)
    assert all("答案：" not in p for p in paras)
    assert all("1. A" not in p for p in paras)


def test_pdf_per_question_includes_answer_html(tmp_path, monkeypatch):
    """粗测:强制跑 jinja 渲染 HTML,不走 weasyprint,直接验证 HTML 输出含答案。"""
    from paper_splitter.exporters.pdf import _render_html
    rows = [
        {"id": "p1", "slot": "question", "sort_order": 100, "display_number": 1,
         "block": {"type": "structured", "paper_id": "P1",
                   "content_text": "题 1", "image_path": None,
                   "paper_filename": "t.docx", "original_number": 1}},
    ]
    answer_groups = [{"paper_id": "P1",
                      "answer_items": [{"num": 1, "content_text": "A"}]}]
    project = {"name": "T", "answer_display_mode": "per_question"}
    html = _render_html(project, rows, effective_mode="per_question",
                        answer_groups=answer_groups)
    assert "答案：" in html
    assert ">A<" in html or "A</" in html


def test_pdf_hidden_strips_answer():
    from paper_splitter.exporters.pdf import _render_html
    rows = [
        {"id": "p1", "slot": "question", "sort_order": 100, "display_number": 1,
         "block": {"type": "structured", "paper_id": "P1",
                   "content_text": "题 1", "image_path": None,
                   "paper_filename": "t.docx", "original_number": 1}},
    ]
    ag = [{"paper_id": "P1", "answer_items": [{"num": 1, "content_text": "A"}]}]
    project = {"name": "T", "answer_display_mode": "per_question"}
    html = _render_html(project, rows, effective_mode="hidden", answer_groups=ag)
    assert "答案：" not in html
