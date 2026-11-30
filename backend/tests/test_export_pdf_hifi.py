import pytest
from fastapi.testclient import TestClient
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home
from paper_splitter.services.formula_preview import _SOFFICE


def _require_docx_to_pdf():
    """soffice 缺失、或缺 Writer 组件（只有 Draw 时 docx 加载失败）→ skip。"""
    if _SOFFICE is None:
        pytest.skip("soffice 不可用，跳过高保真 PDF 测试")
    from io import BytesIO
    from docx import Document
    from paper_splitter.services.docx_to_pdf import docx_to_pdf, DocxToPdfError
    d = Document()
    d.add_paragraph("probe")
    buf = BytesIO()
    d.save(buf)
    try:
        docx_to_pdf(buf.getvalue())
    except DocxToPdfError as e:
        pytest.skip(f"LibreOffice 无法转 docx（疑似缺 libreoffice-writer）：{e}")


def _seed(monkeypatch, tmp_path) -> tuple[str, str, str]:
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
                    content_json="求 f(x) = x² + 2x 的最小值"))
        s.add(Block(id=aid, paper_id=paper_id, region="answer",
                    type="structured", order_in_region=1,
                    content_json="最小值为 -1，在 x = -1 处取得"))
    with session_scope(engine) as s:
        s.get(Block, qid).paired_block_id = aid
        s.get(Block, aid).paired_block_id = qid
    return paper_id, qid, aid


def test_export_pdf_uses_libreoffice(tmp_path, monkeypatch):
    """format=pdf 优先走 docx→LibreOffice→PDF（高保真），返回真实 PDF。"""
    _require_docx_to_pdf()
    paper_id, qid, _ = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "测试卷"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks",
           json={"block_id": qid, "drag_with_answer": True})

    r = c.post(f"/api/projects/{pid}/export?format=pdf")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    body = r.content
    assert body[:4] == b"%PDF"
    assert len(body) > 1000


def test_export_pdf_falls_back_to_weasyprint(tmp_path, monkeypatch):
    """LibreOffice 不可用时，format=pdf 自动回退 WeasyPrint，仍返回 PDF。"""
    pytest.importorskip("weasyprint")
    from paper_splitter.services.docx_to_pdf import DocxToPdfError
    # 强制高保真链路失败，触发回退
    monkeypatch.setattr(
        "paper_splitter.services.docx_to_pdf.docx_to_pdf",
        lambda *a, **kw: (_ for _ in ()).throw(DocxToPdfError("forced")),
    )
    paper_id, qid, _ = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "测试卷"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks",
           json={"block_id": qid, "drag_with_answer": True})

    r = c.post(f"/api/projects/{pid}/export?format=pdf")
    assert r.status_code == 200
    assert r.content[:4] == b"%PDF"


def test_export_bad_format(tmp_path, monkeypatch):
    """未知 format 返回 400。"""
    paper_id, qid, _ = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "x"}).json()["id"]
    r = c.post(f"/api/projects/{pid}/export?format=bogus")
    assert r.status_code == 400
