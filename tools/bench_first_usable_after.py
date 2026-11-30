"""Benchmark first-usable pipeline timings after staged preview implementation."""
import asyncio
import logging
import os
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

BENCH_HOME = Path("/tmp/bench-first-usable-after")
if BENCH_HOME.exists():
    shutil.rmtree(BENCH_HOME)
BENCH_HOME.mkdir(parents=True)
os.environ["PAPER_SPLITTER_HOME"] = str(BENCH_HOME)

from paper_splitter.db import Base, make_engine, session_scope  # noqa: E402
from paper_splitter.models.block import Block  # noqa: E402
from paper_splitter.models.paper import Paper  # noqa: E402
from paper_splitter.parsers.pipeline import parse_and_store  # noqa: E402


SAMPLES = sorted((ROOT / "test_paper").glob("*.docx"))
TIMING_RE = re.compile(r"(\w+_ms|media_convert_errors)=(\d+)")


class CaptureTimings(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[dict[str, int]] = []

    def emit(self, record: logging.LogRecord) -> None:
        values = {k: int(v) for k, v in TIMING_RE.findall(record.getMessage())}
        if values:
            self.rows.append(values)


def bench_one(src: Path, idx: int, handler: CaptureTimings) -> dict:
    pid = f"after{idx:02d}"
    engine = make_engine(f"sqlite:///{BENCH_HOME / f'{pid}.db'}")
    Base.metadata.create_all(engine)
    with session_scope(engine) as s:
        s.add(Paper(
            id=pid,
            filename=src.name,
            file_path=str(src),
            file_type="docx",
            status="queued",
        ))

    before = len(handler.rows)
    asyncio.run(parse_and_store(engine, pid, src))
    timing = handler.rows[before] if len(handler.rows) > before else {}

    with session_scope(engine) as s:
        blocks = s.query(Block).filter_by(paper_id=pid).all()
        question_blocks = [
            b for b in blocks
            if b.region == "question" and b.type != "section_header"
        ]
        failed = sum(1 for b in blocks if b.media_status == "failed")

    structure_ms = timing.get("structure_ready_ms", 0)
    first_ms = timing.get("first_usable_blocks_ms", 0)
    all_ms = timing.get("all_media_ready_ms", 0)
    saved_struct = ((all_ms - structure_ms) / all_ms * 100) if all_ms else 0.0
    saved_first = ((all_ms - first_ms) / all_ms * 100) if all_ms else 0.0
    return {
        "name": src.name,
        "blocks": len(blocks),
        "question_blocks": len(question_blocks),
        "structure_ready_ms": structure_ms,
        "first_usable_ms": first_ms,
        "all_media_ms": all_ms,
        "saved_struct_pct": saved_struct,
        "saved_first_pct": saved_first,
        "media_convert_errors": timing.get("media_convert_errors", 0),
        "failed_blocks": failed,
    }


def main() -> None:
    if not SAMPLES:
        print("no samples found in test_paper/")
        return

    logger = logging.getLogger("paper_splitter.pipeline.timing")
    logger.setLevel(logging.INFO)
    handler = CaptureTimings()
    logger.addHandler(handler)
    try:
        rows = []
        for i, sample in enumerate(SAMPLES):
            print(f"[{i + 1}/{len(SAMPLES)}] {sample.name}")
            row = bench_one(sample, i, handler)
            rows.append(row)
            print(
                f"  structure={row['structure_ready_ms'] / 1000:.2f}s "
                f"first={row['first_usable_ms'] / 1000:.2f}s "
                f"all={row['all_media_ms'] / 1000:.2f}s "
                f"saved_struct={row['saved_struct_pct']:.1f}% blocks={row['blocks']} "
                f"failed={row['failed_blocks']}"
            )
    finally:
        logger.removeHandler(handler)

    print()
    print("| 样本 | structure_ready_s | first_usable_s | all_media_ready_s | 节省(struct) | 节省(first) | blocks | question blocks | media errors | failed blocks |")
    print("|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|")
    for row in rows:
        print(
            f"| {row['name']} | {row['structure_ready_ms'] / 1000:.2f} | "
            f"{row['first_usable_ms'] / 1000:.2f} | "
            f"{row['all_media_ms'] / 1000:.2f} | {row['saved_struct_pct']:.1f}% | "
            f"{row['saved_first_pct']:.1f}% | "
            f"{row['blocks']} | {row['question_blocks']} | "
            f"{row['media_convert_errors']} | {row['failed_blocks']} |"
        )


if __name__ == "__main__":
    main()
