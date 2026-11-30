"""共享 pytest fixtures。"""
import hashlib
import json
import warnings
from pathlib import Path
import pytest

from paper_splitter.parsers.word import parse_word
from paper_splitter.services.snapshot_compute import compute_snapshot, format_diff
from paper_splitter.services.snapshot_naming import normalize_paper_name

SNAP_DIR = Path(__file__).resolve().parent / "snapshots"


@pytest.fixture
def snapshot_compare():
    """比对 docx 当前解析 snapshot 与基线 JSON, 不一致 raise AssertionError。

    五种缺失情况按 spec §3.4 矩阵处理:
    - docx 在/snap 在/hash 一致 → 比对 (通过/红)
    - docx 在/snap 在/hash 不一致 → SKIP + warn
    - docx 在/snap 不在 → FAIL 提示生成
    - docx 不在/snap 在 → SKIP + warn
    - docx 不在/snap 不在 → 测试根本不会被收集
    """
    def _compare(docx_path: Path):
        snap_name = normalize_paper_name(docx_path.name) + ".json"
        snap_path = SNAP_DIR / snap_name

        # 案例: snap 在 + .skip.json 后缀 → 跳过 (临时禁用)
        skip_path = SNAP_DIR / (normalize_paper_name(docx_path.name) + ".skip.json")
        if skip_path.exists():
            pytest.skip(f"snapshot 标为 skip: {skip_path.name}")

        if not docx_path.exists():
            warnings.warn(f"本地缺 docx: {docx_path.name}", stacklevel=2)
            pytest.skip(f"本地缺 docx: {docx_path.name}")

        if not snap_path.exists():
            pytest.fail(
                f"\n缺 snapshot 基线: {snap_path.name}\n"
                f"运行 `python tools/update_snapshots.py "
                f"\"{docx_path.stem}\"` 生成。",
                pytrace=False,
            )

        expected = json.loads(snap_path.read_text(encoding="utf-8"))

        # hash 检查
        cur_sha = hashlib.sha256(docx_path.read_bytes()).hexdigest()
        if cur_sha != expected['_meta'].get('source_sha256'):
            warnings.warn(
                f"docx 内容已变 (hash 不一致): {docx_path.name}\n"
                f"运行 `python tools/update_snapshots.py "
                f"\"{docx_path.stem}\"` 重建基线。",
                stacklevel=2,
            )
            pytest.skip(f"docx hash 不一致: {docx_path.name}")

        # 真比对
        blocks = parse_word(docx_path, out_dir=None)
        actual = compute_snapshot(blocks, docx_path)
        diff = format_diff(expected, actual)
        if diff:
            raise AssertionError(
                f"\nsnapshot 与当前解析结果不一致\n\n"
                f"差异摘要 (基线 → 现在):\n{diff}\n\n"
                f"如果这是 parser 改进:\n"
                f"  在仓库根目录运行 python tools/update_snapshots.py --force \"{docx_path.stem}\"\n\n"
                f"如果不是改进:\n"
                f"  parser 改动把 {docx_path.name} 弄坏了, 检查最近 commit\n"
            )

    return _compare
