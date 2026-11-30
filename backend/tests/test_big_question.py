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
