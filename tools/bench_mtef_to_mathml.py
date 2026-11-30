"""MTEF → MathML 转换覆盖率 + 性能 bench（仅打印，不断言）。

按 spec §5.3 / §5.6 / §7.1 D 的要求：
- §5.3 覆盖率观测：对 ~/.paper_splitter/papers/*/formulas/*.bin 全集统计转换率，
  跳过已被文本降级的（这部分不该走 mathml 路径）
- §5.6 性能：bench 100 个 OLE bin 平均转换时间 < 10ms/公式

按 §5.0 正确性优先原则：**仅打印观测，不做覆盖率阈值断言**。

跑法：
    backend/.venv/bin/python tools/bench_mtef_to_mathml.py
"""
from __future__ import annotations

import random
import statistics
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from paper_splitter.services.mtef_extract import extract_simple_text  # noqa: E402
from paper_splitter.services.mtef_to_mathml import convert_to_mathml  # noqa: E402

PAPERS_DIR = Path.home() / ".paper_splitter" / "papers"

# 判定 mathml 是否含有意义内容的标签集合（至少含其中一个才算转换成功）
_MEANINGFUL_TAGS = (
    "<mi", "<mn", "<mo", "<msqrt", "<mroot", "<mfrac",
    "<msub", "<msup", "<msubsup", "<mtable",
)


def _has_meaningful_content(mathml: str | None) -> bool:
    """判定 mathml 字符串是否含有意义的数学内容（不仅仅是空 mrow）。

    Args:
        mathml: MathML 字符串，或 None。

    Returns:
        True 当且仅当 mathml 含 <math 且含至少一个数学元素标签。
    """
    if not mathml or "<math" not in mathml:
        return False
    return any(tag in mathml for tag in _MEANINGFUL_TAGS)


def _find_ole_bins(limit: int | None = None) -> list[Path]:
    bins = sorted(PAPERS_DIR.glob("*/formulas/*.bin"))
    if limit:
        random.seed(42)
        random.shuffle(bins)
        bins = bins[:limit]
    return bins


def main() -> int:
    if not PAPERS_DIR.exists():
        print(f"WARNING: {PAPERS_DIR} 不存在 — 跳过", file=sys.stderr)
        return 0

    all_bins = _find_ole_bins()
    if not all_bins:
        print(f"WARNING: {PAPERS_DIR} 下没有 OLE bin — 跳过", file=sys.stderr)
        return 0

    print("# MTEF -> MathML 覆盖率与性能观测")
    print(f"扫描目录: {PAPERS_DIR}")
    print(f"OLE bin 总数: {len(all_bins)}")

    # 文本降级命中统计
    text_hits = 0
    mathml_candidates: list[Path] = []
    for p in all_bins:
        text = extract_simple_text(p)
        if text is not None:
            text_hits += 1
        else:
            mathml_candidates.append(p)
    print(f"\n## §2 三级降级实际分布")
    print(f"  text 降级命中: {text_hits} ({text_hits/len(all_bins):.1%})")
    print(f"  待 mathml 处理: {len(mathml_candidates)} ({len(mathml_candidates)/len(all_bins):.1%})")

    if not mathml_candidates:
        print("\n所有 OLE 都被文本降级，无需 mathml — 退出")
        return 0

    # mathml 转换统计 + 计时
    # 三类结果：
    #   mathml_meaningful：含有意义元素（真正转换成功）
    #   mathml_empty：返回了 <math> 但内容为空 mrow（eqn_prefs 错位等造成）
    #   mathml_none：返回 None（走 PNG 兜底）
    durations_ms: list[float] = []
    mathml_meaningful = 0
    mathml_empty_list: list[Path] = []
    mathml_none_list: list[Path] = []

    for p in mathml_candidates:
        t0 = time.perf_counter()
        result = convert_to_mathml(p)
        dt_ms = (time.perf_counter() - t0) * 1000
        durations_ms.append(dt_ms)

        if _has_meaningful_content(result):
            mathml_meaningful += 1
        elif result and "<math" in result:
            # 返回了 mathml 但内容无意义（空 mrow 等）
            mathml_empty_list.append(p)
        else:
            # None 或完全不含 <math
            mathml_none_list.append(p)

    total_candidates = len(mathml_candidates)
    meaningful_rate = mathml_meaningful / total_candidates
    empty_count = len(mathml_empty_list)
    none_count = len(mathml_none_list)
    png_fallback = empty_count + none_count

    print(f"\n## §5.3 mathml 转换率（仅打印，不断言）")
    print(f"  有意义 mathml: {mathml_meaningful}/{total_candidates} = {meaningful_rate:.1%}")
    print(f"  空 mathml (mrow only): {empty_count}/{total_candidates} = {empty_count/total_candidates:.1%}")
    print(f"  None / 走 PNG 兜底: {none_count}/{total_candidates} = {none_count/total_candidates:.1%}")

    # 端到端三级降级综合占比
    total = len(all_bins)
    print(f"\n## 端到端三级降级综合（占全部 OLE）")
    print(f"  text: {text_hits} ({text_hits/total:.1%})")
    print(f"  mathml（有意义）: {mathml_meaningful} ({mathml_meaningful/total:.1%})")
    print(f"  空 mathml + PNG: {png_fallback} ({png_fallback/total:.1%})")

    # 性能统计
    print(f"\n## §5.6 性能（mathml 路径）")
    print(f"  样本数: {len(durations_ms)}")
    print(f"  平均: {statistics.mean(durations_ms):.2f} ms / 公式")
    print(f"  中位: {statistics.median(durations_ms):.2f} ms")
    if len(durations_ms) >= 20:
        print(f"  p95:  {statistics.quantiles(durations_ms, n=20)[-1]:.2f} ms")
    print(f"  最慢: {max(durations_ms):.2f} ms")

    # 故意不 assert——按 §5.0 正确性优先于覆盖率
    return 0


if __name__ == "__main__":
    sys.exit(main())
