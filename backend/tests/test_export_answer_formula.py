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


def test_export_docx_append_end_renders_answer_formula(tmp_path, monkeypatch):
    """append_end 模式下,'选择/填空答案：' 段落里的 ⟦F1⟧ 应渲染为 <m:oMath> 而非字面量。"""
    from paper_splitter.exporters.docx import render_docx

    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    omml_xml = f'<m:oMath xmlns:m="{_M_NS}"><m:r><m:t>x+1</m:t></m:r></m:oMath>'
    rows = [{
        "id": "q1", "slot": "question", "sort_order": 1, "display_number": 13,
        "block": {
            "type": "structured", "content_text": "填空题",
            "image_path": None, "paper_id": "p1",
            "original_number": 13, "formulas": None, "tables": None,
        },
    }]
    answer_groups = [{
        "paper_id": "p1",
        "answer_items": [{"num": 13, "content_text": "⟦F1⟧"}],
        "formulas": [{
            "kind": "omml", "xml": omml_xml, "media": [],
            "preview_png_path": None, "mathml": None, "placeholder": "⟦F1⟧",
        }],
    }]
    blob = render_docx(
        {"name": "卷", "answer_display_mode": "append_end"},
        rows,
        effective_mode="append_end",
        answer_groups=answer_groups,
    )
    doc = Document(BytesIO(blob))
    summary_p = next((p for p in doc.paragraphs if "选择/填空答案：" in p.text), None)
    assert summary_p is not None, "应有 '选择/填空答案：' 段落"
    assert "⟦F1⟧" not in summary_p.text, "卷末汇总答案不应保留占位符字面量"
    assert "13." in summary_p.text
    assert "oMath" in summary_p._p.xml, "卷末汇总答案应含 <m:oMath> 节点"


def _make_ole_xml(shape_id: str = "_x0000_i1025", object_id: str = "_1234",
                  img_rid: str = "rId10", ole_rid: str = "rId11") -> str:
    return (
        '<w:object '
        'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:v="urn:schemas-microsoft-com:vml" '
        'xmlns:o="urn:schemas-microsoft-com:office:office" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<v:shape id="{shape_id}" type="#_x0000_t75">'
        f'<v:imagedata r:id="{img_rid}"/>'
        '</v:shape>'
        f'<o:OLEObject Type="Embed" ProgID="Equation.3" ShapeID="{shape_id}" '
        f'ObjectID="{object_id}" r:id="{ole_rid}"/>'
        '</w:object>'
    )


def _extract_docx_dangling_rids(blob: bytes) -> list[tuple[str, str]]:
    """检查 word/document.xml 内所有 r:id/r:embed/r:link 是否都存在于 rels。"""
    import zipfile
    from lxml import etree

    _R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with zipfile.ZipFile(BytesIO(blob)) as z:
        doc_root = etree.fromstring(z.read("word/document.xml"))
        rels_root = etree.fromstring(z.read("word/_rels/document.xml.rels"))
        valid_rids = {el.get("Id") for el in rels_root if el.get("Id")}
        dangling: list[tuple[str, str]] = []
        for el in doc_root.iter():
            for attr_name in ("id", "embed", "link"):
                rid = el.get(f"{{{_R_NS}}}{attr_name}")
                if rid and rid not in valid_rids:
                    dangling.append((attr_name, rid))
        return dangling


def test_export_docx_ole_missing_media_falls_back_without_dangling_rid(tmp_path, monkeypatch):
    """OLE 媒体文件缺失且无 mathml 时，降级为 [公式] 且不写入悬空 r:id。"""
    from paper_splitter.exporters.docx import render_docx

    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    missing_wmf = tmp_path / "missing.wmf"
    missing_bin = tmp_path / "missing.bin"
    formulas = [{
        "kind": "ole",
        "xml": _make_ole_xml(),
        "media": [
            {"rid": "rId10", "role": "image", "path": str(missing_wmf)},
            {"rid": "rId11", "role": "ole_bin", "path": str(missing_bin)},
        ],
        "mathml": None,
        "placeholder": "⟦F1⟧",
    }]
    rows = [{
        "id": "q1", "slot": "question", "sort_order": 1, "display_number": 1,
        "block": {
            "type": "structured", "content_text": "计算 ⟦F1⟧",
            "image_path": None, "formulas": json.dumps(formulas), "tables": None,
        },
    }]
    blob = render_docx({"name": "卷"}, rows)
    assert _extract_docx_dangling_rids(blob) == []
    doc = Document(BytesIO(blob))
    assert "[公式]" in "\n".join(p.text for p in doc.paragraphs)
    assert "OLEObject" not in doc.element.body.xml


def test_export_docx_ole_missing_media_with_mathml_falls_back_to_omml(tmp_path, monkeypatch):
    """OLE 媒体文件缺失但有 mathml 时，降级为原生 OMML 且无悬空 r:id。"""
    from paper_splitter.exporters.docx import render_docx

    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    formulas = [{
        "kind": "ole",
        "xml": _make_ole_xml(),
        "media": [
            {"rid": "rId10", "role": "image", "path": str(tmp_path / "gone.wmf")},
            {"rid": "rId11", "role": "ole_bin", "path": str(tmp_path / "gone.bin")},
        ],
        "mathml": "<math><msup><mi>x</mi><mn>2</mn></msup></math>",
        "placeholder": "⟦F1⟧",
    }]
    rows = [{
        "id": "q1", "slot": "question", "sort_order": 1, "display_number": 1,
        "block": {
            "type": "structured", "content_text": "计算 ⟦F1⟧",
            "image_path": None, "formulas": json.dumps(formulas), "tables": None,
        },
    }]
    blob = render_docx({"name": "卷"}, rows)
    assert _extract_docx_dangling_rids(blob) == []
    doc = Document(BytesIO(blob))
    assert "oMath" in doc.element.body.xml
    assert "OLEObject" not in doc.element.body.xml


def test_export_docx_duplicate_ole_deduplicates_shape_and_object_ids(tmp_path, monkeypatch):
    """同一 OLE 题块重复出现 2 次时，两个 <v:shape> id 与 <o:OLEObject> ObjectID 不重复。"""
    import zipfile
    from lxml import etree
    from paper_splitter.exporters.docx import render_docx

    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    wmf = tmp_path / "f1.wmf"
    ole_bin = tmp_path / "f1.bin"
    wmf.write_bytes(b"WMF-DATA")
    ole_bin.write_bytes(b"OLE-DATA")
    formulas = [{
        "kind": "ole",
        "xml": _make_ole_xml(shape_id="_x0000_i1025", object_id="_1234"),
        "media": [
            {"rid": "rId10", "role": "image", "path": str(wmf)},
            {"rid": "rId11", "role": "ole_bin", "path": str(ole_bin)},
        ],
        "mathml": None,
        "placeholder": "⟦F1⟧",
    }]
    block = {
        "type": "structured", "content_text": "题 ⟦F1⟧",
        "image_path": None, "formulas": json.dumps(formulas), "tables": None,
    }
    rows = [
        {"id": "q1", "slot": "question", "sort_order": 1, "display_number": 1, "block": block},
        {"id": "q2", "slot": "question", "sort_order": 2, "display_number": 2, "block": block},
    ]
    blob = render_docx({"name": "卷"}, rows)
    assert _extract_docx_dangling_rids(blob) == []

    with zipfile.ZipFile(BytesIO(blob)) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    shapes = root.xpath('.//*[local-name()="shape"]')
    ole_objs = root.xpath('.//*[local-name()="OLEObject"]')
    assert len(shapes) == 2
    assert len(ole_objs) == 2
    shape_ids = [s.get("id") for s in shapes]
    object_ids = [o.get("ObjectID") for o in ole_objs]
    shape_refs = [o.get("ShapeID") for o in ole_objs]
    assert len(set(shape_ids)) == 2, f"v:shape id 应去重: {shape_ids}"
    assert len(set(object_ids)) == 2, f"OLEObject ObjectID 应去重: {object_ids}"
    assert shape_refs == shape_ids, f"OLEObject ShapeID 应与对应 v:shape id 一致: {shape_refs} vs {shape_ids}"
