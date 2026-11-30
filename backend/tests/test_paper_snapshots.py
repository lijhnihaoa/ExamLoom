"""真试卷 snapshot 回归测试。

每份 test_paper/*.docx 对应一个测试: 解析 → 与 backend/tests/snapshots/*.json 比对。
新加试卷只需把 docx 丢进 test_paper/ 然后跑 `python tools/update_snapshots.py`。
比较规则见 docs/design/parser-snapshots.md。
"""
import os
from pathlib import Path
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PAPER_DIR = REPO_ROOT / "test_paper"


def _paper_dir() -> Path:
    return Path(os.environ.get("PAPER_SPLITTER_TEST_PAPER_DIR", str(DEFAULT_PAPER_DIR)))


def _collect_docx() -> list[Path]:
    pdir = _paper_dir()
    if not pdir.exists():
        return []
    return sorted(pdir.glob("*.docx"))


@pytest.mark.parametrize("docx", _collect_docx(), ids=lambda p: p.stem)
def test_paper_snapshot(docx: Path, snapshot_compare):
    snapshot_compare(docx)
