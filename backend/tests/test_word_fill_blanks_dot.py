"""回归测试: paren_scope='sub' 卷子答案区填空 section 内的
`N．M．...` dot 路径段（题号紧跟全角句点、题号间用制表符/空格分隔）应被切成
独立 answer block 含 answer_items, 而不是被吞进段首题号 block (本次修复)。

典型场景 (2025 海淀初三二模 docx)：

    一、选择题（共 16 分，每题 2 分）
    1 B  2 C  3 B  ... 8 D
    二、填空题（共 16 分，每题 2 分）
    9．   10．答案不唯一，如 2，3              ← 2 个 dot, 全角句点
    11．  12．答案不唯一，如 1，2
    13．50    14．红色                          ← 题号紧接答案再接下题号
    15．   16．（1）不能；（2）4                ← dot + paren 混排, 段首是 dot
    三、解答题（共 68 分, ...）
    17．（本题满分 5 分）解：...

旧行为:
- `9．10．...` 段被 `_PATTERN_DOT` 只接半角 `.` → 0 命中, fall-through
- 段首 detect `9．` → main scope arabic_dot → 起 block 9, 后续 `10．...` 文本
  全部塞进 block 9 的 content_text
- 题 10/12/14/16 在 snapshot 任何位置都不出现, 前端 canvas 看不到这些卡片

新行为 (路线 4·section-aware 扩展到 dot 路径):
- in_fill_blanks_section 状态下走 _parse_dot_answers_loose:
  - regex 接全角 `．` 和半角 `.`
  - 不强求 `\s+\d+\.` lookahead 中的空格 (实际海淀段是制表符, `\s` 命中)
  - 阈值 ≥2 (填空段允许只有 2 题并排)
  - 段首必须 `\d+[．.]` (守卫: 避免误命中解答题正文里的 step 编号)
- `13．50   14．红色` 段切成 [(13, "50"), (14, "红色")]
- `15．⟦F⟧   16．（1）不能；（2）4` 段切成 [(15, finalized), (16, "（1）不能；（2）4")]
"""
from __future__ import annotations
from pathlib import Path

from docx import Document

from paper_splitter.parsers.word import (
    parse_word,
    _parse_dot_answers_loose,
)


# ── 单元测试: _parse_dot_answers_loose ──────────────────────────────────────


def test_loose_接全角句点_两题并排():
    """`9．10．答案不唯一，如 2，3` 两个题号 + 全角句点应切成 [9, 10]。"""
    seg = "9．⟦F1⟧\t\t10．答案不唯一，如 2，3"
    items = _parse_dot_answers_loose(seg, min_count=2)
    nums = [it["num"] for it in items]
    assert nums == [9, 10], f"应切成 [9, 10], 实际: {nums}"


def test_loose_接半角句点_两题并排():
    """半角 `.` 也要接 (与原 PATTERN_DOT 行为兼容)。"""
    seg = "9. ⟦F1⟧  10. 答案不唯一，如 2，3"
    items = _parse_dot_answers_loose(seg, min_count=2)
    nums = [it["num"] for it in items]
    assert nums == [9, 10]


def test_loose_题号紧贴答案紧贴下题号():
    """`13．50\t\t14．红色` 制表符分隔的 dot 段应切成 [(13, '50'), (14, '红色')]。"""
    seg = "13．50\t\t14．红色"
    items = _parse_dot_answers_loose(seg, min_count=2)
    nums = [(it["num"], it["content_text"]) for it in items]
    assert nums == [(13, "50"), (14, "红色")], f"实际: {nums}"


def test_loose_dot_paren_混排_段首dot():
    """`15．⟦F⟧\t\t16．（1）不能；（2）4` 段首 dot, 应切成 [15, 16],
    16 的 content 保留 `（1）不能；（2）4` 文本 (不被误抓成 sub group)。"""
    seg = "15．⟦F1⟧\t\t16．（1）不能；（2）4"
    items = _parse_dot_answers_loose(seg, min_count=2)
    assert [it["num"] for it in items] == [15, 16]
    item16 = next(it for it in items if it["num"] == 16)
    assert "（1）不能" in item16["content_text"], (
        f"题 16 content_text 应保留 paren 文本, 实际: {item16['content_text']!r}"
    )


def test_loose_前导制表符_段首仍然识别():
    """`\\t9．...\\t\\t10．...` 段首有 \\t 前导, lstrip 后段首仍是 dot。"""
    seg = "\t9．⟦F1⟧\t\t10．答案不唯一"
    items = _parse_dot_answers_loose(seg, min_count=2)
    assert [it["num"] for it in items] == [9, 10]


def test_loose_单题号_min2_不命中():
    """阈值 ≥2: 单题号段应返回空, 让 fall-through 走 main 路径。"""
    seg = "17．（本题满分 5 分）"
    items = _parse_dot_answers_loose(seg, min_count=2)
    assert items == []


def test_loose_段首非数字_守卫挡掉():
    """段首不是 `\\d+[．.]` 时不触发, 避免误抓解答题正文里的步骤号。

    `解: 1. 设 x... 2. 由此可得... 3. 故选 A` 段首是 '解'。"""
    seg = "解: 1. 设 x... 2. 由此可得... 3. 故选 A"
    items = _parse_dot_answers_loose(seg, min_count=2)
    assert items == [], f"段首非 dot 不应命中, 实际: {items}"


def test_loose_题号不递增_拒绝():
    """题号必须连续递增 (差 ∈ {1, 2, 3}); 否则拒绝, 避免误抓非答案行。"""
    seg = "1．甲方  3．乙方  9．丙方"  # 1 → 3 → 9, 3→9 差 6 超阈
    items = _parse_dot_answers_loose(seg, min_count=2)
    assert items == [], f"题号跨度过大应拒绝, 实际: {items}"


# ── 集成测试: 最小复现 docx ─────────────────────────────────────────────────


def _build_min_dot_fill_blanks_docx(out_path: Path) -> None:
    """构造 paren_scope='sub' + 填空 section + dot 路径段 的最小 docx。"""
    doc = Document()
    # 题目区: "1." "2." "3." main 题号让 paren_scope='sub', q_order≥3 让答案区生效
    doc.add_paragraph("1. 第一题题目")
    doc.add_paragraph("2. 第二题题目")
    doc.add_paragraph("3. 第三题题目")
    doc.add_paragraph("9. 填空题 1 题面")
    doc.add_paragraph("13. 填空题 N 题面")
    doc.add_paragraph("17. (本题满分 5 分) 解答题题面")
    # 答案区
    doc.add_paragraph("参考答案")
    # 选择题答案 (group [1..8] 满足 ≥3)
    doc.add_paragraph("一、选择题（共 16 分）")
    doc.add_paragraph("1. B  2. C  3. B  4. C  5. A  6. D  7. C  8. D")
    # 填空题答案 section: 多种 dot 形态段
    doc.add_paragraph("二、填空题（共 16 分）")
    doc.add_paragraph("9．x≥1\t\t10．答案不唯一，如 2，3")
    doc.add_paragraph("11．1/(x+1)\t\t12．答案不唯一，如 1，2")
    doc.add_paragraph("13．50\t\t14．红色")
    doc.add_paragraph("15．12\t\t16．（1）不能；（2）4")
    # 解答题答案 section: main answer head 模板, 关闭 fill_blanks
    doc.add_paragraph("三、解答题（共 68 分）")
    doc.add_paragraph("17．（本题满分 5 分）解：原式 = 4.")
    doc.save(str(out_path))


def test_集成_dot_两题段_切成_answer_block_含_items(tmp_path):
    """填空 section 内 `9．...\\t\\t10．...` 段应切成 answer block, items 含 [9, 10]。"""
    docx = tmp_path / "min_dot.docx"
    _build_min_dot_fill_blanks_docx(docx)

    blocks = parse_word(docx, out_dir=None)
    a_blocks = [b for b in blocks if b.region == "answer" and b.answer_items]

    blk_9 = next(
        (b for b in a_blocks if any(it["num"] == 9 for it in b.answer_items)),
        None,
    )
    assert blk_9 is not None, (
        f"应有含 num=9 的 answer block, 现有: "
        f"{[[it['num'] for it in b.answer_items] for b in a_blocks]}"
    )
    nums = sorted(it["num"] for it in blk_9.answer_items)
    assert nums == [9, 10], f"应是 [9, 10], 实际: {nums}"


def test_集成_dot_题号紧贴答案紧贴下题号_切对(tmp_path):
    """`13．50\\t\\t14．红色` 应切成 [(13, '50'), (14, '红色')]。"""
    docx = tmp_path / "min_dot.docx"
    _build_min_dot_fill_blanks_docx(docx)

    blocks = parse_word(docx, out_dir=None)
    a_blocks = [b for b in blocks if b.region == "answer" and b.answer_items]

    blk_13 = next(
        (b for b in a_blocks if any(it["num"] == 13 for it in b.answer_items)),
        None,
    )
    assert blk_13 is not None
    items = {it["num"]: it["content_text"] for it in blk_13.answer_items}
    assert items.get(13) == "50", f"题 13 应是 '50', 实际: {items.get(13)!r}"
    assert items.get(14) == "红色", f"题 14 应是 '红色', 实际: {items.get(14)!r}"


def test_集成_dot_paren_混排段_切对(tmp_path):
    """`15．12\\t\\t16．（1）不能；（2）4` 应切成 [15, 16], 16 的 content 保留 paren。"""
    docx = tmp_path / "min_dot.docx"
    _build_min_dot_fill_blanks_docx(docx)

    blocks = parse_word(docx, out_dir=None)
    a_blocks = [b for b in blocks if b.region == "answer" and b.answer_items]

    blk_15 = next(
        (b for b in a_blocks if any(it["num"] == 15 for it in b.answer_items)),
        None,
    )
    assert blk_15 is not None
    nums = sorted(it["num"] for it in blk_15.answer_items)
    assert nums == [15, 16], f"应是 [15, 16], 实际: {nums}"
    item16 = next(it for it in blk_15.answer_items if it["num"] == 16)
    assert "（1）不能" in item16["content_text"]


def test_集成_dot_fill_blanks_关闭后_main_head_仍正常(tmp_path):
    """`三、解答题` 关闭 fill_blanks 后, `17．（本题满分5分）` 仍命中 main answer head。"""
    docx = tmp_path / "min_dot.docx"
    _build_min_dot_fill_blanks_docx(docx)

    blocks = parse_word(docx, out_dir=None)
    a_blocks = [b for b in blocks if b.region == "answer"]
    blk_17 = [b for b in a_blocks if b.original_number == 17]
    assert blk_17, (
        f"应有 original_number=17 的 main answer block, "
        f"现有: {[(b.original_number, (b.content_text or '')[:30]) for b in a_blocks]}"
    )
    # 17 块不是 fill-blank group, 不应有 answer_items
    assert not blk_17[0].answer_items
