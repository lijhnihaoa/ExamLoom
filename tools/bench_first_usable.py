"""Benchmark: 验证 first-usable-blocks 设计的核心性能假设。

测三件事（按样本）：
  A. parse_word 内部总耗时（含 _batch_wmf_to_png）
  B. ensure_previews_for_paper 耗时（OLE 公式 wmf→png）
  C. 首屏前 8 题（question 区非 section_header）引用的 OLE wmf 数 / 全卷 OLE wmf 数

跑完决定方案是否成立：
  - 若 B << A：本次优化天花板低，方案要重评。
  - 若 C 占比接近 1：首批等于全卷，分批没意义，方案要改。
"""
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

# 临时 PAPER_SPLITTER_HOME，每次跑完清理
BENCH_HOME = Path("/tmp/bench-first-usable")
if BENCH_HOME.exists():
    shutil.rmtree(BENCH_HOME)
BENCH_HOME.mkdir(parents=True)
os.environ["PAPER_SPLITTER_HOME"] = str(BENCH_HOME)

from paper_splitter.parsers.word import parse_word                     # noqa: E402
from paper_splitter.services.formula_preview import ensure_previews_for_paper  # noqa: E402


SAMPLES = sorted((ROOT / "test_paper").glob("*.docx"))


def count_ole_wmfs(blocks) -> int:
    n = 0
    for b in blocks:
        for f in b.formulas or []:
            if f.get("kind") != "ole":
                continue
            for m in f.get("media", []):
                if m.get("role") == "image" and str(m.get("path", "")).lower().endswith(".wmf"):
                    n += 1
    return n


def first_n_question_blocks(blocks, n=8):
    out = []
    for b in blocks:
        if b.region != "question":
            continue
        if b.type == "section_header":
            continue
        out.append(b)
        if len(out) >= n:
            break
    return out


def bench_one(src: Path, idx: int) -> dict:
    pid = f"bench{idx:02d}"
    paper_d = BENCH_HOME / "papers" / pid
    out_dir = paper_d / "blocks"
    out_dir.mkdir(parents=True, exist_ok=True)
    formulas_dir = paper_d / "formulas"

    t0 = time.perf_counter()
    blocks = parse_word(src, out_dir=out_dir)
    t_parse = time.perf_counter() - t0

    total_wmf_on_disk = len(list(formulas_dir.glob("*.wmf"))) if formulas_dir.exists() else 0
    total_ole_wmf = count_ole_wmfs(blocks)
    first8 = first_n_question_blocks(blocks, 8)
    first8_ole_wmf = count_ole_wmfs(first8)

    t1 = time.perf_counter()
    new_converted = ensure_previews_for_paper(formulas_dir) if formulas_dir.exists() else 0
    t_preview = time.perf_counter() - t1

    return {
        "name": src.name,
        "size_kb": src.stat().st_size // 1024,
        "blocks": len(blocks),
        "question_blocks": sum(1 for b in blocks if b.region == "question" and b.type != "section_header"),
        "t_parse_s": t_parse,
        "t_preview_s": t_preview,
        "total_ole_wmf": total_ole_wmf,
        "wmf_on_disk": total_wmf_on_disk,
        "first8_ole_wmf": first8_ole_wmf,
        "first8_blocks": len(first8),
        "preview_new_converted": new_converted,
    }


def main():
    if not SAMPLES:
        print("no samples found in test_paper/")
        return
    print(f"samples: {len(SAMPLES)}")
    print()

    rows = []
    for i, s in enumerate(SAMPLES):
        print(f"[{i+1}/{len(SAMPLES)}] {s.name} ({s.stat().st_size // 1024} KB)")
        try:
            r = bench_one(s, i)
            rows.append(r)
            print(f"  parse={r['t_parse_s']:.2f}s preview={r['t_preview_s']:.2f}s "
                  f"OLE-wmf total={r['total_ole_wmf']} first8={r['first8_ole_wmf']} "
                  f"blocks={r['blocks']} q-blocks={r['question_blocks']}")
        except Exception as e:
            print(f"  FAILED: {type(e).__name__}: {e}")

    print()
    print("=" * 100)
    print(f"{'sample':50s} {'parse_s':>8s} {'preview_s':>10s} {'ratio_p/a':>10s} "
          f"{'OLE wmf':>8s} {'first8':>7s} {'%first8':>8s}")
    print("-" * 100)
    for r in rows:
        ratio = r["t_preview_s"] / (r["t_parse_s"] + r["t_preview_s"]) if (r["t_parse_s"] + r["t_preview_s"]) else 0
        pct = (r["first8_ole_wmf"] / r["total_ole_wmf"] * 100) if r["total_ole_wmf"] else 0
        print(f"{r['name'][:50]:50s} {r['t_parse_s']:8.2f} {r['t_preview_s']:10.2f} "
              f"{ratio*100:9.1f}% {r['total_ole_wmf']:8d} {r['first8_ole_wmf']:7d} {pct:7.1f}%")
    print("=" * 100)
    print()
    print("解读：")
    print("- ratio_p/a：ensure_previews_for_paper 占 (parse+preview) 总耗时的比例；越高，本次优化潜力越大。")
    print("- %first8：首屏 8 题 OLE wmf 占全卷 OLE wmf 的百分比；越低，分批方案越有意义。")


if __name__ == "__main__":
    main()
