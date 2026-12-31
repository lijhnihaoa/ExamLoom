import io
from pathlib import Path

from docx import Document
from docx.shared import Inches
from lxml import etree
from PIL import Image

from paper_splitter.parsers.word import ParsedBlock
from paper_splitter.services.paste_pipeline import (
    process_paste,
    PasteInput,
    _parsed_to_drafts,
)
from paper_splitter.services.scratch_tmp import create_tmp_dir


def _make_png(width: int = 200, height: int = 160, color=(40, 120, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def _make_complex_docx() -> bytes:
    doc = Document()
    p = doc.add_paragraph("1. 已知函数 ")
    omath = etree.fromstring(
        '<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
        '<m:r><m:t>x+1=0</m:t></m:r>'
        '</m:oMath>'
    )
    p._p.append(omath)
    p.add_run(" ，求值 A. 1 B. 2 C. 3 D. 4")

    p_img = doc.add_paragraph()
    p_img.add_run().add_picture(io.BytesIO(_make_png(220, 180, (200, 60, 60))), width=Inches(1.8))
    p_img.add_run().add_picture(io.BytesIO(_make_png(240, 160, (60, 180, 90))), width=Inches(1.8))

    tbl = doc.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "x"
    tbl.cell(0, 1).text = "1"
    tbl.cell(1, 0).text = "y"
    tbl.cell(1, 1).text = "2"

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_text_only_single_question(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    result = process_paste(PasteInput(
        mode="paste",
        html=None,
        text="5. 小题文字 A. 1 B. 2 C. 3 D. 4",
        images=[],
        docx_file=None,
    ))
    assert result.failed is False
    assert result.multi_detected is False
    assert len(result.blocks) == 1
    assert result.blocks[0]["type"] == "choice"
    assert result.blocks[0]["stripped_number"] == "5."


def test_text_only_multi(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    result = process_paste(PasteInput(
        mode="paste", html=None,
        text="5. 第一题 A. x B. y C. z D. w\n6. 第二题 ____\n7. 证明题",
        images=[], docx_file=None,
    ))
    assert result.multi_detected is True
    assert len(result.blocks) == 3


def test_empty_input_failed(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    result = process_paste(PasteInput(
        mode="paste", html=None, text="   ", images=[], docx_file=None,
    ))
    assert result.failed is True
    assert result.blocks == []
    assert result.failure_reason


def test_too_short_failed(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    result = process_paste(PasteInput(
        mode="paste", html=None, text="ab", images=[], docx_file=None,
    ))
    assert result.failed is True


def test_image_only_input(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    png = bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
        "0000000d49444154789c63f8ffffff3f0005fe02fee20a4d640000000049454e44ae426082"
    )
    result = process_paste(PasteInput(
        mode="paste", html=None, text=None, images=[png], docx_file=None,
    ))
    assert result.failed is False
    assert len(result.blocks) == 1
    assert result.blocks[0]["type"] == "unknown"
    assert len(result.blocks[0]["image_paths"]) == 1


def test_html_fallback_to_text(tmp_path, monkeypatch):
    """HTML 解析无内容时应退化到纯文本路径，不应 raise。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    result = process_paste(PasteInput(
        mode="paste",
        html="<html><body></body></html>",
        text="5. 兜底文本 A. 1 B. 2 C. 3 D. 4",
        images=[], docx_file=None,
    ))
    assert result.failed is False
    assert len(result.blocks) == 1


def test_html_paste_with_image_extracts_image_paths(tmp_path, monkeypatch):
    """HTML 粘贴路径必须传 out_dir 给 parse_word，避免图片全部丢失。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    png = _make_png(220, 180)
    html = '<html><body><div><p>1. 如图，已知函数图像：<img src="cid:0"></p></div></body></html>'
    result = process_paste(PasteInput(
        mode="paste",
        html=html,
        text=None,
        images=[png],
        docx_file=None,
    ))
    assert result.failed is False
    assert len(result.blocks) == 1
    block = result.blocks[0]
    assert len(block["image_paths"]) == 1
    img_rel = block["image_paths"][0]
    assert not Path(img_rel).is_absolute()
    assert (tmp_path / img_rel).exists()


def test_docx_upload_extracts_multiple_images_and_omml_formulas(tmp_path, monkeypatch):
    """docx 单题加工必须保留多张图片(;分隔)、OMML 公式(含 mathml)与表格元数据。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    result = process_paste(PasteInput(
        mode="docx_upload",
        html=None,
        text=None,
        images=[],
        docx_file=_make_complex_docx(),
    ))
    assert result.failed is False
    assert len(result.blocks) == 1
    block = result.blocks[0]
    assert len(block["image_paths"]) == 2
    for rel in block["image_paths"]:
        assert not Path(rel).is_absolute()
        assert (tmp_path / rel).exists()
    assert len(block.get("formulas", [])) == 1
    f0 = block["formulas"][0]
    assert f0["kind"] == "omml"
    assert f0.get("mathml")
    assert len(block.get("tables", [])) == 1
    assert block["stripped_number"] == "1."


def test_parsed_to_drafts_normalizes_semicolon_images_and_external_formula_media(tmp_path, monkeypatch):
    """多图 ; 分隔及外部 formula 媒体(含 preview PNG)应复制到当前 tmp_dir 并转相对路径。"""
    home = tmp_path / "home"
    ext = tmp_path / "ext"
    ext_preview = ext / "preview"
    home.mkdir()
    ext_preview.mkdir(parents=True)
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))

    img1 = ext / "a.png"
    img2 = ext / "b.png"
    inline_png = ext / "inline_1.png"
    wmf = ext / "eq_1.wmf"
    wmf_png = ext_preview / "eq_1.png"
    img1.write_bytes(_make_png(120, 120))
    img2.write_bytes(_make_png(120, 120))
    inline_png.write_bytes(_make_png(40, 20))
    wmf.write_bytes(b"WMF")
    wmf_png.write_bytes(_make_png(60, 24))

    pb = ParsedBlock(
        region="question",
        type="structured",
        original_number=3,
        order_in_region=1,
        content_text="3. 计算 ⟦F1⟧ + ⟦F2⟧\n⟦T1⟧",
        image_path=f"{img1};{img2}",
        formulas=[
            {
                "kind": "inline_img",
                "placeholder": "⟦F1⟧",
                "preview_png_path": str(inline_png),
                "media": [],
            },
            {
                "kind": "ole",
                "placeholder": "⟦F2⟧",
                "xml": "<w:object/>",
                "mathml": None,
                "media": [{"rid": "rId1", "role": "image", "path": str(wmf)}],
            },
        ],
        tables=[{"placeholder": "⟦T1⟧", "rows": 1, "cols": 1, "cells": [["值"]]}],
    )

    tmp_dir = create_tmp_dir("TESTPREVIEW01")
    drafts = _parsed_to_drafts([pb], tmp_dir)
    assert len(drafts) == 1
    d = drafts[0]
    assert len(d["image_paths"]) == 2
    for rel in d["image_paths"]:
        p = home / rel
        assert not Path(rel).is_absolute()
        assert p.exists() and p.resolve().is_relative_to(tmp_dir.resolve())

    f1, f2 = d["formulas"]
    f1_path = home / f1["preview_png_path"]
    assert not Path(f1["preview_png_path"]).is_absolute()
    assert f1_path.exists() and f1_path.resolve().is_relative_to(tmp_dir.resolve())

    wmf_rel = f2["media"][0]["path"]
    wmf_dst = home / wmf_rel
    assert not Path(wmf_rel).is_absolute()
    assert wmf_dst.exists() and wmf_dst.resolve().is_relative_to(tmp_dir.resolve())
    assert (wmf_dst.parent / "preview" / f"{wmf_dst.stem}.png").exists()
    assert len(d["tables"]) == 1
    assert d["stripped_number"] == "3."

