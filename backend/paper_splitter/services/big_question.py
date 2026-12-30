"""判定 question 块是否为"大题"(需要学生答题空白)。

规则与 frontend/src/utils/bigQuestion.ts 对齐:
- section_header / choice / fill 块: 非大题
- answer slot: 非大题
- 若该 paper_id 在 answer_groups 中有条目: 严格按 original_number 是否出现在
  answer_item_nums 判定(original_number=None 保守视为大题)
- 若该 paper_id 没有任何 answer_groups 且 content_text 非空: 识别明显四选一选项
  或纯填空横线(无小问/求证/解：)判定为客观题返回 False
- 其他情况: original_number=None 时保守视为大题, 否则视为大题。

仅供学生版导出 / 组卷区学生版预览使用。
"""
import re
from dataclasses import dataclass

_CHOICE_OPT_A_RE = re.compile(
    r'(?:^|[\s（(])[AＡ][\.．、）)]|(?:^|\n)[ \t\u3000\u00a0]*[AＡ]\s+\S'
)
_CHOICE_OPT_B_RE = re.compile(
    r'(?:^|[\s（(])[BＢ][\.．、）)]|(?:^|\n)[ \t\u3000\u00a0]*[BＢ]\s+\S'
)
_CHOICE_OPT_C_RE = re.compile(
    r'(?:^|[\s（(])[CＣ][\.．、）)]|(?:^|\n)[ \t\u3000\u00a0]*[CＣ]\s+\S'
)
_FILL_BLANK_RE = re.compile(r'(?:_{3,}|＿{3,})')
_SUB_OR_PROOF_RE = re.compile(r'(?:[（(]\s*1\s*[）)]|求证|解\s*[:：])')


@dataclass
class AnswerGroupForCheck:
    paper_id: str
    answer_item_nums: list[int]


def _looks_like_objective_text(text: str) -> bool:
    if (
        _CHOICE_OPT_A_RE.search(text)
        and _CHOICE_OPT_B_RE.search(text)
        and _CHOICE_OPT_C_RE.search(text)
    ):
        return True
    if _FILL_BLANK_RE.search(text) and not _SUB_OR_PROOF_RE.search(text):
        return True
    return False


def is_big_question(
    *,
    slot: str,
    block_type: str,
    paper_id: str,
    original_number: int | None,
    answer_groups: list[AnswerGroupForCheck],
    content_text: str | None = None,
    paired_block_id: str | None = None,
) -> bool:
    if slot != "question":
        return False
    if block_type in ("section_header", "choice", "fill"):
        return False
    # 同卷多部分重新编号时，已配对独立解答块或含小问/求证特征的解答题优先判为大题
    if paired_block_id:
        return True
    if content_text and _SUB_OR_PROOF_RE.search(content_text) and not _looks_like_objective_text(content_text):
        return True
    paper_groups = [g for g in answer_groups if g.paper_id == paper_id]
    if not paper_groups:
        if content_text and _looks_like_objective_text(content_text):
            return False
        return True
    if original_number is None:
        return True
    for g in paper_groups:
        if original_number in g.answer_item_nums:
            return False
    return True
