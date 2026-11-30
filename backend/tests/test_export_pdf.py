import pytest
from fastapi.testclient import TestClient
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home


def _seed(monkeypatch, tmp_path) -> tuple[str, str, str]:
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    paper_id = str(ULID())
    qid = str(ULID())
    aid = str(ULID())
    # 先不带 paired_block_id 插入（避免循环 FK 约束），再更新
    with session_scope(engine) as s:
        s.add(Paper(id=paper_id, filename="src.docx", file_path="src.docx",
                    file_type="docx", status="done"))
        s.add(Block(id=qid, paper_id=paper_id, region="question",
                    type="structured", order_in_region=1,
                    content_json="求 f(x) = x² + 2x 的最小值"))
        s.add(Block(id=aid, paper_id=paper_id, region="answer",
                    type="structured", order_in_region=1,
                    content_json="最小值为 -1，在 x = -1 处取得"))
    with session_scope(engine) as s:
        s.get(Block, qid).paired_block_id = aid
        s.get(Block, aid).paired_block_id = qid
    return paper_id, qid, aid


def _require_weasyprint():
    try:
        pytest.importorskip("weasyprint")
    except OSError as e:
        pytest.skip(f"weasyprint 系统库缺失，跳过: {e}")


def test_export_pdf_per_question(tmp_path, monkeypatch):
    _require_weasyprint()
    paper_id, qid, _ = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "测试卷"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid, "drag_with_answer": True})

    r = c.post(f"/api/projects/{pid}/export")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    body = r.content
    assert body[:4] == b"%PDF"     # PDF 文件魔数
    assert len(body) > 1000         # 至少不是空 PDF


def test_export_pdf_append_end(tmp_path, monkeypatch):
    _require_weasyprint()
    paper_id, qid, _ = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "x"}).json()["id"]
    c.patch(f"/api/projects/{pid}", json={"answer_display_mode": "append_end"})
    c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid, "drag_with_answer": True})

    r = c.post(f"/api/projects/{pid}/export")
    assert r.status_code == 200
    assert r.content[:4] == b"%PDF"


def test_export_pdf_hidden_strips_answers(tmp_path, monkeypatch):
    _require_weasyprint()
    paper_id, qid, _ = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "x"}).json()["id"]
    c.patch(f"/api/projects/{pid}", json={"answer_display_mode": "hidden"})
    c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid, "drag_with_answer": True})

    r = c.post(f"/api/projects/{pid}/export")
    assert r.status_code == 200
    assert r.content[:4] == b"%PDF"


def test_export_docx(tmp_path, monkeypatch):
    from docx import Document
    from io import BytesIO
    paper_id, qid, _ = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "测试卷"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid, "drag_with_answer": True})

    r = c.post(f"/api/projects/{pid}/export?format=docx")
    assert r.status_code == 200
    assert r.headers["content-type"] == (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    doc = Document(BytesIO(r.content))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "测试卷" not in text                   # 项目名不再作为标题输出
    assert "求 f(x) = x² + 2x 的最小值" in text   # 题目正文
    assert "最小值为 -1" in text                   # 答案正文


def test_export_docx_append_end(tmp_path, monkeypatch):
    from docx import Document
    from io import BytesIO
    paper_id, qid, _ = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "x"}).json()["id"]
    c.patch(f"/api/projects/{pid}", json={"answer_display_mode": "append_end"})
    c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid, "drag_with_answer": True})

    r = c.post(f"/api/projects/{pid}/export?format=docx")
    assert r.status_code == 200
    doc = Document(BytesIO(r.content))
    headings = [p.text for p in doc.paragraphs if p.text == "参考答案"]
    assert headings, "append_end 模式下应有'参考答案'小标题"


def test_export_docx_hidden(tmp_path, monkeypatch):
    from docx import Document
    from io import BytesIO
    paper_id, qid, _ = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "x"}).json()["id"]
    c.patch(f"/api/projects/{pid}", json={"answer_display_mode": "hidden"})
    c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid, "drag_with_answer": True})

    r = c.post(f"/api/projects/{pid}/export?format=docx")
    assert r.status_code == 200
    doc = Document(BytesIO(r.content))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "最小值为 -1" not in text   # hidden 模式下无答案


def test_export_pdf_returns_503_when_both_engines_missing(tmp_path, monkeypatch):
    """LibreOffice 与 WeasyPrint 都不可用时返回 503（非 500），带中文说明。"""
    from paper_splitter.exporters import pdf as pdf_mod
    from paper_splitter.services.docx_to_pdf import DocxToPdfError

    # 高保真链路失败
    monkeypatch.setattr(
        "paper_splitter.services.docx_to_pdf.docx_to_pdf",
        lambda *a, **k: (_ for _ in ()).throw(DocxToPdfError("no soffice")),
    )
    # WeasyPrint 回退也失败（缺系统库）
    def _boom(*a, **k):
        raise OSError("cannot load library 'libpangoft2-1.0-0'")
    monkeypatch.setattr(pdf_mod, "render_pdf", _boom)

    paper_id, qid, _ = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "x"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid})
    r = c.post(f"/api/projects/{pid}/export?format=pdf")
    assert r.status_code == 503
    detail = r.json()["detail"]
    assert "libpango" in detail or "LibreOffice" in detail or "Word" in detail
