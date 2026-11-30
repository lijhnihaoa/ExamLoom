"""回归测试: paren_scope='main' 卷子里大题内部"（N）" 子小问段落
不应被误识别为新主题号切块。

典型场景(2026 延庆一模):大题用"（21）"作主题号(paren_scope='main')
内部子小问也用"（1）（2）..."编号,某些段落开头就是"（2）...":

  （21）（共15分）
  ...
  证明：（1）数列⟦F⟧中删去 ...   ← (1) 不在段首,不会被误识为题号
  ...
  （2）分析中间的数列⟦F⟧是 ...   ← (2) 在段首,被 parser 误识为 main 题号 = 2

旧 parser 把"（2）..."切成独立 block original_number=2,跟选择题第 2 题撞号,
组卷区按 original_number 匹配时把这段大题答案接到了选择题第 2 题答案后面。

修复后:detect 给出的 main 题号若小于等于 current block 的 original_number,
视为子小问延续,附加到 current 而不是切新块。
"""
from __future__ import annotations
import tempfile
from pathlib import Path

from docx import Document

from paper_splitter.parsers.word import parse_word


def _build_min_docx_with_paren_main_scope_and_internal_subq(out_path: Path) -> None:
    """构造最小复现 docx:
    - 全卷用"（N）" 主题号(让 _detect_paren_scope 判 'main')
    - 答案区 (21) 题内部段落开头有"（2）" 子小问
    """
    doc = Document()
    # 题目区: (1)(2)(3) 三道题让 _detect_paren_scope 判定 main, 且 q_order >= 3
    # 让"参考答案" marker 生效
    doc.add_paragraph("（1）已知集合 A = ...，则 AB")
    doc.add_paragraph("（A）{x | x>0}  （B）{x | x<0}  （C）∅  （D）R")
    doc.add_paragraph("（2）复数 z 满足 (1+i)z+2=i,则 z 位于")
    doc.add_paragraph("（A）第一象限  （B）第二象限")
    doc.add_paragraph("（3）随机抽取一个样本...")
    doc.add_paragraph("（A）1  （B）2")
    # 大题 (21)
    doc.add_paragraph("（21）已知数列 {a_n},...")
    # 答案区分隔
    doc.add_paragraph("参考答案")
    # 选择题答案块
    doc.add_paragraph("（1）D    （2）B    （3）A")
    # 大题 (21) 答案
    doc.add_paragraph("（21）（共15分）")
    doc.add_paragraph("证明：（1）数列删去两项后...")  # 内部 (1) 不在段首
    # 关键: 段首就是"（2）" 子小问,paren_scope='main' 下旧 parser 会切新块
    doc.add_paragraph("（2）分析中间的数列是可分数列.")
    doc.add_paragraph("上述数列共有若干项,将数列写成下述形式...")
    doc.save(str(out_path))


def test_internal_subq_paren_not_split_as_new_main_block(tmp_path):
    """大题 (21) 内部段落开头的"（2）" 应附加到 current,不切新块。"""
    docx = tmp_path / "min.docx"
    _build_min_docx_with_paren_main_scope_and_internal_subq(docx)

    blocks = parse_word(docx, out_dir=None)

    # 验证 paren_scope 判定为 main(题目区 (1)(2)(3) 都是大题)
    q_blocks = [b for b in blocks if b.region == "question"]
    assert any(b.original_number == 1 for b in q_blocks), "题目区应有大题 1"
    assert any(b.original_number == 21 for b in q_blocks), "题目区应有大题 21"

    a_blocks = [b for b in blocks if b.region == "answer"]

    # 关键断言 1: 答案区里不能有 original_number=2 且内容是"分析中间的数列" 的独立块
    bad = [b for b in a_blocks
           if b.original_number == 2 and "分析中间的数列" in (b.content_text or "")]
    assert not bad, (
        f"答案区里 original_number=2 的块不应包含 (21) 题的'分析中间的数列' 内容,"
        f"实际找到 {len(bad)} 个: {[b.content_text[:60] for b in bad]}"
    )

    # 关键断言 2: (21) 题答案块应包含"分析中间的数列" 内容(合并进来了)
    blk_21 = [b for b in a_blocks if b.original_number == 21]
    assert blk_21, "答案区应有 original_number=21 的块"
    assert "分析中间的数列" in (blk_21[0].content_text or ""), (
        f"(21) 题答案块应吸收掉子小问段落,实际内容: "
        f"{(blk_21[0].content_text or '')[:300]!r}"
    )

    # 关键断言 3: 答案区 original_number 序列不能倒退
    prev_max = 0
    for b in a_blocks:
        if b.original_number is None:
            continue
        assert b.original_number > prev_max, (
            f"答案区 block original_number 倒退: "
            f"order={b.order_in_region} num={b.original_number} prev_max={prev_max}"
        )
        prev_max = b.original_number
