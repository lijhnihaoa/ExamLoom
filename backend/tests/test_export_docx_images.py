"""导出 docx 时,结构化块的 image_path 里的图应追加到该块末尾。"""
from io import BytesIO
import json
from pathlib import Path
from docx import Document
from docx.oxml.ns import qn
from paper_splitter.exporters.docx import render_docx


def _make_png(path: Path) -> None:
    # PIL 做最小 1x1 PNG,Word 能识别
    from PIL import Image
    Image.new("RGB", (1, 1), (255, 255, 255)).save(path)


def _count_drawings(doc_bytes: bytes) -> int:
    """数 docx 里 <w:drawing> 的数量。"""
    doc = Document(BytesIO(doc_bytes))
    n = 0
    for p in doc.paragraphs:
        n += len(p._p.findall('.//' + qn('w:drawing')))
    return n


def _drawing_width_inches(doc_bytes: bytes) -> float:
    doc = Document(BytesIO(doc_bytes))
    drawing = doc.paragraphs[-1]._p.findall('.//' + qn('w:drawing'))[0]
    extent = drawing.xpath('.//*[local-name()="extent"]')[0]
    return round(int(extent.get("cx")) / 914400, 2)


def test_structured_block_with_single_image(tmp_path):
    img = tmp_path / "q24.png"; _make_png(img)
    rows = [{
        "id": "r1", "slot": "question", "sort_order": 1, "display_number": 1,
        "block": {
            "type": "structured",
            "content_text": "求证:∠AOD = 2∠ABD",
            "image_path": str(img),
            "paper_filename": "x.docx",
            "original_number": 24,
            "formulas": None,
        },
    }]
    body = render_docx({"name": "测试卷", "answer_display_mode": "per_question"}, rows)
    assert _count_drawings(body) == 1


def test_structured_block_uses_image_meta_width(tmp_path):
    img = tmp_path / "q24.png"; _make_png(img)
    rows = [{
        "id": "r1", "slot": "question", "sort_order": 1, "display_number": 1,
        "block": {
            "type": "structured",
            "content_text": "求证:∠AOD = 2∠ABD",
            "image_path": str(img),
            "image_meta": json.dumps([{"display_width_in": 3.01}]),
            "paper_filename": "x.docx",
            "original_number": 24,
            "formulas": None,
        },
    }]

    body = render_docx({"name": "测试卷", "answer_display_mode": "per_question"}, rows)

    assert _drawing_width_inches(body) == 3.01


def test_structured_block_with_multiple_images(tmp_path):
    a = tmp_path / "a.png"; _make_png(a)
    b = tmp_path / "b.png"; _make_png(b)
    rows = [{
        "id": "r1", "slot": "question", "sort_order": 1, "display_number": 1,
        "block": {
            "type": "structured",
            "content_text": "多图题",
            "image_path": f"{a};{b}",
            "paper_filename": "x.docx",
            "original_number": 25,
            "formulas": None,
        },
    }]
    body = render_docx({"name": "测试卷", "answer_display_mode": "per_question"}, rows)
    assert _count_drawings(body) == 2


def test_structured_block_without_image_unchanged(tmp_path):
    rows = [{
        "id": "r1", "slot": "question", "sort_order": 1, "display_number": 1,
        "block": {
            "type": "structured", "content_text": "纯文字题",
            "image_path": None, "paper_filename": "x.docx",
            "original_number": 1, "formulas": None,
        },
    }]
    body = render_docx({"name": "测试卷", "answer_display_mode": "per_question"}, rows)
    assert _count_drawings(body) == 0


def test_structured_block_skips_missing_file(tmp_path):
    """image_path 里包含不存在的路径,跳过不报错。"""
    a = tmp_path / "a.png"; _make_png(a)
    missing = tmp_path / "gone.png"  # 不落盘
    rows = [{
        "id": "r1", "slot": "question", "sort_order": 1, "display_number": 1,
        "block": {
            "type": "structured", "content_text": "容错",
            "image_path": f"{a};{missing}",
            "paper_filename": "x.docx",
            "original_number": 1, "formulas": None,
        },
    }]
    body = render_docx({"name": "测试卷", "answer_display_mode": "per_question"}, rows)
    assert _count_drawings(body) == 1  # 只有 a 被插入
