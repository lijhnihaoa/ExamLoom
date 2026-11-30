import pytest
from paper_splitter.services.strip_number import strip_line_leading_ws


@pytest.mark.parametrize("text, expected", [
    # 无前导空白：原样
    ("设直线...", "设直线..."),
    # 单行半角空格
    ("    8. 如图...", "8. 如图..."),
    # 单行全角空格
    ("　　设...", "设..."),
    # 单行 tab
    ("\t设...", "设..."),
    # 混合空白
    (" 　\t设...", "设..."),
    # 多行：每行行首空白都剥
    (
        "    8. 如图...\n    ①AE平分∠BAF;\n    ②AE+EF=AF",
        "8. 如图...\n①AE平分∠BAF;\n②AE+EF=AF",
    ),
    # 多行：行内空格保留
    (
        "(A) ①②③      (B) ②③④      (C) ①④",
        "(A) ①②③      (B) ②③④      (C) ①④",
    ),
    # 多行：行首剥、行内保留
    (
        "    (A) ①②③      (B) ②③④\n    (C) ①④      (D) ①②③④",
        "(A) ①②③      (B) ②③④\n(C) ①④      (D) ①②③④",
    ),
    # 空行保留为空行（不变成丢失的换行）
    ("a\n\nb", "a\n\nb"),
    ("a\n   \nb", "a\n\nb"),  # 全空白行变空字符串行
    # 透传：None / 空字符串
    (None, None),
    ("", ""),
    # 末尾不动（不 rstrip）
    ("abc   ", "abc   "),
    # CRLF：保留 \r
    ("  a\r\n  b", "a\r\nb"),  # \r 不是 LEADING_WS，但 split('\n') 后 \r 留在 a 末尾
])
def test_strip_line_leading_ws(text, expected):
    assert strip_line_leading_ws(text) == expected
