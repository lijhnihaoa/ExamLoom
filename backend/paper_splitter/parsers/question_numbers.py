import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import yaml

RULES_PATH = Path(__file__).parent / "rules" / "question_numbers.yaml"


@dataclass(frozen=True)
class QuestionNumber:
    number: int
    scope: str   # 'main' | 'sub'
    rule: str


@lru_cache(maxsize=1)
def _rules():
    data = yaml.safe_load(RULES_PATH.read_text("utf-8"))
    out = []
    for r in data["rules"]:
        out.append((
            r["name"],
            re.compile(r["pattern"]),
            r.get("circled_map"),
            r.get("scope", "main"),
        ))
    return out


def detect(line: str, paren_scope: str = 'sub') -> QuestionNumber | None:
    """识别题号。

    paren_scope 控制 `arabic_paren`（全角括号题号 `（N）`）的 scope：
    - 'sub'（默认）：（N）当大题子小问。朝阳/密云这类有 `1.` 主题号的卷子
    - 'main'：（N）当主题号。平谷/延庆这类没有 `1.` 形式、用 `（N）` 当主题号的新格式卷子

    其他规则（arabic_dot / chinese_question / circled）的 scope 不受 paren_scope 影响。
    """
    for name, pat, cmap, scope in _rules():
        m = pat.match(line)
        if not m:
            continue
        if cmap:
            ch = line[m.start():m.end()].strip()[0]
            if ch in cmap:
                return QuestionNumber(number=cmap.index(ch) + 1, scope=scope, rule=name)
            continue
        effective_scope = paren_scope if name == 'arabic_paren' else scope
        return QuestionNumber(number=int(m.group(1)), scope=effective_scope, rule=name)
    return None


def normalize(nums: list[int | None]) -> dict:
    """Only takes MAIN-scope numbers. Returns {'gaps': [prev1, prev2]} listing
    positions where n != prev + 1."""
    issues: dict = {}
    prev = 0
    gaps = []
    for n in nums:
        if n is None:
            continue
        if prev and n != prev + 1:
            gaps.append(prev)
        prev = n
    if gaps:
        issues["gaps"] = gaps
    return issues
