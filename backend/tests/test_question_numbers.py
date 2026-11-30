import pytest
from paper_splitter.parsers.question_numbers import detect, normalize, QuestionNumber


@pytest.mark.parametrize("line,num,scope", [
    ("1. 已知函数", 1, "main"),
    ("12． 求证",   12, "main"),
    ("3、选择",     3, "main"),
    ("（5）计算",   5, "sub"),
    ("第 7 题",    7, "main"),
    ("第12道题",    12, "main"),
    ("②子题",      2, "sub"),
    ("5\t．实数a，b", 5, "main"),   # Word 常见：数字和分隔符之间有制表符
    ("5 ．实数a", 5, "main"),        # 数字和分隔符之间有空格
])
def test_detect_hits(line, num, scope):
    qn = detect(line)
    assert qn is not None
    assert qn.number == num
    assert qn.scope == scope


@pytest.mark.parametrize("line", [
    "一、大题",
    "A. 选项",
    "正文里的 1. 不算",  # 行首非数字
    "92",                # 裸数字
    "1. ",               # separator 后没 \S
    "-2-",               # 行首非数字
    "025.6 学校",        # 首位 0，不是合法题号（2025.6 拆段噪声）
    "0.5 元",            # 首位 0
])
def test_detect_misses(line):
    assert detect(line) is None


@pytest.mark.parametrize("line,paren_scope,expected_scope,rule", [
    ("（1）已知集合", "sub",  "sub",  "arabic_paren"),   # 默认回归
    ("（1）已知集合", "main", "main", "arabic_paren"),   # 自适应：当 main 切主题
    ("1. 已知集合",   "main", "main", "arabic_dot"),     # arabic_dot 不受 paren_scope 影响
    ("①子题",        "main", "sub",  "circled"),        # circled 不受 paren_scope 影响
])
def test_detect_paren_scope(line, paren_scope, expected_scope, rule):
    qn = detect(line, paren_scope=paren_scope)
    assert qn is not None
    assert qn.scope == expected_scope
    assert qn.rule == rule


def test_normalize_continuous():
    assert normalize([1, 2, 3, 4]) == {}


def test_normalize_gap():
    assert normalize([1, 2, 4, 5]) == {"gaps": [2]}


def test_normalize_multi_gap():
    assert normalize([1, 3, 6]) == {"gaps": [1, 3]}
