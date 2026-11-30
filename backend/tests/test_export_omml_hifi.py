"""render_docx 的 prefer_omml 开关：高保真路径把 OLE 公式转成矢量 OMML，
默认路径保持 OLE（零回归）。"""
import json
import zipfile
from io import BytesIO

from paper_splitter.exporters.docx import render_docx

_OLE_XML = (
    '<w:t xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    'OLEFORMULA</w:t>'
)


def _rows():
    return [{
        "slot": "question",
        "display_number": 1,
        "block": {
            "type": "structured",
            "content_text": "f ⟦F1⟧ end",
            "formulas": json.dumps([{
                "kind": "ole",
                "xml": _OLE_XML,
                "media": [],
                "mathml": "<math><msup><mi>x</mi><mn>2</mn></msup></math>",
                "placeholder": "⟦F1⟧",
            }]),
            "tables": None,
            "image_path": None,
            "image_meta": None,
            "paper_label": "",
            "num_label": "",
        },
    }]


def _document_xml(body: bytes) -> str:
    with zipfile.ZipFile(BytesIO(body)) as z:
        return z.read("word/document.xml").decode("utf-8")


def test_prefer_omml_inserts_vector_formula():
    body = render_docx({"answer_display_mode": "per_question"}, _rows(),
                       prefer_omml=True)
    xml = _document_xml(body)
    assert "oMath" in xml, "高保真路径应插入 OMML 矢量公式"
    assert "OLEFORMULA" not in xml, "不应再嵌 OLE"


def test_default_keeps_ole():
    body = render_docx({"answer_display_mode": "per_question"}, _rows())
    xml = _document_xml(body)
    assert "oMath" not in xml, "默认 docx 导出应保持 OLE,不转 OMML"
    assert "OLEFORMULA" in xml
