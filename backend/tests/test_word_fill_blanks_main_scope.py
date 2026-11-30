"""回归测试: paren_scope='main' 卷子答案区填空 section 内的
`（N）...（M）...` paren 段(只有 2 个 (N) 的情况)应被切成 answer block 含
answer_items, 而不是被吞进段首题号 block (本次修复扩展 #25)。

已知问题 #25 修了 paren_scope='sub' 卷子(如东城高三一模) 的同形态填空段
(`_parse_paren_answers_loose` + `in_fill_blanks_section`); 但守卫条件里
`paren_scope == 'sub'` 把 paren_scope='main' 卷子挡在外面 -- 这些卷子里
`（N）` 是 main 题号, 段内 2 个 (N) 不满足 `_parse_paren_answers` ≥3 阈值时,
fall-through 到默认 main 题号路径, 段首 `（11）` 起 block 11, 同段后续 `（12）`
被吞进 block 11 content_text。snapshot 表现为 indep=[11, 13, 15, ...] 跳偶数。

典型场景 (2026 海淀/朝阳/西城/东城高三二模 / 平谷高三一模 / 延庆高三一模 docx):

    一、选择题 (10 题)
    （1）A ... （10）A                      ← 10 个 (N), ≥3 阈值满足, group [1..10]
    二、填空题 (5 题)
    （11）⟦F⟧            （12）⟦F⟧          ← 2 个 (N) 段, bug 本体
    （13）⟦F⟧⟦F⟧   （14）⟦F⟧（答案不唯一）   ← 同上
    （15）①④                                ← 1 个 (N) 段, 保持走 main 路径
    三、解答题 (6 题)
    （16）（共14分）...                       ← main answer head

预期新行为:
- in_fill_blanks_section + paren_scope='main' 也调 _parse_paren_answers_loose
- min_count=2 (paren_scope='main' 卷子里 `（15）①④` 应保留 main path,
  避免单题号 (N) 段被切成无意义单题 group)
- (11)(12) / (13)(14) 段切成 fill-blank group, items 含两个题号
- (15) 段保持 main path -> original_number=15, 不切 group
- 延庆 `（11） （12） （13）  （14），` 4 个 (N) 段行为不变 (走原 _parse_paren_answers
  strict 路径, group [11..14]) —— loose path 阈值 2 也能命中, 行为等价
"""
from __future__ import annotations
from pathlib import Path

from docx import Document

from paper_splitter.parsers.word import parse_word


def _build_min_main_scope_docx(out_path: Path) -> None:
    """构造 paren_scope='main' 卷子最小复现 docx。

    关键: 题目区全用 `（N）` main 题号, 不出现 `N.` 形态, 让 _detect_paren_scope
    返回 'main'。
    """
    doc = Document()
    # 题目区 — 全 (N) main, 触发 paren_scope='main'
    doc.add_paragraph("（1）选择题 1 题面")
    doc.add_paragraph("（2）选择题 2 题面")
    doc.add_paragraph("（11）填空题 1 题面")
    doc.add_paragraph("（13）填空题 N 题面")
    doc.add_paragraph("（16）（共14分）解答题题面")
    # 答案区
    doc.add_paragraph("参考答案")
    # 选择题答案 group (1..10), 10 个 (N) 满足 ≥3
    doc.add_paragraph("一、选择题（共 10 小题, 每题 4 分, 共 40 分）")
    doc.add_paragraph(
        "（1）A    （2）B    （3）C    （4）D    （5）A    "
        "（6）B    （7）C    （8）D    （9）A    （10）B"
    )
    # 填空题答案 section: 2 个 (N) 段 (bug 本体) + 单 (N) 段 (边界)
    doc.add_paragraph("二、填空题（共 5 小题, 每题 5 分, 共 25 分）")
    doc.add_paragraph("（11）答 11      （12）答 12")  # 2 个 (N), bug
    doc.add_paragraph("（13）答 13     （14）（答案不唯一）")  # 2 个 (N) + 内嵌 paren
    doc.add_paragraph("（15）①④")  # 单 (N), 应保持 main path
    # 解答题答案 section: main answer head, 关闭 fill_blanks
    doc.add_paragraph("三、解答题（共 6 小题, 共 85 分）")
    doc.add_paragraph("（16）（共14分）解：...")
    doc.save(str(out_path))


def test_main_scope_填空_2_paren_段_切成_group_含items(tmp_path):
    """paren_scope='main' + 填空 section 内 `（11）...（12）...` 段应切成 fill-blank
    answer block, items 含 [11, 12]; 不再被吞进 block 11。"""
    docx = tmp_path / "min_main.docx"
    _build_min_main_scope_docx(docx)

    blocks = parse_word(docx, out_dir=None)
    a_blocks = [b for b in blocks if b.region == "answer" and b.answer_items]

    blk_11_12 = next(
        (b for b in a_blocks if any(it["num"] == 11 for it in b.answer_items)),
        None,
    )
    assert blk_11_12 is not None, (
        f"应有含 num=11 的 fill-blank answer block, 现有 items 块: "
        f"{[[it['num'] for it in b.answer_items] for b in a_blocks]}"
    )
    nums = sorted(it["num"] for it in blk_11_12.answer_items)
    assert nums == [11, 12], f"应是 [11, 12], 实际: {nums}"


def test_main_scope_填空_内嵌paren_答案不唯一_保留(tmp_path):
    """`（13）答13     （14）（答案不唯一）` 段切对后, 题 14 的 content_text
    应保留 '（答案不唯一）' 文本 (用 loose regex 允许 content 内嵌 paren)。"""
    docx = tmp_path / "min_main.docx"
    _build_min_main_scope_docx(docx)

    blocks = parse_word(docx, out_dir=None)
    a_blocks = [b for b in blocks if b.region == "answer" and b.answer_items]

    blk_13 = next(
        (b for b in a_blocks if any(it["num"] == 13 for it in b.answer_items)),
        None,
    )
    assert blk_13 is not None
    nums = sorted(it["num"] for it in blk_13.answer_items)
    assert nums == [13, 14], f"应是 [13, 14], 实际: {nums}"
    item14 = next(it for it in blk_13.answer_items if it["num"] == 14)
    assert "答案不唯一" in item14["content_text"], (
        f"题 14 应保留 '答案不唯一', 实际: {item14['content_text']!r}"
    )


def test_main_scope_单paren段_保持main_path_不切group(tmp_path):
    """`（15）①④` 段只有 1 个 (N), 应保持 main path: original_number=15,
    不切成 single-item group (loose path min_count=2 在 main scope 下生效)。"""
    docx = tmp_path / "min_main.docx"
    _build_min_main_scope_docx(docx)

    blocks = parse_word(docx, out_dir=None)
    a_blocks = [b for b in blocks if b.region == "answer"]

    blk_15 = [b for b in a_blocks if b.original_number == 15]
    assert blk_15, (
        f"应有 original_number=15 的 main answer block, "
        f"现有: {[(b.original_number, (b.content_text or '')[:30]) for b in a_blocks]}"
    )
    # 不应被切成 single-item group (loose path min_count=2 拦下)
    assert not blk_15[0].answer_items, (
        f"题 15 应是 main path block, 不应有 answer_items, "
        f"现有: {blk_15[0].answer_items}"
    )


def test_main_scope_4个paren段_行为不变_仍切group(tmp_path):
    """延庆形态: `（11） （12） （13） （14）` 4 个 (N) 段, 原 _parse_paren_answers
    strict (≥3) 本就抓 group [11..14]; loose path 阈值 2 也命中, 结果等价。
    用单独 docx 模拟延庆形态确认结果未退化。"""
    docx = tmp_path / "min_yanqing.docx"
    doc = Document()
    doc.add_paragraph("（1）题 1")
    doc.add_paragraph("（2）题 2")
    doc.add_paragraph("（11）填空 1 题面")
    doc.add_paragraph("参考答案")
    doc.add_paragraph("一、选择题")
    doc.add_paragraph("（1）A （2）B （3）C （4）D （5）A （6）B")
    doc.add_paragraph("二、填空题")
    doc.add_paragraph("（11）A （12）B （13）C （14）D，E")  # 4 个 (N) 一段, 延庆形态
    doc.add_paragraph("三、解答题")
    doc.add_paragraph("（15）（共13分）解：...")
    doc.save(str(docx))

    blocks = parse_word(docx, out_dir=None)
    a_blocks = [b for b in blocks if b.region == "answer" and b.answer_items]

    blk_11_14 = next(
        (b for b in a_blocks if any(it["num"] == 11 for it in b.answer_items)),
        None,
    )
    assert blk_11_14 is not None
    nums = sorted(it["num"] for it in blk_11_14.answer_items)
    assert nums == [11, 12, 13, 14], f"应是 [11..14], 实际: {nums}"


def test_main_scope_选择题段_仍走原strict_path(tmp_path):
    """选择题答案段(10 个 (N))不在 in_fill_blanks_section 内, loose path 不触发,
    走原 _parse_paren_answers strict ≥3, 切成 group [1..10] 行为不变。"""
    docx = tmp_path / "min_main.docx"
    _build_min_main_scope_docx(docx)

    blocks = parse_word(docx, out_dir=None)
    a_blocks = [b for b in blocks if b.region == "answer" and b.answer_items]
    blk_choice = next(
        (b for b in a_blocks if any(it["num"] == 1 for it in b.answer_items)),
        None,
    )
    assert blk_choice is not None
    nums = sorted(it["num"] for it in blk_choice.answer_items)
    assert nums == list(range(1, 11)), f"选择题 group 应 [1..10], 实际: {nums}"


def test_main_scope_关闭后_main_head_仍正常(tmp_path):
    """`三、解答题` 关闭 fill_blanks 后, `（16）（共14分）` 仍命中 main answer head。"""
    docx = tmp_path / "min_main.docx"
    _build_min_main_scope_docx(docx)

    blocks = parse_word(docx, out_dir=None)
    a_blocks = [b for b in blocks if b.region == "answer"]
    blk_16 = [b for b in a_blocks if b.original_number == 16]
    assert blk_16, (
        f"应有 original_number=16 的 main answer block, "
        f"现有: {[(b.original_number, (b.content_text or '')[:30]) for b in a_blocks]}"
    )
    assert not blk_16[0].answer_items
