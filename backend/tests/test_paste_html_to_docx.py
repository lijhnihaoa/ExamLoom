from pathlib import Path
from docx import Document
from paper_splitter.services.paste_html_to_docx import (
    html_to_docx, HtmlToDocxError,
)
import pytest


_ONE_PX_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c63f8ffffff3f0005fe02fee20a4d640000000049454e44ae426082"
)


def _read_docx_text(path: Path) -> str:
    doc = Document(str(path))
    return "\n".join(p.text for p in doc.paragraphs if p.text.strip())


def test_simple_paragraph(tmp_path: Path):
    html = "<html><body><p>题干第一行</p><p>题干第二行</p></body></html>"
    out = tmp_path / "out.docx"
    html_to_docx(html, [], out)
    assert out.exists() and out.stat().st_size > 0


def test_with_inline_image(tmp_path: Path):
    html = '<html><body><p>图：<img src="cid:0"></p></body></html>'
    out = tmp_path / "out.docx"
    html_to_docx(html, [_ONE_PX_PNG], out)
    assert out.exists()


def test_empty_html_raises(tmp_path: Path):
    out = tmp_path / "out.docx"
    with pytest.raises(HtmlToDocxError):
        html_to_docx("", [], out)
    with pytest.raises(HtmlToDocxError):
        html_to_docx("<html><body></body></html>", [], out)


def test_nested_div_and_p_no_duplicate_text(tmp_path: Path):
    html = (
        '<html><body>'
        '<div><div class="q"><p>1. 已知集合 A={1,2}</p>'
        '<p>求 A 的子集个数</p></div></div>'
        '</body></html>'
    )
    out = tmp_path / "nested.docx"
    html_to_docx(html, [], out)
    text = _read_docx_text(out)
    assert text.count("已知集合") == 1, f"文本被重复提取: {text!r}"
    assert text.count("求 A 的子集个数") == 1, f"文本被重复提取: {text!r}"


def test_math_tag_replaced_without_leaking_inner_text(tmp_path: Path):
    html = (
        "<html><body>"
        "<p>设 <math><mi>x</mi><mo>+</mo><mn>1</mn><mo>=</mo><mn>0</mn></math> 求解</p>"
        "</body></html>"
    )
    out = tmp_path / "math.docx"
    html_to_docx(html, [], out)
    text = _read_docx_text(out)
    assert text == "设 [公式] 求解", f"实际输出: {text!r}"
    assert "x+1=0" not in text
    assert "[公式]x" not in text


def test_omml_prefix_tag_replaced_without_leaking_inner_text(tmp_path: Path):
    html = (
        "<html><body>"
        "<p>求 <m:oMath><m:r><m:t>y=2x</m:t></m:r></m:oMath> 的值</p>"
        "</body></html>"
    )
    out = tmp_path / "omml.docx"
    html_to_docx(html, [], out)
    text = _read_docx_text(out)
    assert text == "求 [公式] 的值", f"实际输出: {text!r}"
    assert "y=2x" not in text


def test_extra_external_img_and_corrupt_image_do_not_crash(tmp_path: Path):
    html = (
        '<html><body>'
        '<p>前<img src="https://example.com/a.png">'
        '中<img src="https://example.com/b.png">'
        '后<img src="https://example.com/c.png"></p>'
        '</body></html>'
    )
    out = tmp_path / "imgs.docx"
    html_to_docx(html, [b"not-a-valid-image", _ONE_PX_PNG], out)
    doc = Document(str(out))
    text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
    assert text.count("前") == 1
    assert text.count("中") == 1
    assert text.count("后") == 1
    assert len(doc.inline_shapes) == 1


def test_html_comments_skipped_and_br_preserved(tmp_path: Path):
    html = (
        "<html><body>"
        "<!--StartFragment--><p>第一行<br>第二行</p><!--EndFragment-->"
        "</body></html>"
    )
    out = tmp_path / "comment.docx"
    html_to_docx(html, [], out)
    text = _read_docx_text(out)
    assert "StartFragment" not in text
    assert "EndFragment" not in text
    assert "第一行" in text and "第二行" in text
    assert "\n" in text

