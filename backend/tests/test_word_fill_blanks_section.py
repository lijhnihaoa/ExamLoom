"""回归测试: paren_scope='sub' 卷子答案区"二、填空题" section 内的
`（N）...（M）...` 段应被切成独立 answer block 含 answer_items，
避免被吞进上一个 answer block。

典型场景 (2026 东城高三一模 docx)：

    一、选择题（共 10 小题，每小题 4 分，共 40 分）
    （ 1 ）D ... （ 5 ） B
    （ 6 ）A ... （10）B
    二、填空题（共 5 小题，每小题 5 分，共 25 分）
    （11）   （12）（答案不唯一）      ← 只有 2 个 (N)
    （13）√5 2+√3   （14）3/2 5   （15）②③④
    三、解答题（共 6 小题，共 85 分）
    （16）（共13分）...

旧行为:
- `（11）（12）` 段只 2 个 (N)<3 阈值 → fall-through, paren_scope='sub'
  下 detect 返 sub → 段被 append 到上一个 (6-10) answer block, 题 11/12
  在 snapshot 任何位置都不出现
- `（13）（14）（15）` 段 3 个 (N) 满足阈值 → 走 paren group 路径

新行为 (路线 4 section-aware):
- 维护 in_fill_blanks_section 状态(`二、填空题` 开/`三、解答题` 关)
- 该状态 + paren_scope='sub' 时, `（N）...（M）...` 段(≥1 个 (N)) 切成 fill-blank
  answer block, answer_items 含每个 (N) 的题号和内容
"""
from __future__ import annotations
from pathlib import Path

from docx import Document

from paper_splitter.parsers.word import parse_word


def _build_min_sub_docx_with_fill_blanks(out_path: Path) -> None:
    """最小复现 docx (paren_scope='sub' + 填空 section + 多形态 (N) 段)。"""
    doc = Document()
    # 题目区: 用 "1." "2." "3." main 题号触发 paren_scope='sub' 判定
    # q_order >= 3 才让 "参考答案" marker 生效
    doc.add_paragraph("1. 已知集合 A=...，则 AB=")
    doc.add_paragraph("2. 复数 z 满足 (1+i)z+2=i, 则 z 位于")
    doc.add_paragraph("3. 随机抽取一个样本...")
    doc.add_paragraph("11. 某函数最大值为...")
    doc.add_paragraph("13. 已知向量...")
    doc.add_paragraph("16. (共13分) 在△ABC 中...")
    # 答案区
    doc.add_paragraph("参考答案")
    # 选择题答案 (group [1..5], [6..10])
    doc.add_paragraph("一、选择题（共 10 小题，每小题 4 分，共 40 分）")
    doc.add_paragraph("（ 1 ）D    （ 2） A    （ 3 ） D    （ 4）C    （ 5） B")
    doc.add_paragraph("（ 6）A    （ 7） D    （ 8） C    （ 9） B    （10）B")
    # 填空题答案 section: 两段 (N) 段
    doc.add_paragraph("二、填空题（共 5 小题，每小题 5 分，共 25 分）")
    doc.add_paragraph("（11）   （12）（答案不唯一）")  # 仅 2 个 (N), bug 本体
    doc.add_paragraph("（13）√5 2+√3   （14）3/2 5   （15）②③④")  # 3 个 (N)
    # 解答题答案 section: main answer head 模板, 关闭 fill_blanks
    doc.add_paragraph("三、解答题（共 6 小题，共 85 分）")
    doc.add_paragraph("（16）（共13分）解：原式 ...")
    doc.save(str(out_path))


def test_fill_blanks_section_paren_pair_切成_answer_block(tmp_path):
    """`（11）（12）（答案不唯一）` 在填空 section 内应切成 answer block，items 含 11 和 12。"""
    docx = tmp_path / "min.docx"
    _build_min_sub_docx_with_fill_blanks(docx)

    blocks = parse_word(docx, out_dir=None)
    a_blocks = [b for b in blocks if b.region == "answer" and b.answer_items]

    # 找到 11/12 所在 answer block
    blk_11_12 = next(
        (b for b in a_blocks if any(it["num"] == 11 for it in b.answer_items)),
        None,
    )
    assert blk_11_12 is not None, (
        f"应有含 num=11 的 answer block, 现有 answer_items 块: "
        f"{[[it['num'] for it in b.answer_items] for b in a_blocks]}"
    )
    nums = [it["num"] for it in blk_11_12.answer_items]
    assert 11 in nums and 12 in nums, f"应同时含 11 和 12, 实际: {nums}"

    # 题 12 内容应保留 "（答案不唯一）" 文本(regex 容忍 paren 内嵌)
    item12 = next(it for it in blk_11_12.answer_items if it["num"] == 12)
    assert "答案不唯一" in item12["content_text"], (
        f"题 12 content_text 应含 '答案不唯一', 实际: {item12['content_text']!r}"
    )


def test_fill_blanks_section_paren_triple_切成_answer_block(tmp_path):
    """`（13）（14）（15）②③④` 在填空 section 内应切成 answer block，items 含 13/14/15。"""
    docx = tmp_path / "min.docx"
    _build_min_sub_docx_with_fill_blanks(docx)

    blocks = parse_word(docx, out_dir=None)
    a_blocks = [b for b in blocks if b.region == "answer" and b.answer_items]

    blk_13 = next(
        (b for b in a_blocks if any(it["num"] == 13 for it in b.answer_items)),
        None,
    )
    assert blk_13 is not None, (
        f"应有含 num=13 的 answer block, 现有: "
        f"{[[it['num'] for it in b.answer_items] for b in a_blocks]}"
    )
    nums = sorted(it["num"] for it in blk_13.answer_items)
    assert nums == [13, 14, 15], f"应是 [13, 14, 15], 实际: {nums}"


def test_fill_blanks_state_关闭后_main_head_仍正常(tmp_path):
    """`三、解答题` section_header 应关闭 fill_blanks 状态, (16)（共13分） 仍命中 main answer head。"""
    docx = tmp_path / "min.docx"
    _build_min_sub_docx_with_fill_blanks(docx)

    blocks = parse_word(docx, out_dir=None)
    a_blocks = [b for b in blocks if b.region == "answer"]

    blk_16 = [b for b in a_blocks if b.original_number == 16]
    assert blk_16, (
        f"应有 original_number=16 的 main answer block, "
        f"现有: {[(b.original_number, (b.content_text or '')[:40]) for b in a_blocks]}"
    )
    # 16 块 answer_items 应为空 (它是 main answer head 模板, 不是 fill-blank group)
    assert not blk_16[0].answer_items, (
        f"题 16 是 main answer head, 不应有 answer_items: {blk_16[0].answer_items}"
    )
