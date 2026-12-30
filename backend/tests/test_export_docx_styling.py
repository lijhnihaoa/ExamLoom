"""导出 docx 的统一字体/字号/页边距设置。

让 docx 排版与 CanvasArea 行宽接近、跟 PDF 对齐。
"""
from io import BytesIO

from docx import Document
from docx.oxml.ns import qn

from paper_splitter.exporters.docx import render_docx


def _render_minimal() -> Document:
    project = {"name": "p", "answer_display_mode": "per_question"}
    blob = render_docx(project, [], effective_mode="per_question", answer_groups=[])
    return Document(BytesIO(blob))


def test_normal_style_uses_size_10_5pt():
    doc = _render_minimal()
    style = doc.styles["Normal"]
    # python-docx 把 pt 存成 EMU/half-points，size.pt 给出 float
    assert style.font.size.pt == 10.5


def test_normal_style_western_font_calibri():
    doc = _render_minimal()
    style = doc.styles["Normal"]
    assert style.font.name == "Calibri"


def test_normal_style_eastasia_font_simsun():
    """中文字体显式设为宋体，避免 Word 走 Calibri fallback 时行宽不可预测。"""
    doc = _render_minimal()
    style = doc.styles["Normal"]
    rpr = style.element.find(qn("w:rPr"))
    assert rpr is not None
    rfonts = rpr.find(qn("w:rFonts"))
    assert rfonts is not None
    assert rfonts.get(qn("w:eastAsia")) == "宋体"


def test_section_margins_are_20mm():
    """四边页边距对齐 PDF (20mm)。EMU 整数转换有 < 0.01mm 舍入,用 mm 容差比较。"""
    doc = _render_minimal()
    section = doc.sections[0]
    for m in (section.top_margin, section.bottom_margin,
              section.left_margin, section.right_margin):
        assert abs(m.mm - 20.0) < 0.1


def test_docx_respects_paper_size_and_margin_preset():
    """A3 + narrow 应精确设置 DOCX 页面宽高 (297x420mm) 与四边边距 (12.7mm)。"""
    project = {
        "name": "p",
        "answer_display_mode": "per_question",
        "paper_size": "A3",
        "margin_preset": "narrow",
    }
    blob = render_docx(project, [], effective_mode="per_question", answer_groups=[])
    doc = Document(BytesIO(blob))
    section = doc.sections[0]
    assert abs(section.page_width.mm - 297.0) < 0.2
    assert abs(section.page_height.mm - 420.0) < 0.2
    for m in (section.top_margin, section.bottom_margin,
              section.left_margin, section.right_margin):
        assert abs(m.mm - 12.7) < 0.1


def test_docx_supports_case_insensitive_paper_and_chinese_margin():
    project = {
        "name": "p",
        "answer_display_mode": "per_question",
        "paper_size": "letter",
        "margin_preset": "宽",
    }
    blob = render_docx(project, [], effective_mode="per_question", answer_groups=[])
    doc = Document(BytesIO(blob))
    section = doc.sections[0]
    assert abs(section.page_width.mm - 215.9) < 0.2
    assert abs(section.page_height.mm - 279.4) < 0.2
    assert abs(section.top_margin.mm - 25.4) < 0.1


def test_docx_unknown_layout_falls_back_to_a4_and_20mm():
    project = {
        "name": "p",
        "answer_display_mode": "per_question",
        "paper_size": "UNKNOWN",
        "margin_preset": "bogus",
    }
    blob = render_docx(project, [], effective_mode="per_question", answer_groups=[])
    doc = Document(BytesIO(blob))
    section = doc.sections[0]
    assert abs(section.page_width.mm - 210.0) < 0.2
    assert abs(section.page_height.mm - 297.0) < 0.2
    assert abs(section.top_margin.mm - 20.0) < 0.1


def test_pdf_html_respects_paper_size_and_margin_preset():
    """PDF HTML 的 @page 规则应精确反映 A3 (297mm 420mm) 与 narrow (12.7mm)。"""
    from paper_splitter.exporters.pdf import _render_html

    project = {
        "name": "p",
        "answer_display_mode": "per_question",
        "paper_size": "A3",
        "margin_preset": "narrow",
    }
    html = _render_html(project, [], effective_mode="per_question", answer_groups=[])
    assert "@page" in html
    assert "size: 297mm 420mm;" in html
    assert "margin: 12.7mm;" in html


def test_pdf_html_unknown_layout_falls_back_to_a4_and_20mm():
    from paper_splitter.exporters.pdf import _render_html

    project = {
        "name": "p",
        "answer_display_mode": "per_question",
        "paper_size": "INVALID",
        "margin_preset": "invalid",
    }
    html = _render_html(project, [], effective_mode="per_question", answer_groups=[])
    assert "size: 210mm 297mm;" in html
    assert "margin: 20mm;" in html
