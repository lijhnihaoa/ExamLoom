"""导出 docx / PDF 时,答案行的公式占位符渲染为真实公式（修 #10 / #11 配套）。"""
import json
from io import BytesIO

from docx import Document
from fastapi.testclient import TestClient
from ulid import ULID

from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.main import create_app
from paper_splitter.models.block import Block
from paper_splitter.models.paper import Paper
from paper_splitter.services.paths import data_home


_M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"


def _seed_with_answer_formula(monkeypatch, tmp_path):
    """造一个项目:1 个 question + 1 个 answer block,answer 含 OMML 公式占位符。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)

    paper_id = str(ULID())
    qid = str(ULID())
    aid = str(ULID())
    omml_xml = f'<m:oMath xmlns:m="{_M_NS}"><m:r><m:t>x²</m:t></m:r></m:oMath>'
    formulas_json = json.dumps([{
        "kind": "omml",
        "xml": omml_xml,
        "media": [],
        "preview_png_path": None,
        "mathml": None,
        "placeholder": "⟦F1⟧",
    }])
    answer_items_json = json.dumps([
        {"num": 25, "content_text": "x ⟦F1⟧ + 2"},
    ])

    with session_scope(engine) as s:
        s.add(Paper(id=paper_id, filename="src.docx", file_path="src.docx",
                    file_type="docx", status="done"))
        s.add(Block(id=qid, paper_id=paper_id, region="question",
                    type="structured", order_in_region=1,
                    original_number=25, content_json="求 x²+2x 最小值"))
        s.add(Block(id=aid, paper_id=paper_id, region="answer",
                    type="structured", order_in_region=1,
                    original_number=25, content_json="⟦F1⟧",
                    formulas=formulas_json,
                    answer_items=answer_items_json))
    with session_scope(engine) as s:
        s.get(Block, qid).paired_block_id = aid
        s.get(Block, aid).paired_block_id = qid
    return paper_id, qid, aid


def test_export_docx_answer_line_renders_formula(tmp_path, monkeypatch):
    """per_question 模式下,'答案：' 段落里的 ⟦F1⟧ 应该渲染为 <m:oMath> 节点,而非字面量。"""
    _, qid, _ = _seed_with_answer_formula(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "卷"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid, "drag_with_answer": False})

    r = c.post(f"/api/projects/{pid}/export?format=docx")
    assert r.status_code == 200

    # 验 docx body XML 含 <m:oMath>(说明公式被 insert 到了答案段落)
    doc = Document(BytesIO(r.content))
    body_xml = doc.element.body.xml
    assert "oMath" in body_xml, "答案段落应含 OMML 公式节点"
    # 反向验证:答案行不应保留 ⟦F1⟧ 字面量
    text = "\n".join(p.text for p in doc.paragraphs)
    answer_line = next((line for line in text.splitlines() if line.startswith("答案：")), None)
    assert answer_line is not None, "应有 '答案：' 段落"
    assert "⟦F1⟧" not in answer_line, "答案行不应保留占位符字面量"


def test_pdf_html_answer_renders_formula(tmp_path, monkeypatch):
    """PDF 渲染:answer_html 中应包含真实公式 <img>(或 escape 失败兜底为 [公式]),
    不应保留 ⟦F1⟧ 字面量。"""
    from paper_splitter.exporters.pdf import _render_html

    project = {"name": "卷", "answer_display_mode": "per_question"}
    omml_xml = f'<m:oMath xmlns:m="{_M_NS}"><m:r><m:t>x²</m:t></m:r></m:oMath>'
    formulas = [{
        "kind": "omml", "xml": omml_xml, "media": [],
        "preview_png_path": None, "mathml": None, "placeholder": "⟦F1⟧",
    }]
    rows = [
        {
            "id": "q1", "slot": "question", "sort_order": 1, "display_number": 1,
            "block": {
                "type": "structured", "content_text": "题干",
                "image_path": "", "paper_id": "p1",
                "paper_filename": "src.docx", "paper_label": "src",
                "original_number": 25, "num_label": "25",
                "formulas": None, "tables": None,
            },
        },
    ]
    answer_groups = [{
        "paper_id": "p1",
        "answer_items": [{"num": 25, "content_text": "x ⟦F1⟧ + 2"}],
        "formulas": formulas,
    }]
    html = _render_html(project, rows, effective_mode="per_question",
                        answer_groups=answer_groups)
    body = html.split("<body>", 1)[1].split("</body>", 1)[0]
    assert "⟦F1⟧" not in body, "PDF body 不应保留答案占位符字面量"
