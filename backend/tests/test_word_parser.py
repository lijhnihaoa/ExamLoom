import pytest
from pathlib import Path
from paper_splitter.parsers.word import (
    parse_word,
    is_answer_region_marker,
    _detect_main_answer_head,
)

FIX = Path(__file__).parent / "fixtures" / "papers"


def test_parse_sample_docx():
    result = parse_word(FIX / "sample.docx")
    qs = [b for b in result if b.region == "question" and b.type == "structured"]
    sh = [b for b in result if b.type == "section_header"]
    ans = [b for b in result if b.region == "answer"]
    assert len(qs) == 3 and len(ans) == 3
    assert len(sh) == 2  # "一、选择题..." + "二、解答题..."
    assert qs[0].original_number == 1
    assert ans[0].original_number == 1
    assert "x²" in (qs[0].content_text or "")


@pytest.mark.parametrize("line,expected", [
    ("参考答案", True),
    ("参考答案：", True),
    ("  参考答案  ", True),
    ("答 案", True),
    ("解答", True),
    ("Answer Key", True),
    ("答题说明", False),
    ("将答案填涂在答题卡上", False),
    ("1. 答案是 B", False),
    ("参考答案如下", False),
])
def test_is_answer_region_marker(line, expected):
    assert is_answer_region_marker(line) == expected


from paper_splitter.parsers.word import is_section_header


def test_parse_section_headers_have_correct_metadata():
    result = parse_word(FIX / "sample.docx")
    sh = [b for b in result if b.type == "section_header"]
    assert sh[0].region == "question"
    assert sh[0].original_number is None
    assert "选择题" in (sh[0].content_text or "")
    assert sh[1].region == "question"
    assert "解答题" in (sh[1].content_text or "")


def test_parse_section_headers_only_in_question_region():
    """答案区里就算出现「一、选择题」也不应识别为 section_header"""
    from docx import Document as _Doc
    import tempfile
    d = _Doc()
    d.add_paragraph("一、选择题")
    d.add_paragraph("1. 题1")
    d.add_paragraph("2. 题2")
    d.add_paragraph("3. 题3")
    d.add_paragraph("参考答案")
    d.add_paragraph("一、选择题")  # 答案区里的副本
    d.add_paragraph("1. A")
    d.add_paragraph("2. B")
    d.add_paragraph("3. C")
    with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp:
        d.save(tmp.name)
        tmp_path = Path(tmp.name)
    try:
        result = parse_word(tmp_path)
    finally:
        tmp_path.unlink()
    sh = [b for b in result if b.type == "section_header"]
    assert len(sh) == 1  # 仅题目区那一个
    assert sh[0].region == "question"


def test_preamble_notice_not_parsed_as_questions():
    """「考生须知」前言（标题 + 编号说明项）不应被解析成题块。

    丰台卷开头形如：标题/科目/考生须知/1．…/…/5．…/第一部分/一、选择题/真题。
    须知 5 条说明项形态 `N．…` 酷似题号，历史实现会误切成 num=1~5 题块。
    """
    from docx import Document as _Doc
    import tempfile
    d = _Doc()
    d.add_paragraph("2025北京丰台初三二模")
    d.add_paragraph("数    学")
    d.add_paragraph("考生须知")
    d.add_paragraph("1．本试卷共6页，共两部分，三道大题，28道小题．")
    d.add_paragraph("2．在试卷和答题卡上准确填写学校名称、班级、姓名和考号．")
    d.add_paragraph("3．试题答案一律填涂或书写在答题卡上．")
    d.add_paragraph("第一部分 选择题")
    d.add_paragraph("一、选择题（共16分，每题2分）")
    d.add_paragraph("1. 真正的第一题（    ）")
    d.add_paragraph("2. 真正的第二题（    ）")
    with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp:
        d.save(tmp.name)
        tmp_path = Path(tmp.name)
    try:
        result = parse_word(tmp_path)
    finally:
        tmp_path.unlink()
    # 须知说明项不得出现在任何块里
    for b in result:
        assert "本试卷共6页" not in (b.content_text or "")
        assert "准确填写学校名称" not in (b.content_text or "")
    # 真题应正常解析
    nums = sorted(b.original_number for b in result
                  if b.type == "structured" and b.original_number is not None)
    assert nums == [1, 2]
    # 真题文本对应真题，而非须知项
    q1 = [b for b in result if b.type == "structured" and b.original_number == 1]
    assert "真正的第一题" in (q1[0].content_text or "")


def test_section_header_split_continuation_merged():
    """被断行拆成两段的 section_header 应合并为完整标题。

    海淀卷题目区「三、解答题（共68分…第」与续行「24-26题…第27-28题每题7分)」
    是两个相邻段落；历史实现仅取首段、丢弃续行，导致分节标题不完整。
    """
    from docx import Document as _Doc
    import tempfile
    d = _Doc()
    d.add_paragraph("一、选择题（共16分，每题2分）")
    d.add_paragraph("1. 题1（    ）")
    d.add_paragraph("2. 题2（    ）")
    d.add_paragraph("3. 题3（    ）")
    # 被断行拆开的分节标题：首段未闭合「（」，续段以 ) 补全
    d.add_paragraph("三、解答题（共68分，第17-20题每题5分，第22-23题每题5分，第")
    d.add_paragraph("24-26题每题6分，第27-28题每题7分)")
    d.add_paragraph("解答应写出文字说明、演算步骤或证明过程.")
    d.add_paragraph("17. 计算：1+1.")
    with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp:
        d.save(tmp.name)
        tmp_path = Path(tmp.name)
    try:
        result = parse_word(tmp_path)
    finally:
        tmp_path.unlink()
    sh = [b for b in result if b.type == "section_header"
          and "解答题" in (b.content_text or "")]
    assert len(sh) == 1
    text = sh[0].content_text or ""
    # 续行内容应并入分节标题
    assert "24-26题每题6分" in text
    assert text.rstrip().endswith(")")
    # 续行不得变成独立块，且不得污染后续题块
    for b in result:
        if b is sh[0]:
            continue
        assert "24-26题每题6分" not in (b.content_text or "")
    # 第17题应正常解析
    q17 = [b for b in result if b.type == "structured" and b.original_number == 17]
    assert len(q17) == 1


def test_exam_answer_card_notice_dropped():
    """「考生务必将答案答在答题卡上，在试卷上作答无效」应整段丢弃。

    北京高三二模卷常把该应试提示作为独立段落黏在末题(压轴题)正文尾，
    历史实现把它并入末题 content_text。提示语既非题号也非分节标题，
    应识别为应试噪声整段跳过，不产出块、不并入题块。
    """
    from docx import Document as _Doc
    import tempfile
    d = _Doc()
    d.add_paragraph("一、选择题（共40分）")
    d.add_paragraph("1. 真正第一题（    ）")
    d.add_paragraph("三、解答题")
    d.add_paragraph("21. 压轴题最后一问？说明理由．")
    d.add_paragraph("（考生务必将答案答在答题卡上，在试卷上作答无效）")
    with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp:
        d.save(tmp.name)
        tmp_path = Path(tmp.name)
    try:
        result = parse_word(tmp_path)
    finally:
        tmp_path.unlink()
    # 提示语不得出现在任何块
    for b in result:
        assert "作答无效" not in (b.content_text or "")
        assert "考生务必" not in (b.content_text or "")
    # 末题正常解析，正文保留但不拖着提示语尾巴
    q21 = [b for b in result if b.type == "structured" and b.original_number == 21]
    assert len(q21) == 1
    assert "说明理由" in (q21[0].content_text or "")


@pytest.mark.parametrize("line,expected", [
    # 形态 A：一/二/三 + 顿号/点 + 选择/填空/解答/计算 + 题
    ("一、选择题（共16分，每题2分）", True),
    ("二、填空题（共16分，每题2分）", True),
    ("三、解答题（共68分，第17-19题，每题5分）", True),
    ("四、计算题", True),
    ("一. 选择题", True),
    ("一．选择题", True),
    ("一 、选择题", True),  # 顿号前可有空格
    # 半角顿号 ､ (U+FF64) — 密云卷实际样本
    ("二､填空题：本大题共5小题，每小题5分，共25分.", True),
    # 形态 B：第 + 一/二/三 + 部分
    ("第一部分", True),
    ("第二部分（非选择题  共110分）", True),
    ("第 一 部分 选择题", True),
    # 不应命中
    ("1．选择题 A B C D", False),  # 阿拉伯数字开头不算
    ("一、二", False),  # 没"选择题"等关键词
    ("第一题", False),  # 第x题不是分节
    ("解答应写出文字说明", False),
    ("（一）选择题", False),  # 带括号的形态本期不识别
    ("", False),
])
def test_is_section_header(line, expected):
    assert is_section_header(line) == expected


# ─────────────── _detect_main_answer_head ───────────────

@pytest.mark.parametrize("text,expected", [
    # 形态 A: (N)（共xx分） — 东城高三一模等
    ('（16）（共13分）', 16),
    ('（16）（共13分） 解：（Ⅰ）...', 16),
    ('（21）（共15分）解：', 21),
    # 形态 A 全角空格 / 数字间隔
    ('（ 16 ）（ 共 13 分 ）', 16),
    # 形态 B: N. 【答案】 — 密云高三一模等
    ('17. 【答案】（1）X； （2）Y；（3）Z.', 17),
    ('11. 【答案】4', 11),
    ('11．【答案】4', 11),  # 全角点
    # 形态 C: (N)【答案】 — paren-style + 【答案】
    ('（11）【答案】X', 11),
    # 不命中: sub items collection
    ('（1）A （2）B （3）C （4）C （5）A', None),
    # 不命中: 单 (N) 无 (共xx分) 无【答案】
    ('（13）⟦F1⟧ （14）⟦F2⟧ （15）②③④', None),
    ('（16） 解：', None),
    # 不命中: section header
    ('三、解答题（共 6 小题，共 85 分）', None),
    ('一、选择题', None),
    # 不命中: 普通题干
    ('解：因为 x = 2', None),
    ('', None),
])
def test_detect_main_answer_head(text, expected):
    assert _detect_main_answer_head(text) == expected


def test_pure_formula_paragraph_is_split_as_question(tmp_path):
    """纯公式段落如 `15. <oMath>` 不得因删空占位符导致 arabic_dot 末尾 \\S 失配而漏切题。"""
    from docx import Document as _Doc
    from lxml import etree

    d = _Doc()
    d.add_paragraph("一、解答题")
    d.add_paragraph("14. 普通题")
    p15 = d.add_paragraph("15. ")
    omath = etree.fromstring(
        '<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
        '<m:r><m:t>x+1=0</m:t></m:r></m:oMath>'
    )
    p15._element.append(omath)
    docx_path = tmp_path / "pure_formula_q15.docx"
    d.save(str(docx_path))

    blocks = parse_word(docx_path)
    q_nums = [b.original_number for b in blocks if b.type == "structured"]
    assert q_nums == [14, 15]
    q15 = next(b for b in blocks if b.original_number == 15)
    assert len(q15.formulas) == 1
    assert "⟦F1⟧" in (q15.content_text or "")


def test_detect_paren_scope_skips_preamble_notice(tmp_path):
    """卷首《考生须知》里的 `1．本试卷共8页` 不得把全卷 `（N）` 主题号锁死为 'sub'。"""
    from docx import Document as _Doc
    from paper_splitter.parsers.word import _detect_paren_scope

    d = _Doc()
    d.add_paragraph("2026测试卷")
    d.add_paragraph("考生须知")
    d.add_paragraph("1．本试卷共 8 页，28 道小题。")
    d.add_paragraph("2．答题前填写姓名。")
    d.add_paragraph("一、选择题")
    d.add_paragraph("（1）第一题内容")
    d.add_paragraph("（2）第二题内容")
    docx_path = tmp_path / "paren_with_notice.docx"
    d.save(str(docx_path))

    assert _detect_paren_scope(_Doc(str(docx_path))) == "main"
    blocks = parse_word(docx_path)
    qs = [b for b in blocks if b.type == "structured"]
    assert [b.original_number for b in qs] == [1, 2]


def test_extract_items_from_answer_table_dedups_gridspan_formula(tmp_path):
    """答案表横向合并格 (gridSpan) 内的公式只应提取一次，且列对齐不乱。"""
    from docx import Document as _Doc
    from lxml import etree
    from paper_splitter.parsers.word import _extract_items_from_answer_table

    d = _Doc()
    tbl = d.add_table(rows=2, cols=3)
    tbl.cell(0, 0).text = "题号"
    tbl.cell(0, 1).text = "1"
    tbl.cell(0, 2).text = "2"
    tbl.cell(1, 0).text = "答案"
    # 合并第 2 行第 1、2 列，并在其中放 1 个 OMML 公式
    merged_cell = tbl.cell(1, 1).merge(tbl.cell(1, 2))
    p = merged_cell.paragraphs[0]
    omath = etree.fromstring(
        '<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
        '<m:r><m:t>y=2</m:t></m:r></m:oMath>'
    )
    p._element.append(omath)

    block_formulas: list[dict] = []
    items = _extract_items_from_answer_table(
        tbl._tbl, d, tmp_path, block_formulas,
    )
    assert len(block_formulas) == 1
    assert [it["num"] for it in items] == [1, 2]
    assert items[0]["content_text"] == "⟦F1⟧"
    assert items[1]["content_text"] == "⟦F1⟧"


def test_crop_inline_img_exact_channel_threshold_and_no_deprecation(tmp_path):
    """_crop_inline_img 保留 any(c < threshold) 彩色阈值语义，且不触发 Pillow getdata 弃用警告。"""
    import warnings
    from PIL import Image
    from paper_splitter.parsers.word import _crop_inline_img

    # 纯浅黄色 (255, 255, 200) 的灰度 L≈249 (>240)，但蓝色通道 200 < 240 必须视为非白
    png = tmp_path / "pale_yellow.png"
    img = Image.new("RGB", (100, 100), (255, 255, 255))
    for x in range(40, 60):
        for y in range(40, 60):
            img.putpixel((x, y), (255, 255, 200))
    img.save(png)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        _crop_inline_img(png, None, threshold=240, pad=4)

    dep_warnings = [
        str(w.message) for w in caught
        if issubclass(w.category, DeprecationWarning) and "getdata" in str(w.message)
    ]
    assert dep_warnings == []
    with Image.open(png) as out:
        # 20px 墨迹 + 左右各 4px pad = 28x28
        assert out.size == (28, 28)

    # 全白图不裁切
    white = tmp_path / "white.png"
    Image.new("RGB", (50, 50), (255, 255, 255)).save(white)
    _crop_inline_img(white, None, threshold=240, pad=4)
    with Image.open(white) as out_white:
        assert out_white.size == (50, 50)
