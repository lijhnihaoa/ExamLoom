"""单测 compute_display_numbers — 与 frontend/src/utils/__tests__/displayNumbers.test.ts
的 12 个 case 一一对应。"""
import pytest
from paper_splitter.services.display_numbers import DisplayNumberRow, compute_display_numbers


def q(id: str, paired: str | None = None) -> DisplayNumberRow:
    """question 行 helper。"""
    return DisplayNumberRow(slot="question", block_id=id, paired_block_id=paired)


def a(id: str, paired: str | None) -> DisplayNumberRow:
    """answer 行 helper。"""
    return DisplayNumberRow(slot="answer", block_id=id, paired_block_id=paired)


def test_single_question_no_answer():
    """1. 单 question, 无 answer → [1]"""
    assert compute_display_numbers([q("a")]) == [1]


def test_multiple_questions_sequence():
    """2. 多 question 顺序 → [1, 2, 3]"""
    assert compute_display_numbers([q("a"), q("b"), q("c")]) == [1, 2, 3]


def test_question_plus_paired_answer():
    """3. question + paired answer 共享题号 → [1, 1]"""
    rows = [
        q("qa", "aa"),
        a("aa", "qa"),
    ]
    assert compute_display_numbers(rows) == [1, 1]


def test_multiple_pairs():
    """4. 多对配对 → [1, 1, 2, 2]"""
    rows = [
        q("q1", "a1"),
        a("a1", "q1"),
        q("q2", "a2"),
        a("a2", "q2"),
    ]
    assert compute_display_numbers(rows) == [1, 1, 2, 2]


def test_question_repeated_twice_independent_numbers():
    """5. question 重复加 2 次, 各自独立题号 → [1, 2]（核心 bug 复现）"""
    rows = [
        q("q1"),   # 题1
        q("q1"),   # 题2 (同 block, 但显示号不同)
    ]
    assert compute_display_numbers(rows) == [1, 2]


def test_question_repeated_3x_answer_repeated_3x():
    """6. question 重复 3 次, answer 也重复 3 次, 按出现顺序对应 → [1, 1, 2, 2, 3, 3]"""
    rows = [
        q("q1", "a1"),   # 题1
        a("a1", "q1"),   # 答1
        q("q1", "a1"),   # 题2 (重复)
        a("a1", "q1"),   # 答2 (重复)
        q("q1", "a1"),   # 题3 (重复)
        a("a1", "q1"),   # 答3 (重复)
    ]
    assert compute_display_numbers(rows) == [1, 1, 2, 2, 3, 3]


def test_question_repeated_but_only_one_answer():
    """7. question 重复但只有一个 answer, answer 贴第一个 question → [1, 2, 1]"""
    rows = [
        q("q1", "a1"),   # 题1
        q("q1", "a1"),   # 题2
        a("a1", "q1"),   # 答? -> 应当为 1 (第一个未消费 question 号)
    ]
    assert compute_display_numbers(rows) == [1, 2, 1]


def test_one_question_two_answers_clamp():
    """8. question 1 个但 answer 有 2 个, 越界 clamp 到最后一个 q → [1, 1, 1]"""
    rows = [
        q("q1", "a1"),   # 题1
        a("a1", "q1"),   # 答1
        a("a1", "q1"),   # 多余 answer -> clamp 到题1
    ]
    assert compute_display_numbers(rows) == [1, 1, 1]


def test_orphan_answer_fallback():
    """9. 孤儿 answer (paired=None 或 unknown) 走 fallback 独立计数 → [1, 1, 2]"""
    rows = [
        q("q1"),               # 题1
        a("orphan", None),     # 答1 (fallback)
        a("also", "unknown"),  # 答2 (fallback, paired 找不到)
    ]
    assert compute_display_numbers(rows) == [1, 1, 2]


def test_mixed_ordered_repeated_orphan():
    """10. 混合: 顺序的 question + 顺序的 answer + 重复 + 孤儿 → [1, 1, 2, 3, 3, 1]"""
    rows = [
        q("q1", "a1"),    # 题1
        a("a1", "q1"),    # 答1
        q("q2"),          # 题2
        q("q1", "a1"),    # 题3 (q1 重复)
        a("a1", "q1"),    # 答? -> 题3 (第二个 q1)
        a("orphan", None),# 答 fallback=1
    ]
    assert compute_display_numbers(rows) == [1, 1, 2, 3, 3, 1]


def test_empty_list():
    """11. 空 list → []"""
    assert compute_display_numbers([]) == []


def test_section_header_counts_as_question():
    """12. section_header 类型仍当 question 算 (slot=question) → [1, 2]"""
    rows = [
        q("section"),   # 题1 (section header)
        q("q1"),        # 题2
    ]
    assert compute_display_numbers(rows) == [1, 2]
