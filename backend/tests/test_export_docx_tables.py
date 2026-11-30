"""导出 docx 时,⟦T{i}⟧ 占位符还原为真 <w:tbl>。"""
import json
from io import BytesIO
from docx import Document
from paper_splitter.exporters.docx import render_docx


def _row(content_text: str, formulas_json: str | None = None,
         tables_json: str | None = None) -> dict:
    return {
        "id": "r1", "slot": "question", "sort_order": 1, "display_number": 1,
        "block": {
            "type": "structured",
            "content_text": content_text,
            "image_path": None,
            "paper_filename": "x.docx",
            "original_number": 1,
            "formulas": formulas_json,
            "tables": tables_json,
        },
    }


_TBL_XML = (
    '<w:tbl xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    '<w:tblPr><w:tblW w:w="5000" w:type="pct"/></w:tblPr>'
    '<w:tblGrid><w:gridCol w:w="2500"/><w:gridCol w:w="2500"/></w:tblGrid>'
    '<w:tr><w:tc><w:tcPr><w:tcW w:w="2500" w:type="dxa"/></w:tcPr>'
    '<w:p><w:r><w:t>A</w:t></w:r></w:p></w:tc>'
    '<w:tc><w:tcPr><w:tcW w:w="2500" w:type="dxa"/></w:tcPr>'
    '<w:p><w:r><w:t>B</w:t></w:r></w:p></w:tc></w:tr>'
    '<w:tr><w:tc><w:tcPr><w:tcW w:w="2500" w:type="dxa"/></w:tcPr>'
    '<w:p><w:r><w:t>C</w:t></w:r></w:p></w:tc>'
    '<w:tc><w:tcPr><w:tcW w:w="2500" w:type="dxa"/></w:tcPr>'
    '<w:p><w:r><w:t>D</w:t></w:r></w:p></w:tc></w:tr>'
    '</w:tbl>'
)


def test_table_placeholder_writes_real_wtbl():
    tables = json.dumps([{
        "placeholder": "⟦T1⟧", "rows": 2, "cols": 2,
        "cells": [["A", "B"], ["C", "D"]],
        "xml": _TBL_XML,
    }], ensure_ascii=False)
    rows = [_row("题面前\n⟦T1⟧\n题面后。", tables_json=tables)]
    body = render_docx({"name": "测试", "answer_display_mode": "per_question"}, rows)

    doc = Document(BytesIO(body))
    assert len(doc.tables) == 1, f"应该有 1 张表,实际 {len(doc.tables)}"
    t = doc.tables[0]
    assert t.rows[0].cells[0].text == "A"
    assert t.rows[1].cells[1].text == "D"


def test_no_table_placeholder_no_table():
    rows = [_row("纯文本。")]
    body = render_docx({"name": "测试", "answer_display_mode": "per_question"}, rows)
    doc = Document(BytesIO(body))
    assert len(doc.tables) == 0


def test_table_cell_formula_placeholder_renders():
    """cell 内 ⟦F{n}⟧ 必须按 block formulas 渲染,不能字面量泄漏。

    回归 issue: _insert_table 早期直接复用原 <w:tbl> XML,选项 cell 里的
    OLE rId 失效,导出 docx 选项 cell 显示为空 / 乱码。"""
    formulas = json.dumps([{
        "placeholder": "⟦F1⟧",
        "kind": "inline_img",
        "preview_png_path": "/nonexistent.png",
    }], ensure_ascii=False)
    tables = json.dumps([{
        "placeholder": "⟦T1⟧", "rows": 2, "cols": 2,
        "cells": [["（A）⟦F1⟧", "（B）X"], ["（C）Y", "（D）Z"]],
        "xml": _TBL_XML,
    }], ensure_ascii=False)
    rows = [_row("题面\n⟦T1⟧", formulas_json=formulas, tables_json=tables)]
    body = render_docx({"name": "测试", "answer_display_mode": "per_question"}, rows)

    doc = Document(BytesIO(body))
    assert len(doc.tables) == 1
    t = doc.tables[0]
    # ⟦F1⟧ 占位符不能字面量泄漏;preview_png 不存在退化为 '[图]'
    a_text = t.rows[0].cells[0].text
    assert "⟦F1⟧" not in a_text
    assert a_text.startswith("（A）")
    assert "[图]" in a_text  # inline_img fallback
    assert t.rows[0].cells[1].text == "（B）X"
    assert t.rows[1].cells[0].text == "（C）Y"
    assert t.rows[1].cells[1].text == "（D）Z"
