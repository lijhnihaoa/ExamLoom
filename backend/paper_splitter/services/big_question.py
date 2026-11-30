"""判定 question 块是否为"大题"(需要学生答题空白)。

规则与 frontend/src/utils/bigQuestion.ts 对齐:
- section_header 块: 非大题
- answer slot: 非大题
- original_number=None: 视为大题(识别失败时保守留空白, 比漏留好)
- 其他 question: 在 same paper_id 的 answer_groups 里能找到 original_number
  对应的 answer_item.num → 选择/填空, 非大题; 否则视为大题。

仅供学生版导出 / 组卷区学生版预览使用。
"""
from dataclasses import dataclass


@dataclass
class AnswerGroupForCheck:
    paper_id: str
    answer_item_nums: list[int]


def is_big_question(
    *,
    slot: str,
    block_type: str,
    paper_id: str,
    original_number: int | None,
    answer_groups: list[AnswerGroupForCheck],
) -> bool:
    if slot != "question":
        return False
    if block_type == "section_header":
        return False
    if original_number is None:
        return True
    for g in answer_groups:
        if g.paper_id != paper_id:
            continue
        if original_number in g.answer_item_nums:
            return False
    return True
