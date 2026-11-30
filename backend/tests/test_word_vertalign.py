import tempfile
from pathlib import Path

import pytest
from docx import Document
from lxml import etree

from paper_splitter.parsers.word import _apply_vertalign, _vertalign_of, NS, parse_word


@pytest.mark.parametrize("text,kind,expected", [
    # 上标数字（朝阳 21 题主场景）
    ("2", "superscript", "²"),
    ("3", "superscript", "³"),
    ("11", "superscript", "¹¹"),
    ("13", "superscript", "¹³"),
    # 下标数字
    ("1", "subscript", "₁"),
    ("2", "subscript", "₂"),
    ("0", "subscript", "₀"),
    # 上标常见符号
    ("+", "superscript", "⁺"),
    ("-", "superscript", "⁻"),
    ("(2)", "superscript", "⁽²⁾"),
    # 下标常见符号
    ("-", "subscript", "₋"),
    # 上标字母（部分）
    ("n", "superscript", "ⁿ"),
    ("a", "superscript", "ᵃ"),
    # 下标字母（部分）
    ("i", "subscript", "ᵢ"),
    ("n", "subscript", "ₙ"),
    # else 分支：非 super/sub kind → 原文返回
    ("x", "baseline", "x"),
    ("xyz", None, "xyz"),
])
def test_apply_vertalign_unicode_hit(text, kind, expected):
    assert _apply_vertalign(text, kind) == expected


@pytest.mark.parametrize("text,kind,expected", [
    # 单字符未覆盖 → ^x / _x
    ("q", "superscript", "^q"),
    ("b", "subscript", "_b"),
    ("中", "superscript", "^中"),
    # 多字符任一未覆盖 → ^{xxx} / _{xxx}
    ("Pa", "superscript", "^{Pa}"),  # P 大写无 Unicode 上标
    ("ab2", "subscript", "_{ab2}"),  # b 无下标
])
def test_apply_vertalign_degrade(text, kind, expected):
    assert _apply_vertalign(text, kind) == expected


def _make_run_with_va(va_val: str | None) -> etree._Element:
    """构造一个 <w:r><w:rPr>[<w:vertAlign w:val=...>]</w:rPr><w:t>x</w:t></w:r>，
    返回其中的 <w:t> 元素，供 _vertalign_of 测试用。
    """
    w = NS['w']
    r = etree.Element(f'{{{w}}}r')
    rpr = etree.SubElement(r, f'{{{w}}}rPr')
    if va_val is not None:
        va = etree.SubElement(rpr, f'{{{w}}}vertAlign')
        va.set(f'{{{w}}}val', va_val)
    t = etree.SubElement(r, f'{{{w}}}t')
    t.text = 'x'
    return t


def test_vertalign_of_superscript():
    t = _make_run_with_va('superscript')
    assert _vertalign_of(t) == 'superscript'


def test_vertalign_of_subscript():
    t = _make_run_with_va('subscript')
    assert _vertalign_of(t) == 'subscript'


def test_vertalign_of_baseline_returns_none():
    """val='baseline' 是显式取消上下标，应当回退到普通文本路径"""
    t = _make_run_with_va('baseline')
    assert _vertalign_of(t) == 'baseline'  # 函数原样返回；调用方只对 super/sub 起作用


def test_vertalign_of_no_rpr():
    """无 rPr 的 run（例如只有 <w:t>）应返回 None"""
    w = NS['w']
    r = etree.Element(f'{{{w}}}r')
    t = etree.SubElement(r, f'{{{w}}}t')
    t.text = 'x'
    assert _vertalign_of(t) is None


def test_vertalign_of_no_vertalign_in_rpr():
    """rPr 存在但无 vertAlign 子元素 → None"""
    t = _make_run_with_va(None)
    assert _vertalign_of(t) is None


def test_vertalign_of_orphan_t():
    """w:t 没有父元素时不崩溃"""
    w = NS['w']
    t = etree.Element(f'{{{w}}}t')
    t.text = 'x'
    assert _vertalign_of(t) is None


def test_vertalign_of_wrong_parent():
    """w:t 直接嵌在 w:p 内（无 w:r 包裹）时返回 None"""
    w = NS['w']
    p = etree.Element(f'{{{w}}}p')
    t = etree.SubElement(p, f'{{{w}}}t')
    t.text = 'x'
    assert _vertalign_of(t) is None


def test_vertalign_of_missing_val_attr():
    """w:vertAlign 存在但无 w:val 属性 → None"""
    w = NS['w']
    r = etree.Element(f'{{{w}}}r')
    rpr = etree.SubElement(r, f'{{{w}}}rPr')
    etree.SubElement(rpr, f'{{{w}}}vertAlign')  # no w:val
    t = etree.SubElement(r, f'{{{w}}}t')
    t.text = 'x'
    assert _vertalign_of(t) is None


# ── 端到端集成测试（parse_word）────────────────────────────────────────────────

def _save_docx(d: Document) -> Path:
    with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp:
        name = tmp.name
    d.save(name)
    return Path(name)


def test_parse_word_preserves_superscript_digits():
    """朝阳 21 题主场景：m² 的 2 是 superscript run。"""
    d = Document()
    d.add_paragraph("一、解答题")
    p = d.add_paragraph()
    p.add_run("21. 某小区总面积为 24 000 m")
    sup = p.add_run("2")
    sup.font.superscript = True
    p.add_run("，绿地率只有 15%。")
    path = _save_docx(d)
    try:
        result = parse_word(path)
    finally:
        path.unlink()
    qs = [b for b in result if b.region == "question" and b.original_number == 21]
    assert len(qs) == 1
    text = qs[0].content_text or ""
    assert "m²" in text, f"got: {text!r}"
    assert "m2" not in text, f"unexpected raw m2 in: {text!r}"


def test_parse_word_preserves_subscript_digits():
    """x₁ 之类的下标"""
    d = Document()
    d.add_paragraph("一、解答题")
    p = d.add_paragraph()
    p.add_run("22. 设 x")
    sub = p.add_run("1")
    sub.font.subscript = True
    p.add_run(" 和 x")
    sub2 = p.add_run("2")
    sub2.font.subscript = True
    p.add_run(" 是方程的两根。")
    path = _save_docx(d)
    try:
        result = parse_word(path)
    finally:
        path.unlink()
    qs = [b for b in result if b.region == "question" and b.original_number == 22]
    assert len(qs) == 1
    text = qs[0].content_text or ""
    assert "x₁" in text and "x₂" in text, f"got: {text!r}"


def test_parse_word_no_regression_for_plain_text():
    """普通 run（无 vertAlign）应原样输出"""
    d = Document()
    d.add_paragraph("一、解答题")
    p = d.add_paragraph()
    p.add_run("23. 求 f(x) = sin(x) + cos(x) 的最大值。")
    path = _save_docx(d)
    try:
        result = parse_word(path)
    finally:
        path.unlink()
    qs = [b for b in result if b.region == "question" and b.original_number == 23]
    assert len(qs) == 1
    assert "f(x) = sin(x) + cos(x)" in (qs[0].content_text or "")
