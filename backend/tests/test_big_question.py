"""is_big_question 判定: question 块的 original_number 是否在 same paper_id
的 answer_groups answer_items 中出现; 没出现的 question 视为大题, 学生版下要留空白。"""
import pytest
from paper_splitter.services.big_question import (
    AnswerGroupForCheck, is_big_question,
)


GROUPS = [
    AnswerGroupForCheck(paper_id="P1", answer_item_nums=[1, 2, 3, 8]),
    AnswerGroupForCheck(paper_id="P2", answer_item_nums=[1, 2]),
]


@pytest.mark.parametrize("slot, btype, paper_id, num, expected", [
    # 同 paper 有匹配 num: 选择/填空, 非大题
    ("question", "structured", "P1", 1, False),
    ("question", "structured", "P1", 8, False),
    # 同 paper 无匹配 num: 大题
    ("question", "structured", "P1", 16, True),
    ("question", "structured", "P1", 22, True),
    # 不同 paper 有匹配 num: 仍是大题(不串台)
    ("question", "structured", "P3", 1, True),
    # image 块 + 有匹配: 非大题
    ("question", "image", "P1", 2, False),
    # image 块 + 无匹配: 大题
    ("question", "image", "P1", 99, True),
    # section_header 永不留空白
    ("question", "section_header", "P1", None, False),
    ("question", "section_header", "P1", 1, False),
    # answer slot 永不留空白
    ("answer", "structured", "P1", 1, False),
    # original_number=None: 大题(保守)
    ("question", "structured", "P1", None, True),
    ("question", "image", "P1", None, True),
])
def test_is_big_question(slot, btype, paper_id, num, expected):
    assert is_big_question(
        slot=slot, block_type=btype, paper_id=paper_id,
        original_number=num, answer_groups=GROUPS,
    ) == expected


@pytest.mark.parametrize("btype, paper_id, num, text, expected", [
    # 明确标记为 choice / fill 的块一律非大题（含散题集和无答案组）
    ("choice", "SCRATCH", None, "下列说法正确的是", False),
    ("choice", "P3", 1, "1. 选 A", False),
    ("fill", "SCRATCH", None, "请填 ____", False),
    ("fill", "P3", 10, "10. 结果是 ____", False),
    # 无该 paper_id 答案组时，按 content_text 识别客观选择题
    ("structured", "P_NO_AG", 1, "已知 x=1。\nA. 1  B. 2  C. 3  D. 4", False),
    ("structured", "P_NO_AG", None, "选一项：\nA．甲\nB．乙\nC．丙\nD．丁", False),
    ("structured", "P_NO_AG", 2, "选（A）1 （B）2 （C）3", False),
    ("structured", "P_NO_AG", 3, "选：\nA 1\nB 2\nC 3", False),
    # 无该 paper_id 答案组时，仅含填空横线且无小问/求证/解：
    ("structured", "P_NO_AG", 12, "若 x=1，则 x+1=____。", False),
    ("structured", "P_NO_AG", 13, "结果是＿＿＿＿。", False),
    # 含填空横线但有小问/求证/解：仍是大题
    ("structured", "P_NO_AG", 17, "如图，填 ____。\n（1）求证：AB=CD。", True),
    ("structured", "P_NO_AG", 18, "已知 ____，解：x=1。", True),
    # 几何题含点 A、B、C（非选择题选项格式）不得误判为选择题
    ("structured", "P_NO_AG", 21, "如图，点 A (1, 0)，点 B (0, 1)，点 C (-1, 0)，求面积。", True),
    # 已有该 paper_id 的答案组时，严格按 answer_item_nums 判定
    ("structured", "P1", 16, "已知 x=1。\nA. 1  B. 2  C. 3  D. 4", True),
])
def test_is_big_question_objective_exclusion(btype, paper_id, num, text, expected):
    assert is_big_question(
        slot="question", block_type=btype, paper_id=paper_id,
        original_number=num, answer_groups=GROUPS, content_text=text,
    ) == expected


def test_is_big_question_renumbered_essay_overrides_colliding_answer_group():
    """同卷多部分重新从 1 编号时，已配对独立解答块或含小问/求证的解答题不得被误判为客观题。"""
    assert is_big_question(
        slot="question",
        block_type="structured",
        paper_id="P1",
        original_number=1,
        answer_groups=GROUPS,
        content_text="已知函数 f(x)=x^2。",
        paired_block_id="ans_1",
    ) is True
    assert is_big_question(
        slot="question",
        block_type="structured",
        paper_id="P1",
        original_number=1,
        answer_groups=GROUPS,
        content_text="如图，三角形 ABC 中：\n（1）求证：AB=CD。",
        paired_block_id=None,
    ) is True
    # 仍含完整选择题 A/B/C 选项的块不因出现（1）误判为大题
    assert is_big_question(
        slot="question",
        block_type="structured",
        paper_id="P1",
        original_number=1,
        answer_groups=GROUPS,
        content_text="下列说法：\nA. （1）正确\nB. （2）正确\nC. （3）正确",
        paired_block_id=None,
    ) is False

