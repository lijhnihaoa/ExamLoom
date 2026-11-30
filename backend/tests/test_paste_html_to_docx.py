from pathlib import Path
from paper_splitter.services.paste_html_to_docx import (
    html_to_docx, HtmlToDocxError,
)
import pytest


def test_simple_paragraph(tmp_path: Path):
    html = "<html><body><p>题干第一行</p><p>题干第二行</p></body></html>"
    out = tmp_path / "out.docx"
    html_to_docx(html, [], out)
    assert out.exists() and out.stat().st_size > 0


def test_with_inline_image(tmp_path: Path):
    png = bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
        "0000000d49444154789c63f8ffffff3f0005fe02fee20a4d640000000049454e44ae426082"
    )
    html = '<html><body><p>图：<img src="cid:0"></p></body></html>'
    out = tmp_path / "out.docx"
    html_to_docx(html, [png], out)
    assert out.exists()


def test_empty_html_raises(tmp_path: Path):
    out = tmp_path / "out.docx"
    with pytest.raises(HtmlToDocxError):
        html_to_docx("", [], out)
    with pytest.raises(HtmlToDocxError):
        html_to_docx("<html><body></body></html>", [], out)
