"""纯文本粘贴的快速分块兜底。

HTML→docx 路径走不通、或粘贴的就是纯文本时调用。
分块逻辑保守：用宽松的题号匹配切分，识别不到题号就视为单题。
"""
import re
from typing import TypedDict


class PasteDraft(TypedDict):
    type: str            # 'choice' | 'fill' | 'essay'
    content_text: str
    stripped_number: str | None


# 大题题号：行首 N. / N、 / N． / （N） / N) 等
_NUMBER_PAT = re.compile(r'(?:^|\n)\s*(?P<num>(?:\d+)\s*(?:[\.．、)）]|$))')

_CHOICE_PAT = re.compile(r'(?<![A-Za-z])A\s*[\.．]\s*.{0,200}?B\s*[\.．]\s*.{0,200}?C\s*[\.．]\s*.{0,200}?D\s*[\.．]?', re.DOTALL)
_FILL_PAT = re.compile(r'_{2,}|（\s{2,}）|\(\s{2,}\)')


def _infer_type(text: str) -> str:
    if _CHOICE_PAT.search(text):
        return "choice"
    if _FILL_PAT.search(text):
        return "fill"
    return "essay"


def _strip_number_prefix(segment: str) -> tuple[str, str | None]:
    """从段落首部剥离题号，返回 (剥完的文本, 剥下的题号 or None)。"""
    m = re.match(r'\s*(\d+\s*[\.．、)）])\s*', segment)
    if not m:
        return segment, None
    return segment[m.end():], m.group(1).strip()


def split_pasted_text(text: str) -> list[PasteDraft]:
    if not text or not text.strip():
        return []

    # 按 _NUMBER_PAT 切；若全文只有 0/1 个题号，整体作单题
    positions = [m.start('num') for m in _NUMBER_PAT.finditer(text)]
    if len(positions) <= 1:
        body, num = _strip_number_prefix(text.strip())
        body = body.strip()
        if not body:
            return []
        return [{"type": _infer_type(body), "content_text": body, "stripped_number": num}]

    # 多题：按题号起始位置切片
    segments: list[str] = []
    for i, start in enumerate(positions):
        end = positions[i + 1] if i + 1 < len(positions) else len(text)
        seg = text[start:end].strip()
        if seg:
            segments.append(seg)

    out: list[PasteDraft] = []
    for seg in segments:
        body, num = _strip_number_prefix(seg)
        body = body.strip()
        if not body:
            continue
        out.append({"type": _infer_type(body), "content_text": body, "stripped_number": num})
    return out
