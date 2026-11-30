"""Strip leading whitespace / question-number prefix from content_text.

数据层 Block.content_json 不动；这两个函数只在展示出口（API
给前端组卷区 + export 渲染）调用：

- strip_leading_number: 去掉首行与 original_number 等值的题号前缀
- strip_line_leading_ws: 去掉每行行首空白（半角/全角空格/tab）
  —— 行内空白保留，避免破坏 "(A) ①  (B) ②" 这种选项对齐
"""

_LEADING_WS = " 　\t"  # 半角空格 / 全角空格 / tab


def strip_line_leading_ws(text: str | None) -> str | None:
    if text is None or text == "":
        return text
    lines = text.split("\n")
    return "\n".join(line.lstrip(_LEADING_WS) for line in lines)
_SUFFIXES_AFTER_N = (".", "．", "、", ")", "）")


def strip_leading_number(text: str | None, original_number: int | None) -> str | None:
    if text is None or text == "":
        return text
    if original_number is None:
        return text

    # 1) 跳过前导空白
    i = 0
    while i < len(text) and text[i] in _LEADING_WS:
        i += 1
    rest = text[i:]

    n = str(original_number)

    # 2) 两类前缀:
    #    (a) <n> 后跟单一分隔符 (".", "．", "、", ")", "）")  ——  形如 "5．" "12、" "3)"
    #    (b) <n> 被一对括号包住 ("(<n>)", "（<n>）")           ——  形如 "(5)" "（5）"
    #    注意 (a) 中的 ")" "）" 是"题号 + 收尾右括号"; (b) 是"开括号 + 题号 + 收尾右括号"
    consumed = 0
    for sep in _SUFFIXES_AFTER_N:
        cand = n + sep
        if rest.startswith(cand):
            consumed = len(cand)
            break
    if consumed == 0:
        for left, right in (("(", ")"), ("（", "）")):
            cand = left + n + right
            if rest.startswith(cand):
                consumed = len(cand)
                break

    if consumed == 0:
        return text

    # 3) 跳过前缀 + 紧跟的空白
    j = i + consumed
    while j < len(text) and text[j] in _LEADING_WS:
        j += 1
    return text[j:]
