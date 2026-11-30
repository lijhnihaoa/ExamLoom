#!/usr/bin/env python3
"""一次性脚本：给历史 paper 的解答题大题补 paired_block_id。

新版 pipeline 入库时已自动配对；本脚本仅用于修复在该改动之前已经解析的卷子。
对每个 paper 按 (region, original_number) 配对：question ↔ answer (answer_items=NULL)。
幂等：再跑一次只会覆盖到相同结果。

用法:
    python tools/backfill_pairs.py            # 默认 ~/.paper_splitter/paper_splitter.db
    PAPER_SPLITTER_HOME=/tmp/x python tools/backfill_pairs.py
"""
from __future__ import annotations
import sys
from collections import defaultdict
from pathlib import Path

# 让脚本在仓库根目录直接跑：
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import select  # noqa: E402

from paper_splitter.db import make_engine, session_scope  # noqa: E402
from paper_splitter.models.block import Block  # noqa: E402
from paper_splitter.parsers.pipeline import pair_question_answers  # noqa: E402
from paper_splitter.services.paths import data_home  # noqa: E402


def main() -> int:
    db_path = data_home() / "paper_splitter.db"
    if not db_path.exists():
        print(f"DB 不存在: {db_path}")
        return 1
    engine = make_engine(f"sqlite:///{db_path}")
    print(f"DB: {db_path}")

    with session_scope(engine) as s:
        all_blocks = s.execute(select(Block)).scalars().all()
        by_paper: dict[str, list[Block]] = defaultdict(list)
        for b in all_blocks:
            by_paper[b.paper_id].append(b)

        total_paired = 0
        total_papers = 0
        for pid, blocks in by_paper.items():
            before = sum(1 for b in blocks if b.paired_block_id is not None)
            pair_question_answers(blocks)
            after = sum(1 for b in blocks if b.paired_block_id is not None)
            if after > before:
                total_papers += 1
                total_paired += (after - before) // 2  # Q↔A 双向算一对
                print(f"  paper={pid[:10]}  +{(after - before) // 2} 对")

    print(f"完成: {total_papers} 份 paper / {total_paired} 对解答题已配对")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
