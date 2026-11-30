#!/usr/bin/env python3
"""重建真试卷 snapshot 基线。

用法:
    python tools/update_snapshots.py            # 全部重建
    python tools/update_snapshots.py 朝阳       # 模糊匹配文件名
    python tools/update_snapshots.py --list     # 仅列出
    python tools/update_snapshots.py --dry-run  # 显示但不写

比较规则见 docs/design/parser-snapshots.md。
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND = REPO_ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from paper_splitter.parsers.word import parse_word  # noqa: E402
from paper_splitter.services.snapshot_compute import compute_snapshot  # noqa: E402
from paper_splitter.services.snapshot_naming import normalize_paper_name  # noqa: E402

DEFAULT_PAPER_DIR = REPO_ROOT / "test_paper"
SNAPSHOT_DIR = BACKEND / "tests" / "snapshots"


def _paper_dir() -> Path:
    """允许测试通过 env var 覆盖。"""
    return Path(os.environ.get("PAPER_SPLITTER_TEST_PAPER_DIR", str(DEFAULT_PAPER_DIR)))


def _docx_files(pattern: list[str]) -> list[Path]:
    pdir = _paper_dir()
    if not pdir.exists():
        return []
    all_docx = sorted(pdir.glob("*.docx"))
    if not pattern:
        return all_docx
    out = []
    for d in all_docx:
        for p in pattern:
            if p in d.name:
                out.append(d)
                break
    return out


def _existing_sha(snapshot_path: Path) -> str | None:
    if not snapshot_path.exists():
        return None
    try:
        return json.loads(snapshot_path.read_text())['_meta']['source_sha256']
    except (json.JSONDecodeError, KeyError, OSError):
        return None


def _docx_sha(docx: Path) -> str:
    return hashlib.sha256(docx.read_bytes()).hexdigest()


def cmd_list() -> int:
    docs = _docx_files([])
    if not docs:
        print(f"(test_paper 为空: {_paper_dir()})")
        return 0
    print(f"扫描 {_paper_dir()}, 共 {len(docs)} 份 docx:\n")
    for d in docs:
        snap_name = normalize_paper_name(d.name) + ".json"
        snap_path = SNAPSHOT_DIR / snap_name
        existing = _existing_sha(snap_path)
        if existing is None:
            mark = "✗ 缺基线"
        elif existing != _docx_sha(d):
            mark = "⚠ hash 不一致(docx 已变)"
        else:
            mark = "✓ 同步"
        print(f"  {mark}  {d.name}")
        print(f"           → {snap_name}")
    return 0


def cmd_update(patterns: list[str], dry_run: bool, force: bool) -> int:
    docs = _docx_files(patterns)
    if not docs:
        if patterns:
            print(f"无匹配 '{patterns}' 的 docx (在 {_paper_dir()})")
            return 1
        print(f"(test_paper 为空: {_paper_dir()})")
        return 0

    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)

    written = skipped_hash = 0
    for i, docx in enumerate(docs, 1):
        snap_name = normalize_paper_name(docx.name) + ".json"
        snap_path = SNAPSHOT_DIR / snap_name
        cur_sha = _docx_sha(docx)
        existing_sha = _existing_sha(snap_path)

        print(f"[{i}/{len(docs)}] {docx.name}")
        print(f"        → tests/snapshots/{snap_name}")

        if not force and existing_sha == cur_sha:
            print(f"        hash 一致, 跳过 (用 --force 强制重建)")
            skipped_hash += 1
            continue

        # 解析 + 计算 snapshot
        try:
            blocks = parse_word(docx, out_dir=None)
        except Exception as e:
            print(f"        ❌ parse 失败: {e}")
            return 2
        snap = compute_snapshot(blocks, docx)

        # 简短摘要打印
        s = snap['summary']
        print(f"        questions={s['questions']} answer_groups={s['answer_groups']} "
              f"ind_answers={s['answers_independent']}")

        if dry_run:
            print(f"        --dry-run: 跳过写入")
            continue

        snap_path.write_text(
            json.dumps(snap, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
            encoding="utf-8",
        )
        print(f"        ✓ 写入")
        written += 1

    print(f"\n完成: 写入 {written}, hash 一致跳过 {skipped_hash}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="重建真试卷 snapshot 基线",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="比较规则见 docs/design/parser-snapshots.md",
    )
    parser.add_argument("PATTERN", nargs="*",
                        help="模糊匹配 docx 文件名 (中文子串,如 '朝阳'); 不传 = 全部")
    parser.add_argument("--list", "-l", action="store_true",
                        help="仅列出当前 docx 与 snapshot 状态")
    parser.add_argument("--dry-run", "-n", action="store_true",
                        help="显示会做什么但不写文件")
    parser.add_argument("--force", action="store_true",
                        help="强制重建即使 hash 一致")
    args = parser.parse_args(argv)

    if args.list:
        return cmd_list()
    return cmd_update(args.PATTERN, args.dry_run, args.force)


if __name__ == "__main__":
    sys.exit(main())
