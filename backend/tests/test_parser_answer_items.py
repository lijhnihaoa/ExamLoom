import tempfile
from pathlib import Path
from docx import Document
from paper_splitter.parsers.word import parse_word


def _make_docx_with_answer_table(tmp_path: Path, rows_cols: list[list[str]]) -> Path:
    """构造一个 docx,包含题目区若干题 + 答案区首段'参考答案' + 2×N 答案表。"""
    doc = Document()
    for i in range(1, 4):
        doc.add_paragraph(f"{i}. 题目{i}正文")
    doc.add_paragraph("参考答案")
    doc.add_paragraph("一、选择题")  # 触发 answer_region 后的 section 标题
    tbl = doc.add_table(rows=len(rows_cols), cols=len(rows_cols[0]))
    for r, row in enumerate(rows_cols):
        for c, val in enumerate(row):
            tbl.rows[r].cells[c].text = val
    fp = tmp_path / "a.docx"
    doc.save(str(fp))
    return fp


def test_parser_recognizes_answer_table(tmp_path):
    fp = _make_docx_with_answer_table(tmp_path, [
        ["题号", "1", "2", "3", "4"],
        ["答案", "A", "C", "D", "B"],
    ])
    blocks = parse_word(fp, out_dir=tmp_path / "out")
    answer_groups = [b for b in blocks if b.region == "answer" and b.answer_items]
    assert len(answer_groups) == 1
    assert answer_groups[0].answer_items == [
        {"num": 1, "content_text": "A"},
        {"num": 2, "content_text": "C"},
        {"num": 3, "content_text": "D"},
        {"num": 4, "content_text": "B"},
    ]
    # 原表格内容也要保留,因为展示区仍按 ⟦T1⟧ 渲染
    assert "⟦T1⟧" in answer_groups[0].content_text
    assert len(answer_groups[0].tables) == 1


def test_answer_table_row_order_reversed(tmp_path):
    """题号行在下、答案行在上也要识别。"""
    fp = _make_docx_with_answer_table(tmp_path, [
        ["答案", "A", "C", "D"],
        ["题号", "1", "2", "3"],
    ])
    blocks = parse_word(fp, out_dir=tmp_path / "out")
    groups = [b for b in blocks if b.answer_items]
    assert len(groups) == 1
    assert groups[0].answer_items[0] == {"num": 1, "content_text": "A"}


def test_non_answer_region_table_not_recognized(tmp_path):
    """题目区里的 2×N 表(比如题目带数据表)不能被当成答案表。"""
    doc = Document()
    doc.add_paragraph("1. 下表显示若干学生成绩:")
    tbl = doc.add_table(rows=2, cols=4)
    vals = [["题号", "张", "李", "王"], ["答案", "90", "85", "70"]]
    for r, row in enumerate(vals):
        for c, val in enumerate(row):
            tbl.rows[r].cells[c].text = val
    fp = tmp_path / "q.docx"
    doc.save(str(fp))
    blocks = parse_word(fp, out_dir=tmp_path / "out")
    # 全部 block 都不应有 answer_items (因为还没进 answer region)
    assert all(not b.answer_items for b in blocks)


def test_answer_paragraph_paren_form(tmp_path):
    """形态②:（ 1 ）A	（ 2 ）D	（ 3 ）B	（ 4 ）A	（ 5 ）B 段落。"""
    doc = Document()
    doc.add_paragraph("1. 题目1")
    doc.add_paragraph("2. 题目2")
    doc.add_paragraph("3. 题目3")
    doc.add_paragraph("参考答案")
    doc.add_paragraph("一、选择题")
    doc.add_paragraph("（ 1 ）A\t（ 2 ）D\t（ 3 ）B\t（ 4 ）A\t（ 5 ）B")
    fp = tmp_path / "p.docx"
    doc.save(str(fp))
    blocks = parse_word(fp, out_dir=tmp_path / "out")
    groups = [b for b in blocks if b.answer_items]
    assert len(groups) == 1
    nums = [i["num"] for i in groups[0].answer_items]
    assert nums == [1, 2, 3, 4, 5]
    assert groups[0].answer_items[0]["content_text"] == "A"
    assert groups[0].answer_items[1]["content_text"] == "D"


def test_paren_form_nonsequential_numbers_rejected(tmp_path):
    """（1）略 （5）见上 （20）分析 — 数字跳跃大, 不识别为答案组。"""
    doc = Document()
    for i in range(1, 4):
        doc.add_paragraph(f"{i}. 题目{i}")
    doc.add_paragraph("参考答案")
    doc.add_paragraph("（1）略（5）见上（20）分析略")
    fp = tmp_path / "j.docx"
    doc.save(str(fp))
    blocks = parse_word(fp, out_dir=tmp_path / "out")
    groups = [b for b in blocks if b.answer_items]
    assert len(groups) == 0


def test_paren_form_content_text_preserved(tmp_path):
    """识别为答案组后,content_text 必须保留原段落文本 (用于展示区渲染)。"""
    doc = Document()
    for i in range(1, 4):
        doc.add_paragraph(f"{i}. 题目{i}")
    doc.add_paragraph("参考答案")
    doc.add_paragraph("（1）A（2）B（3）C（4）D")
    fp = tmp_path / "c.docx"
    doc.save(str(fp))
    blocks = parse_word(fp, out_dir=tmp_path / "out")
    groups = [b for b in blocks if b.answer_items]
    assert len(groups) == 1
    # 原文应保留(可能归一化,但核心字符应在)
    assert "（1）" in groups[0].content_text
    assert "（4）" in groups[0].content_text


def test_answer_paragraph_dot_form(tmp_path):
    """形态③:9.a(a+2)(a-2)  10.x≥3  11.(-3,-4)  12.x=1  13.130"""
    doc = Document()
    for i in range(1, 9):
        doc.add_paragraph(f"{i}. 题目{i}")
    doc.add_paragraph("参考答案")
    doc.add_paragraph("二、填空题")
    doc.add_paragraph("9.a(a+2)(a-2)  10.x≥3  11.(-3,-4)  12.x=1  13.130")
    fp = tmp_path / "d.docx"
    doc.save(str(fp))
    blocks = parse_word(fp, out_dir=tmp_path / "out")
    groups = [b for b in blocks if b.answer_items]
    assert len(groups) == 1
    nums = [i["num"] for i in groups[0].answer_items]
    assert nums == [9, 10, 11, 12, 13]


def test_answer_region_section_headers_are_dropped(tmp_path):
    """答案区里的分节标题不应拼进前一个答案块。"""
    doc = Document()
    for i in range(1, 4):
        doc.add_paragraph(f"{i}. 题目{i}")
    doc.add_paragraph("参考答案")
    doc.add_paragraph("（1）A（2）B（3）C")
    doc.add_paragraph("二、填空题（共5小题，每小题5分）")
    doc.add_paragraph("（4）D（5）E（6）F")
    doc.add_paragraph("三、解答题（共6小题，共85分）")
    doc.add_paragraph("7.解：略")
    fp = tmp_path / "headers.docx"
    doc.save(str(fp))

    blocks = parse_word(fp, out_dir=tmp_path / "out")

    answers = [b for b in blocks if b.region == "answer"]
    joined = "\n".join(b.content_text for b in answers)
    assert "填空题" not in joined
    assert "解答题" not in joined
    groups = [b for b in answers if b.answer_items]
    assert [[i["num"] for i in g.answer_items] for g in groups] == [[1, 2, 3], [4, 5, 6]]


def test_dot_form_not_triggered_on_single_solution(tmp_path):
    """回归:'17.解：' 这种解答题开头不能被误识别为答案组。"""
    doc = Document()
    for i in range(1, 17):
        doc.add_paragraph(f"{i}. 题目{i}")
    doc.add_paragraph("参考答案")
    doc.add_paragraph("三、解答题")
    doc.add_paragraph("17.解：设 x = 1，")
    doc.add_paragraph("原式 = 2。")
    fp = tmp_path / "s.docx"
    doc.save(str(fp))
    blocks = parse_word(fp, out_dir=tmp_path / "out")
    groups = [b for b in blocks if b.answer_items]
    assert len(groups) == 0  # 仅 1 条不成组


def test_dot_form_reject_noncontinuous_numbers(tmp_path):
    """跳号(3, 7, 12)不识别,防误伤。"""
    doc = Document()
    doc.add_paragraph("1. 题目1")
    doc.add_paragraph("参考答案")
    doc.add_paragraph("正文")
    doc.add_paragraph("3.a  7.b  12.c")
    fp = tmp_path / "j.docx"
    doc.save(str(fp))
    blocks = parse_word(fp, out_dir=tmp_path / "out")
    groups = [b for b in blocks if b.answer_items]
    assert len(groups) == 0


def test_answer_table_multi_row_pairs(tmp_path):
    """形态①扩展:朝阳填空答案是 4×5(题号/答案/题号/答案 交替),要全部识别。"""
    fp = _make_docx_with_answer_table(tmp_path, [
        ["题号", "9", "10", "11", "12"],
        ["答案", "x≥0", "m(m-2)²", "0,1", "3"],
        ["题号", "13", "14", "15", "16"],
        ["答案", "55", "4", "16π", "426"],
    ])
    blocks = parse_word(fp, out_dir=tmp_path / "out")
    groups = [b for b in blocks if b.answer_items]
    assert len(groups) == 1
    nums = [i["num"] for i in groups[0].answer_items]
    assert nums == [9, 10, 11, 12, 13, 14, 15, 16]
    items = {i["num"]: i["content_text"] for i in groups[0].answer_items}
    assert items[9] == "x≥0"
    assert items[16] == "426"
