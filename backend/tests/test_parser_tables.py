"""parser 识别 docx 里 <w:tbl>,插 ⟦T1⟧ 占位符,存 tables 元数据。"""
from pathlib import Path
from docx import Document
from lxml import etree
from paper_splitter.parsers.word import parse_word

_M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"


def _make_omath(text: str) -> etree._Element:
    omath = etree.Element(f"{{{_M_NS}}}oMath", nsmap={"m": _M_NS})
    r = etree.SubElement(omath, f"{{{_M_NS}}}r")
    t = etree.SubElement(r, f"{{{_M_NS}}}t")
    t.text = text
    return omath


def _make_docx_with_table(path: Path) -> None:
    """三道题,第 1 题题面后跟一张 2x3 表。"""
    d = Document()
    d.add_paragraph("1. 如下表所示,求平均数。")
    t = d.add_table(rows=2, cols=3)
    t.rows[0].cells[0].text = "数据"
    t.rows[0].cells[1].text = "10"
    t.rows[0].cells[2].text = "20"
    t.rows[1].cells[0].text = "频次"
    t.rows[1].cells[1].text = "3"
    t.rows[1].cells[2].text = "5"
    d.add_paragraph("假设独立同分布。")
    d.add_paragraph("2. 第二题题干。")
    d.add_paragraph("3. 第三题题干。")
    d.save(path)


def test_parser_extracts_table(tmp_path):
    docx = tmp_path / "paper.docx"
    _make_docx_with_table(docx)
    blocks = parse_word(docx)

    q1 = next(b for b in blocks if b.region == "question" and b.original_number == 1)
    assert "⟦T1⟧" in q1.content_text, f"q1 content_text 应有占位符,实际:{q1.content_text!r}"
    assert len(q1.tables) == 1, f"应该有 1 张表,实际 {len(q1.tables)}"
    table = q1.tables[0]
    assert table["rows"] == 2
    assert table["cols"] == 3
    assert table["cells"][0] == ["数据", "10", "20"]
    assert table["cells"][1] == ["频次", "3", "5"]
    assert table["xml"].startswith("<w:tbl") or "tbl" in table["xml"]
    # 表格应当在题干文字之后、"假设独立同分布" 之前 (按文档顺序)
    pos_t1 = q1.content_text.find("⟦T1⟧")
    pos_assume = q1.content_text.find("假设独立同分布")
    assert 0 <= pos_t1 < pos_assume


def test_parser_table_cell_formulas_are_preserved(tmp_path):
    doc = Document()
    doc.add_paragraph("1. 题目含表格公式。")
    t = doc.add_table(rows=2, cols=2)
    t.rows[0].cells[0].text = "类别"
    t.rows[0].cells[1].text = "数值"
    t.rows[1].cells[0].text = "A类"
    t.rows[1].cells[1].text = ""
    t.rows[1].cells[1].paragraphs[0]._element.append(_make_omath("x"))
    doc.add_paragraph("2. 第二题。")
    doc.add_paragraph("3. 第三题。")
    docx = tmp_path / "paper.docx"
    doc.save(docx)

    blocks = parse_word(docx, out_dir=tmp_path / "out")

    q1 = next(b for b in blocks if b.region == "question" and b.original_number == 1)
    assert len(q1.formulas) == 1
    assert q1.formulas[0]["kind"] == "omml"
    assert q1.tables[0]["cells"][1][1] == "⟦F1⟧"


def test_parser_table_horizontal_merges_preserve_colspan(tmp_path):
    doc = Document()
    doc.add_paragraph("1. 题目含横向合并表格。")
    t = doc.add_table(rows=2, cols=4)
    t.rows[0].cells[0].text = "类型"
    merged = t.rows[0].cells[1].merge(t.rows[0].cells[2])
    merged.text = "合并项"
    t.rows[0].cells[3].text = "末项"
    for i, val in enumerate(("项目", "A", "B", "C")):
        t.rows[1].cells[i].text = val
    doc.add_paragraph("2. 第二题。")
    doc.add_paragraph("3. 第三题。")
    docx = tmp_path / "paper.docx"
    doc.save(docx)

    blocks = parse_word(docx, out_dir=tmp_path / "out")

    q1 = next(b for b in blocks if b.region == "question" and b.original_number == 1)
    table = q1.tables[0]
    assert table["cells"][0] == ["类型", "合并项", "末项"]
    assert table["cell_spans"][0] == [1, 2, 1]
    assert table["cols"] == 4


def test_parser_table_outside_block_dropped(tmp_path):
    """没题号识别前出现的表 (考生须知样的) 直接丢,不崩。"""
    d = Document()
    # 表先,再题
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text = "考生须知"
    t.rows[0].cells[1].text = "本试卷..."
    d.add_paragraph("1. 第一题。")
    d.add_paragraph("2. 第二题。")
    d.add_paragraph("3. 第三题。")
    docx = tmp_path / "paper.docx"
    d.save(docx)
    blocks = parse_word(docx)
    qs = [b for b in blocks if b.region == "question"]
    assert len(qs) == 3
    for q in qs:
        assert not q.tables, "题外的表不应被任何题块吃掉"


def test_parser_table_with_single_paren_number_outside_block_dropped(tmp_path):
    """只有一个 （N） 编号的孤立表不是选择题大表,仍按题外表丢弃。"""
    d = Document()
    t = d.add_table(rows=2, cols=2)
    t.rows[0].cells[0].text = "说明"
    t.rows[0].cells[1].text = "分值"
    t.rows[1].cells[0].text = "（1）只是一个编号"
    t.rows[1].cells[1].text = "5"
    d.add_paragraph("1. 第一题。")
    d.add_paragraph("2. 第二题。")
    d.add_paragraph("3. 第三题。")
    docx = tmp_path / "paper.docx"
    d.save(docx)

    blocks = parse_word(docx)

    qs = [b for b in blocks if b.region == "question"]
    assert len(qs) == 3
    assert all("只是一个编号" not in q.content_text for q in qs)


def _make_docx_with_standalone_question_table(path: Path) -> None:
    """选择题整体在孤立表格中,且正文没有 arabic_dot 题号。"""
    d = Document()
    d.add_paragraph("一、选择题")
    t = d.add_table(rows=9, cols=2)
    for i, n in enumerate((1, 2, 3)):
        base = i * 3
        merged = t.rows[base].cells[0].merge(t.rows[base].cells[1])
        merged.text = f"（{n}）第{n}题题干"
        t.rows[base + 1].cells[0].text = "（A）选项A"
        t.rows[base + 1].cells[1].text = "（B）选项B"
        t.rows[base + 2].cells[0].text = "（C）选项C"
        t.rows[base + 2].cells[1].text = "（D）选项D"
    d.add_paragraph("第二部分")
    d.add_paragraph("（4）表格后的题")
    d.save(path)


def test_parser_extracts_standalone_question_table(tmp_path):
    docx = tmp_path / "paper.docx"
    _make_docx_with_standalone_question_table(docx)

    blocks = parse_word(docx)

    questions = [b for b in blocks if b.region == "question" and b.type == "structured"]
    assert [b.original_number for b in questions] == [1, 2, 3, 4]
    assert "第1题题干" in questions[0].content_text
    assert "（A）选项A" in questions[0].content_text
    assert "（D）选项D" in questions[0].content_text
    assert "第2题题干" not in questions[0].content_text
    assert questions[1].content_text.startswith("（2）第2题题干")


def test_parser_table_vertical_merge_extracts_rowspans(tmp_path):
    """含 <w:vMerge w:val='restart'/> 与 <w:vMerge/> 的表格应准确输出 cell_rowspans；普通表不破坏旧结构。"""
    doc = Document()
    doc.add_paragraph("1. 题目含纵向合并表格。")
    t = doc.add_table(rows=2, cols=2)
    t.cell(0, 0).text = "类别"
    t.cell(0, 1).text = "项目一"
    t.cell(1, 0).text = ""
    t.cell(1, 1).text = "项目二"
    # 合并第 0 列第 0-1 行（生成 vMerge restart / continue）
    t.cell(0, 0).merge(t.cell(1, 0))
    doc.add_paragraph("2. 第二题。")
    doc.add_paragraph("3. 第三题。")
    docx = tmp_path / "vmerge.docx"
    doc.save(docx)

    blocks = parse_word(docx, out_dir=tmp_path / "out")
    q1 = next(b for b in blocks if b.region == "question" and b.original_number == 1)
    table = q1.tables[0]
    assert table["rows"] == 2
    assert table["cols"] == 2
    assert table["cell_rowspans"] == [[2, 1], [0, 1]]

