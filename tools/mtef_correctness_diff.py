"""MTEF → MathML 正确性人工抽检 helper（spec §5.7）。

从 ~/.paper_splitter/papers/*/formulas/*.bin 抽样转换成功的 OLE bin，把
MathML 渲染 vs 现有 PNG 拼成一张 HTML 页面，用户在浏览器目视对照。

按 §5.0 正确性优先：任何视觉失真（错位 / 缺符号 / 嵌套层级错）记 issue,
并把对应 record 类型加入 parser 的 _DISABLED_RECORDS 集合（让该 record 类型
触发 _MtefUnsupported 走 PNG 兜底）。

跑法:
    backend/.venv/bin/python tools/mtef_correctness_diff.py [N=30]

输出: tools/output/mtef_diff.html（用浏览器打开，对照 MathML 渲染 vs PNG）
"""
from __future__ import annotations

import html
import random
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from paper_splitter.services.mtef_extract import extract_simple_text  # noqa: E402
from paper_splitter.services.mtef_to_mathml import convert_to_mathml  # noqa: E402

PAPERS_DIR = Path.home() / ".paper_splitter" / "papers"
OUTPUT_DIR = REPO_ROOT / "tools" / "output"


def _find_candidates() -> list[Path]:
    """跳过文本降级命中的，剩下的就是 mathml 路径候选。"""
    bins = sorted(PAPERS_DIR.glob("*/formulas/*.bin"))
    return [p for p in bins if extract_simple_text(p) is None]


def _find_png(ole_bin: Path) -> Path | None:
    """OLE bin 同目录下找同 stem 的 png（LibreOffice wmf→png 产出）。"""
    for ext in (".png", ".PNG"):
        cand = ole_bin.with_suffix(ext)
        if cand.exists():
            return cand
    return None


def main(n: int = 30) -> int:
    if not PAPERS_DIR.exists():
        print(f"⚠ {PAPERS_DIR} 不存在", file=sys.stderr)
        return 1

    candidates = _find_candidates()
    if not candidates:
        print("没有候选 OLE bin（全被文本降级）", file=sys.stderr)
        return 1

    random.seed(42)
    random.shuffle(candidates)
    samples: list[tuple[Path, str, Path | None]] = []
    for p in candidates:
        mathml = convert_to_mathml(p)
        if mathml and "<math" in mathml:
            samples.append((p, mathml, _find_png(p)))
            if len(samples) >= n:
                break

    if not samples:
        print("候选都转 mathml 失败", file=sys.stderr)
        return 1

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUTPUT_DIR / "mtef_diff.html"

    rows: list[str] = []
    for i, (bin_path, mathml, png_path) in enumerate(samples, 1):
        png_html = (
            f'<img src="file://{png_path}" alt="png">'
            if png_path
            else '<span class="missing">(无 png 兜底)</span>'
        )
        rows.append(
            f"""
        <tr>
          <td class="idx">{i}</td>
          <td class="src"><code>{html.escape(str(bin_path.relative_to(PAPERS_DIR)))}</code></td>
          <td class="mathml">{mathml}</td>
          <td class="png">{png_html}</td>
          <td class="judge">
            <label><input type="radio" name="j{i}" value="ok"> OK</label>
            <label><input type="radio" name="j{i}" value="bad"> 失真</label>
          </td>
        </tr>"""
        )

    doc = f"""<!doctype html>
<html lang="zh">
<head>
  <meta charset="utf-8">
  <title>MTEF→MathML 正确性抽检（{len(samples)} 份）</title>
  <style>
    body {{ font-family: sans-serif; margin: 20px; }}
    table {{ border-collapse: collapse; width: 100%; }}
    th, td {{ border: 1px solid #ccc; padding: 8px; vertical-align: middle; }}
    th {{ background: #f0f0f0; position: sticky; top: 0; }}
    td.idx {{ width: 40px; text-align: center; font-weight: bold; }}
    td.src {{ width: 280px; font-size: 11px; color: #666; word-break: break-all; }}
    td.mathml {{ font-size: 18px; min-width: 280px; }}
    td.png {{ min-width: 200px; text-align: center; }}
    td.png img {{ max-height: 60px; }}
    td.judge {{ width: 120px; text-align: center; font-size: 13px; }}
    td.judge label {{ display: block; margin: 4px 0; }}
    .missing {{ color: #999; font-style: italic; }}
    .note {{ background: #ffe; padding: 12px; margin-bottom: 16px; border: 1px solid #cc9; }}
  </style>
</head>
<body>
  <h1>MTEF → MathML 正确性人工抽检（spec §5.7）</h1>
  <div class="note">
    左侧是新实现的 MathML（浏览器原生渲染），右侧是原 LibreOffice wmf→png 兜底输出。
    逐行目视对照：嵌套层级 / 符号缺失 / 上下标位置 / 分式根号是否正确。
    任何失真 → 记录到 issue，把对应 record 类型加入 parser 的 _DISABLED_RECORDS。
    <br>样本来源：<code>{html.escape(str(PAPERS_DIR))}</code>，随机种子 42，跳过文本降级命中的。
  </div>
  <table>
    <thead>
      <tr><th>#</th><th>OLE 源</th><th>MathML 渲染（新）</th><th>PNG 兜底（旧）</th><th>判定</th></tr>
    </thead>
    <tbody>{''.join(rows)}
    </tbody>
  </table>
</body>
</html>
"""

    out.write_text(doc, encoding="utf-8")
    print(f"已生成 {out}")
    print(f"在浏览器打开: file://{out}")
    print(f"样本数: {len(samples)}")
    return 0


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    sys.exit(main(n))
