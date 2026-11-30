"""真实试卷冒烟验证：遍历目录，跑解析器 + 打分，打印对齐表格。

用法：
    cd backend && source .venv/bin/activate
    python scripts/smoke_validate.py ../test_paper

脚本不修改解析器代码、不写入数据库、不启动 FastAPI；直接调用 parser 函数。
"""
from __future__ import annotations

import argparse
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Iterable
from unicodedata import east_asian_width

# 让脚本在 backend/ 下直接运行即可导入 paper_splitter
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from paper_splitter.parsers.sniffer import sniff  # noqa: E402
from paper_splitter.parsers.word import parse_word, is_answer_region_marker  # noqa: E402
from paper_splitter.parsers.pdf_text import parse_pdf_text  # noqa: E402
from paper_splitter.parsers.pdf_scan import parse_pdf_scan  # noqa: E402
from paper_splitter.parsers.scoring import score_block, verdict  # noqa: E402
from paper_splitter.parsers.question_numbers import detect, normalize  # noqa: E402


def _has_answer_markers_in_source(path: Path, ftype: str) -> bool:
    """看原文里到底出没出现过整行答案区锚点，用于判断是不是真的没有答案区。"""
    try:
        if ftype == "docx":
            from docx import Document
            doc = Document(str(path))
            lines = [p.text for p in doc.paragraphs]
        elif ftype == "pdf_text":
            import fitz
            doc = fitz.open(path)
            lines = []
            for page in doc:
                lines.extend(page.get_text("text").splitlines())
        else:
            return False
    except Exception:
        return False
    return any(is_answer_region_marker(ln) for ln in lines)



# ---- 表格打印 ----------------------------------------------------------------

def _vis_width(s: str) -> int:
    return sum(2 if east_asian_width(c) in ("W", "F") else 1 for c in s)


def _pad(s: str, w: int) -> str:
    return s + " " * max(0, w - _vis_width(s))


def _print_table(rows: list[dict], headers: list[tuple[str, str]]) -> None:
    widths = {k: _vis_width(title) for k, title in headers}
    for r in rows:
        for k, _ in headers:
            widths[k] = max(widths[k], _vis_width(str(r.get(k, ""))))
    line = "  ".join(_pad(title, widths[k]) for k, title in headers)
    print(line)
    print("  ".join("-" * widths[k] for k, _ in headers))
    for r in rows:
        print("  ".join(_pad(str(r.get(k, "")), widths[k]) for k, _ in headers))


# ---- 单文件验证 --------------------------------------------------------------

def _verdicts(blocks) -> tuple[int, int, int]:
    s = l = i = 0
    for b in blocks:
        v = verdict(score_block(b))
        if v == "structured":
            s += 1
        elif v == "structured_low":
            l += 1
        else:
            i += 1
    return s, l, i


def validate_one(path: Path) -> dict:
    r: dict = {"file": path.name, "ftype": "-", "q": 0, "a": 0,
              "struct": 0, "low": 0, "img": 0, "anomaly": "-",
              "elapsed": 0.0, "error": "-"}
    t0 = time.perf_counter()
    try:
        ftype = sniff(path)
        r["ftype"] = ftype
        if ftype == "docx":
            blocks = parse_word(path)
        elif ftype == "pdf_text":
            blocks = parse_pdf_text(path)
        elif ftype == "pdf_scan":
            with tempfile.TemporaryDirectory() as td:
                blocks = parse_pdf_scan(path, Path(td))
        else:
            raise RuntimeError(f"unknown ftype {ftype}")

        # 用 detect() 对首行做 scope 分析，只取 main-scope 题号
        q_blocks = [b for b in blocks if b.region == "question"]
        a_blocks = [b for b in blocks if b.region == "answer"]

        main_nums: list[int] = []
        for b in q_blocks:
            first_line = (b.content_text or "").split("\n")[0]
            qn = detect(first_line)
            if qn and qn.scope == "main":
                main_nums.append(qn.number)

        r["q"] = len(q_blocks)
        r["a"] = len(a_blocks)
        r["struct"], r["low"], r["img"] = _verdicts(blocks)

        source_has_markers = _has_answer_markers_in_source(path, ftype)
        issues = normalize(main_nums)
        if not a_blocks and source_has_markers:
            r["anomaly"] = "答案区未识别"
        elif issues:
            gaps = issues.get("gaps", [])
            r["anomaly"] = f"跳号 {gaps}"
        else:
            r["anomaly"] = "无"
    except Exception as e:
        r["error"] = f"{type(e).__name__}: {e}"[:60]
        traceback.print_exc(file=sys.stderr)
    r["elapsed"] = round(time.perf_counter() - t0, 2)
    return r


# ---- 入口 --------------------------------------------------------------------

def iter_papers(directory: Path) -> Iterable[Path]:
    for p in sorted(directory.iterdir()):
        if p.suffix.lower() in (".docx", ".pdf"):
            yield p


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="真实试卷解析冒烟验证")
    ap.add_argument("dir", type=Path, help="存放 .docx / .pdf 的目录")
    args = ap.parse_args(argv)

    if not args.dir.is_dir():
        print(f"目录不存在：{args.dir}", file=sys.stderr)
        return 2

    rows = [validate_one(p) for p in iter_papers(args.dir)]
    if not rows:
        print("目录里没有找到 .docx 或 .pdf", file=sys.stderr)
        return 1

    headers = [
        ("file", "文件"),
        ("ftype", "类型"),
        ("q", "题数"),
        ("a", "答数"),
        ("struct", "结构化"),
        ("low", "低置信"),
        ("img", "图像"),
        ("anomaly", "题号异常"),
        ("elapsed", "耗时(s)"),
        ("error", "异常"),
    ]
    _print_table(rows, headers)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
