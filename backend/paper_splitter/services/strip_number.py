"""Strip leading whitespace / question-number prefix from content_text.

数据层 Block.content_json 不动；这两个函数只在展示出口（API
给前端组卷区 + export 渲染）调用：

- strip_leading_number: 去掉首行与 original_number 等值的题号前缀
- strip_line_leading_ws: 去掉每行行首空白（半角/全角空格/tab/NBSP）
  —— 行内空白保留，避免破坏 "(A) ①  (B) ②" 这种选项对齐
"""
import re

_LEADING_WS = " 　\t\u00a0"  # 半角空格 / 全角空格 / tab / NBSP
_WS_PATTERN = r"[ 　\t\u00a0]*"


def strip_line_leading_ws(text: str | None) -> str | None:
    if text is None or text == "":
        return text
    lines = text.split("\n")
    return "\n".join(line.lstrip(_LEADING_WS) for line in lines)


def strip_leading_number(text: str | None, original_number: int | None) -> str | None:
    if text is None or text == "":
        return text
    if original_number is None:
        return text

    n = re.escape(str(original_number))
    # 与 question_numbers.yaml 对齐，支持三类前缀（含前导/中间/尾随空白与 NBSP）：
    # (a) <n> + 可选空白 + 分隔符 (".", "．", "、", ")", "）")
    # (b) 开括号 + 可选空白 + <n> + 可选空白 + 闭括号（支持半全角混配）
    # (c) 中文题号 "第 <n> 题/道" + 可选冒号/点号/顿号
    pat = (
        rf"^{_WS_PATTERN}(?:"
        rf"{n}{_WS_PATTERN}[\.．、\)）]"
        rf"|[（\(]{_WS_PATTERN}{n}{_WS_PATTERN}[）\)]"
        rf"|第{_WS_PATTERN}{n}{_WS_PATTERN}[题道](?:{_WS_PATTERN}[:：\.．、])?"
        rf"){_WS_PATTERN}"
    )
    m = re.match(pat, text)
    if m is None:
        return text
    return text[m.end():]
