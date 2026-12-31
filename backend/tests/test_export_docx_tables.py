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


def test_table_horizontal_merge_docx_gridspan():
    """cell_spans: [[3], [1, 1, 1]] 导出 DOCX 时应生成 w:gridSpan val='3'。"""
    from docx.oxml.ns import qn

    tables = json.dumps([{
        "placeholder": "⟦T1⟧",
        "rows": 2,
        "cols": 3,
        "cells": [["合并表头"], ["A", "B", "C"]],
        "cell_spans": [[3], [1, 1, 1]],
    }], ensure_ascii=False)
    rows = [_row("⟦T1⟧", tables_json=tables)]
    body = render_docx({"name": "测试", "answer_display_mode": "per_question"}, rows)

    doc = Document(BytesIO(body))
    tbl = doc.tables[0]
    first_tr = tbl._tbl.findall(qn("w:tr"))[0]
    first_tcs = first_tr.findall(qn("w:tc"))
    assert len(first_tcs) == 1
    grid_span = first_tcs[0].find(f".//{qn('w:gridSpan')}")
    assert grid_span is not None
    assert grid_span.get(qn("w:val")) == "3"
    assert tbl.rows[0].cells[0].text == "合并表头"
    assert [tbl.rows[1].cells[i].text for i in range(3)] == ["A", "B", "C"]


def test_table_horizontal_merge_mid_row_no_column_shift_docx():
    """中间列合并时，后续单元格应按逻辑列游标落在正确物理列。"""
    from docx.oxml.ns import qn

    tables = json.dumps([{
        "placeholder": "⟦T1⟧",
        "rows": 2,
        "cols": 4,
        "cells": [["类型", "合并项", "末项"], ["项目", "A", "B", "C"]],
        "cell_spans": [[1, 2, 1], [1, 1, 1, 1]],
    }], ensure_ascii=False)
    rows = [_row("⟦T1⟧", tables_json=tables)]
    body = render_docx({"name": "测试", "answer_display_mode": "per_question"}, rows)

    doc = Document(BytesIO(body))
    tbl = doc.tables[0]
    first_tr = tbl._tbl.findall(qn("w:tr"))[0]
    first_tcs = first_tr.findall(qn("w:tc"))
    assert len(first_tcs) == 3
    mid_span = first_tcs[1].find(f".//{qn('w:gridSpan')}")
    assert mid_span is not None
    assert mid_span.get(qn("w:val")) == "2"
    assert tbl.rows[0].cells[0].text == "类型"
    assert tbl.rows[0].cells[1].text == "合并项"
    assert tbl.rows[0].cells[3].text == "末项"
    assert [tbl.rows[1].cells[i].text for i in range(4)] == ["项目", "A", "B", "C"]


def test_table_horizontal_merge_pdf_colspan():
    """cell_spans 导出 PDF HTML 时应输出对应 colspan 属性。"""
    from paper_splitter.exporters.pdf import _render_html

    tables = json.dumps([{
        "placeholder": "⟦T1⟧",
        "rows": 2,
        "cols": 3,
        "cells": [["合并表头"], ["A", "B", "C"]],
        "cell_spans": [[3], [1, 1, 1]],
    }], ensure_ascii=False)
    rows = [_row("⟦T1⟧", tables_json=tables)]
    html = _render_html({"name": "测试"}, rows, effective_mode="per_question")
    assert '<td colspan="3">合并表头</td>' in html
    assert "<td>A</td><td>B</td><td>C</td>" in html


def test_table_vertical_merge_docx_vmerge():
    """cell_rowspans: [[2, 1], [0, 1]] 导出 DOCX 时应生成 w:vMerge restart/continue 且不重复写入被吞并格文字。"""
    from docx.oxml.ns import qn

    tables = json.dumps([{
        "placeholder": "⟦T1⟧",
        "rows": 2,
        "cols": 2,
        "cells": [["类别", "项目一"], ["不应重复", "项目二"]],
        "cell_spans": [[1, 1], [1, 1]],
        "cell_rowspans": [[2, 1], [0, 1]],
    }], ensure_ascii=False)
    rows = [_row("⟦T1⟧", tables_json=tables)]
    body = render_docx({"name": "测试", "answer_display_mode": "per_question"}, rows)

    doc = Document(BytesIO(body))
    tbl = doc.tables[0]
    trs = tbl._tbl.findall(qn("w:tr"))
    top_vmerge = trs[0].findall(qn("w:tc"))[0].find(f".//{qn('w:vMerge')}")
    bot_vmerge = trs[1].findall(qn("w:tc"))[0].find(f".//{qn('w:vMerge')}")
    assert top_vmerge is not None and top_vmerge.get(qn("w:val")) == "restart"
    assert bot_vmerge is not None and bot_vmerge.get(qn("w:val")) in (None, "continue")
    assert tbl.rows[0].cells[0].text == "类别"
    assert "不应重复" not in tbl.rows[0].cells[0].text
    assert tbl.rows[0].cells[1].text == "项目一"
    assert tbl.rows[1].cells[1].text == "项目二"


def test_table_vertical_merge_pdf_rowspan():
    """cell_rowspans 导出 PDF HTML 时应输出 rowspan='2' 且跳过 rowspan=0 的被吞并单元格。"""
    from paper_splitter.exporters.pdf import _render_html

    tables = json.dumps([{
        "placeholder": "⟦T1⟧",
        "rows": 2,
        "cols": 2,
        "cells": [["类别", "项目一"], ["不应重复", "项目二"]],
        "cell_spans": [[1, 1], [1, 1]],
        "cell_rowspans": [[2, 1], [0, 1]],
    }], ensure_ascii=False)
    rows = [_row("⟦T1⟧", tables_json=tables)]
    html = _render_html({"name": "测试"}, rows, effective_mode="per_question")
    assert '<td rowspan="2">类别</td>' in html
    assert "<td>项目一</td>" in html
    assert "<td>项目二</td>" in html
    assert "不应重复" not in html

