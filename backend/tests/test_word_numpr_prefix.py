"""回归测试：从 Word 自动编号列表 <w:numPr> 还原主题号。

海淀 2025 初三二模 docx 中题 4/14/15/16/18/21 走 <w:pPr><w:numPr> 自动编号:
题号 "N." 不在 <w:t> 文本里, 由 numbering.xml 的 <w:start w:val="N"/> 渲染。
Parser 在段落入口处合成 "N. " 前缀注入 inline, 让后续 detect 命中主题号。

合成的三重门限:
1. displayed_num >= 2     -- 排除 start=1 的章节标题
2. displayed_num > max_main_seen -- 排除 start=1 子小问后续出现
3. 段文本不已经匹配主题号 regex -- 避免双重前缀
"""
from __future__ import annotations
from lxml import etree

from paper_splitter.parsers.word import _maybe_synthesize_numpr_prefix

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _make_p(numid: str | None, ilvl: int = 0) -> etree._Element:
    """构造带或不带 numPr 的 <w:p> element。"""
    if numid is None:
        xml = f'<w:p xmlns:w="{W_NS}"><w:r><w:t>some text</w:t></w:r></w:p>'
    else:
        xml = (
            f'<w:p xmlns:w="{W_NS}">'
            f'<w:pPr><w:numPr>'
            f'<w:ilvl w:val="{ilvl}"/>'
            f'<w:numId w:val="{numid}"/>'
            f'</w:numPr></w:pPr>'
            f'<w:r><w:t>some text</w:t></w:r>'
            f'</w:p>'
        )
    return etree.fromstring(xml)


def test_合成_海淀_题4_disp4_should_synthesize():
    """numId=48 start=4 第一次出现 → "4. " (符合三重门限)。"""
    p = _make_p("48", ilvl=0)
    num_map = {"48": {0: 4}}
    counters: dict = {}
    prefix = _maybe_synthesize_numpr_prefix(
        p, num_map, counters, max_main_seen=3, seg_text="如图，在△ABC中...", paren_scope="sub",
    )
    assert prefix == "4. "
    assert counters == {("48", 0): 1}


def test_合成_海淀_题14_题15_共享_numId():
    """numId=59 start=14 出现两次, 第 1/2 次应合成 "14. " "15. "。"""
    num_map = {"59": {0: 14}}
    counters: dict = {}
    p1 = _make_p("59", ilvl=0)
    pre1 = _maybe_synthesize_numpr_prefix(
        p1, num_map, counters, max_main_seen=13, seg_text="不透明袋子...", paren_scope="sub",
    )
    assert pre1 == "14. "
    p2 = _make_p("59", ilvl=0)
    pre2 = _maybe_synthesize_numpr_prefix(
        p2, num_map, counters, max_main_seen=14, seg_text="如图，正方形ABCD...", paren_scope="sub",
    )
    assert pre2 == "15. "


def test_拒绝_disp1_章节标题():
    """numId=67 start=1, "选择题（共16分）" 段文本看着像题号也不该合成 (disp<2)。"""
    p = _make_p("67", ilvl=0)
    num_map = {"67": {0: 1}}
    counters: dict = {}
    prefix = _maybe_synthesize_numpr_prefix(
        p, num_map, counters, max_main_seen=0,
        seg_text="选择题 （共16分，每题2分）", paren_scope="sub",
    )
    assert prefix is None


def test_拒绝_disp_倒退_子小问():
    """子小问 numId=61 start=1, 第二次出现 disp=2, 但在 28 题都识完后再出现 → max_main_seen=28, disp≤max → 拒绝。"""
    p = _make_p("61", ilvl=0)
    num_map = {"61": {0: 1}}
    counters = {("61", 0): 1}  # 模拟已经出现过一次
    prefix = _maybe_synthesize_numpr_prefix(
        p, num_map, counters, max_main_seen=28,
        seg_text="经研究发现，在此实验条件下...", paren_scope="sub",
    )
    assert prefix is None


def test_拒绝_段文本已含主题号_避免双重前缀():
    """段首已经匹配题号 regex (例如手写 '5. ...'), 不该再合成 '4. '。"""
    p = _make_p("48", ilvl=0)
    num_map = {"48": {0: 4}}
    counters: dict = {}
    prefix = _maybe_synthesize_numpr_prefix(
        p, num_map, counters, max_main_seen=3,
        seg_text="5. 若 a=b, 则代数式...", paren_scope="sub",
    )
    assert prefix is None


def test_拒绝_非顶层_ilvl():
    """子小问通常 ilvl=1+, 不该被当主题号合成 (只看 ilvl=0)。"""
    p = _make_p("99", ilvl=1)
    num_map = {"99": {0: 1, 1: 1}}
    counters: dict = {}
    prefix = _maybe_synthesize_numpr_prefix(
        p, num_map, counters, max_main_seen=10, seg_text="子小问内容", paren_scope="sub",
    )
    assert prefix is None


def test_拒绝_段无_numPr():
    """普通段(无 numPr) 不动 counter, 返回 None。"""
    p = _make_p(None)
    num_map = {"48": {0: 4}}
    counters: dict = {}
    prefix = _maybe_synthesize_numpr_prefix(
        p, num_map, counters, max_main_seen=3, seg_text="普通段落", paren_scope="sub",
    )
    assert prefix is None
    assert counters == {}


def test_拒绝_numId_未在_num_map():
    """numbering.xml 里没记录该 numId 时 start 默认 1, disp=1 → 拒绝。"""
    p = _make_p("9999", ilvl=0)
    num_map: dict = {}  # 空 map
    counters: dict = {}
    prefix = _maybe_synthesize_numpr_prefix(
        p, num_map, counters, max_main_seen=0, seg_text="text", paren_scope="sub",
    )
    assert prefix is None
