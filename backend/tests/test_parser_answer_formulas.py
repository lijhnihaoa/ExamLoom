"""验证答案块保留公式。

用 lxml 直接往 docx 段落 / 答案表 cell 注入 <m:oMath> 节点,验证
parser 输出 answer_items[i].content_text 含 ⟦F{n}⟧ 占位符。
"""
from pathlib import Path

from docx import Document
from lxml import etree

from paper_splitter.parsers.word import parse_word


_M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _make_omath(text: str) -> etree._Element:
    """构造一个最小 <m:oMath><m:r><m:t>text</m:t></m:r></m:oMath> 节点。"""
    omath = etree.Element(f"{{{_M_NS}}}oMath", nsmap={"m": _M_NS})
    r = etree.SubElement(omath, f"{{{_M_NS}}}r")
    t = etree.SubElement(r, f"{{{_M_NS}}}t")
    t.text = text
    return omath


def _make_w_run(text: str) -> etree._Element:
    """构造一个 <w:r><w:t xml:space='preserve'>text</w:t></w:r>。"""
    r = etree.Element(f"{{{_W_NS}}}r", nsmap={"w": _W_NS})
    t = etree.SubElement(r, f"{{{_W_NS}}}t")
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t.text = text
    return r


def test_paren_answer_with_omath_keeps_formula_placeholder(tmp_path):
    """段落 ② 形态：（1）x F²（2）y（3）z（4）w → answer_items[0].content_text 含 ⟦F1⟧。"""
    doc = Document()
    for i in range(1, 4):
        doc.add_paragraph(f"{i}. 题目{i}正文")
    doc.add_paragraph("参考答案")
    doc.add_paragraph("一、选择题")

    # 答案段：用 lxml 直接构造段内 [文本"（1）x ", oMath, 文本"（2）y（3）z（4）w"]
    p = doc.add_paragraph()
    p_elem = p._element
    p_elem.append(_make_w_run("（1）x"))
    p_elem.append(_make_omath("²"))
    p_elem.append(_make_w_run("（2）y（3）z（4）w"))

    fp = tmp_path / "a.docx"
    doc.save(str(fp))

    blocks = parse_word(fp, out_dir=tmp_path / "out")
    answer_groups = [b for b in blocks if b.region == "answer" and b.answer_items]
    assert len(answer_groups) == 1, "应识别出 1 个段落答案组"

    items = answer_groups[0].answer_items
    assert len(items) == 4
    assert items[0]["num"] == 1
    # 关键断言:item 1 的 content_text 含 ⟦F1⟧ 占位符
    assert "⟦F1⟧" in items[0]["content_text"]
    # 其他 item 不应带公式占位符
    for it in items[1:]:
        assert "⟦F" not in it["content_text"]

    # 块级 formulas 应有 1 个 OMML 公式
    assert len(answer_groups[0].formulas) == 1
    assert answer_groups[0].formulas[0]["kind"] == "omml"
    # 块级 content_text 也应含 ⟦F1⟧（保持原行为）
    assert "⟦F1⟧" in answer_groups[0].content_text


def test_dot_answer_with_omath_keeps_formula_placeholder(tmp_path):
    """段落 ③ 形态：1.x F² 2.y 3.z → answer_items[0].content_text 含 ⟦F1⟧。"""
    doc = Document()
    for i in range(1, 4):
        doc.add_paragraph(f"{i}. 题目{i}正文")
    doc.add_paragraph("参考答案")
    doc.add_paragraph("一、解答题")

    p = doc.add_paragraph()
    p_elem = p._element
    p_elem.append(_make_w_run("1.x"))
    p_elem.append(_make_omath("²"))
    p_elem.append(_make_w_run(" 2.y 3.z"))

    fp = tmp_path / "d.docx"
    doc.save(str(fp))

    blocks = parse_word(fp, out_dir=tmp_path / "out")
    answer_groups = [b for b in blocks if b.region == "answer" and b.answer_items]
    assert len(answer_groups) == 1
    items = answer_groups[0].answer_items
    assert len(items) == 3
    assert items[0]["num"] == 1
    assert "⟦F1⟧" in items[0]["content_text"]
    for it in items[1:]:
        assert "⟦F" not in it["content_text"]
    assert len(answer_groups[0].formulas) == 1
    assert answer_groups[0].formulas[0]["kind"] == "omml"


def test_paren_answer_without_formula_unchanged(tmp_path):
    """退化保护：原本无公式的段落 ② 形态行为不变。"""
    doc = Document()
    for i in range(1, 4):
        doc.add_paragraph(f"{i}. 题目{i}正文")
    doc.add_paragraph("参考答案")
    doc.add_paragraph("一、选择题")
    doc.add_paragraph("（1）A （2）C （3）D （4）B")

    fp = tmp_path / "b.docx"
    doc.save(str(fp))

    blocks = parse_word(fp, out_dir=tmp_path / "out")
    groups = [b for b in blocks if b.answer_items]
    assert len(groups) == 1
    items = groups[0].answer_items
    assert items[0] == {"num": 1, "content_text": "A"}
    assert items[1] == {"num": 2, "content_text": "C"}
    # 不应有任何公式占位符
    for it in items:
        assert "⟦F" not in it["content_text"]
    assert len(groups[0].formulas) == 0


def test_answer_table_cell_with_omath_keeps_formula_placeholder(tmp_path):
    """答案表 cell 内的 OMML 公式：answer_items[1].content_text 含 ⟦F{n}⟧。"""
    doc = Document()
    for i in range(1, 4):
        doc.add_paragraph(f"{i}. 题目{i}正文")
    doc.add_paragraph("参考答案")
    doc.add_paragraph("一、选择题")

    # 2x4 答案表：题号行 [题号, 1, 2, 3]，答案行 [答案, A, B+OMML, C]
    tbl = doc.add_table(rows=2, cols=4)
    nums = ["题号", "1", "2", "3"]
    answers = ["答案", "A", "B", "C"]
    for c, val in enumerate(nums):
        tbl.rows[0].cells[c].text = val
    for c, val in enumerate(answers):
        tbl.rows[1].cells[c].text = val

    # 在 ans 行第 2 个 cell（即 num=2 对应的 answer cell）追加一个 <m:oMath>
    cell = tbl.rows[1].cells[2]
    # python-docx 的 cell.text 写入会创建 <w:p><w:r><w:t>B</w:t></w:r></w:p>
    # 在该段落的 <w:p> 末尾追加 oMath
    p_elem = cell.paragraphs[0]._element
    p_elem.append(_make_omath("²"))

    fp = tmp_path / "c.docx"
    doc.save(str(fp))

    blocks = parse_word(fp, out_dir=tmp_path / "out")
    answer_groups = [b for b in blocks if b.region == "answer" and b.answer_items]
    assert len(answer_groups) == 1
    items = answer_groups[0].answer_items
    assert len(items) == 3
    assert items[0] == {"num": 1, "content_text": "A"}
    # 关键:num=2 的答案 cell 含公式占位符
    assert items[1]["num"] == 2
    assert "⟦F1⟧" in items[1]["content_text"]
    assert items[2] == {"num": 3, "content_text": "C"}

    # 块级 formulas 应有 1 个 OMML 公式
    assert len(answer_groups[0].formulas) == 1
    assert answer_groups[0].formulas[0]["kind"] == "omml"


def test_answer_table_cell_multi_paragraph_keeps_newline(tmp_path):
    """答案表 cell 含多段 <w:p> 时,paragraph 间用 \\n 拼接(与旧 cell.text 行为一致)。"""
    doc = Document()
    for i in range(1, 4):
        doc.add_paragraph(f"{i}. 题目{i}正文")
    doc.add_paragraph("参考答案")
    doc.add_paragraph("一、解答题")

    tbl = doc.add_table(rows=2, cols=4)
    nums = ["题号", "1", "2", "3"]
    answers = ["答案", "A", "B", "C"]
    for c, val in enumerate(nums):
        tbl.rows[0].cells[c].text = val
    for c, val in enumerate(answers):
        tbl.rows[1].cells[c].text = val

    # 给 num=2 的 ans cell 追加一个第二段 "para2"
    cell = tbl.rows[1].cells[2]
    cell.add_paragraph("para2")

    fp = tmp_path / "multi.docx"
    doc.save(str(fp))

    blocks = parse_word(fp, out_dir=tmp_path / "out")
    answer_groups = [b for b in blocks if b.region == "answer" and b.answer_items]
    assert len(answer_groups) == 1
    items = answer_groups[0].answer_items
    assert items[1]["num"] == 2
    # 多段拼接:首段 "B" + \n + 第二段 "para2"
    assert items[1]["content_text"] == "B\npara2"
