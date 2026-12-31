import pytest
from paper_splitter.services.strip_number import strip_leading_number


@pytest.mark.parametrize("text, num, expected", [
    # 各种分隔符
    ("5．设直线 l: y=kx-1...", 5, "设直线 l: y=kx-1..."),
    ("5. (1) A  (2) B", 5, "(1) A  (2) B"),
    ("（5）若 a > 0...", 5, "若 a > 0..."),
    ("(5)abc", 5, "abc"),
    ("12、求证...", 12, "求证..."),
    ("3)选项 A", 3, "选项 A"),
    ("3）选项 A", 3, "选项 A"),
    # 不剥：题号对不上 / 无前缀 / null
    ("设直线...", 5, "设直线..."),
    ("5．...", 7, "5．..."),
    ("5．...", None, "5．..."),
    (None, 5, None),
    ("", 5, ""),
    # 关键边界：original_number=1 不能误剥 12. 中的 1
    ("12. 设...", 1, "12. 设..."),
    # 前导空白
    ("  5．设...", 5, "设..."),
    ("\t5. 设...", 5, "设..."),
    ("　5. 设...", 5, "设..."),  # 全角空格
    # 分隔符后无空格
    ("5.设...", 5, "设..."),
    # 分隔符后有空白（混合半/全角）
    ("5. 　 设...", 5, "设..."),
    # 数字与分隔符间有空白及 NBSP (\u00a0)
    ("5 . 已知", 5, "已知"),
    ("\u00a05\u00a0．\u00a0已知", 5, "已知"),
    # 半全角混配括号与括号内外空白
    ("(5）已知", 5, "已知"),
    ("（5)已知", 5, "已知"),
    ("( 5 ) 已知", 5, "已知"),
    ("（\u00a05\u00a0）\u00a0已知", 5, "已知"),
    # 中文题号前缀
    ("第5题 已知", 5, "已知"),
    ("第 12 道：如图", 12, "如图"),
    ("第3题.设 x", 3, "设 x"),
    ("第12题 设...", 1, "第12题 设..."),
])
def test_strip_leading_number(text, num, expected):
    assert strip_leading_number(text, num) == expected


def test_strip_line_leading_ws_nbsp():
    from paper_splitter.services.strip_number import strip_line_leading_ws
    assert strip_line_leading_ws("\u00a0\u3000 题目\n\u00a0选项") == "题目\n选项"
