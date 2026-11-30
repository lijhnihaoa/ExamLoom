"""测试 tools/update_snapshots.py CLI 行为(不真跑 docx 解析,用桩)。"""
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS = REPO_ROOT / "tools"


def test_help_exits_zero():
    r = subprocess.run(
        [sys.executable, str(TOOLS / "update_snapshots.py"), "--help"],
        capture_output=True, text=True,
    )
    assert r.returncode == 0
    assert "PATTERN" in r.stdout or "pattern" in r.stdout.lower()
    assert "--list" in r.stdout
    assert "--dry-run" in r.stdout
    assert "--force" in r.stdout


def test_list_no_docx_returns_empty(tmp_path):
    """空 test_paper 目录时, --list 不报错。"""
    env = {**os.environ, "PAPER_SPLITTER_TEST_PAPER_DIR": str(tmp_path)}
    r = subprocess.run(
        [sys.executable, str(TOOLS / "update_snapshots.py"), "--list"],
        capture_output=True, text=True, env=env,
    )
    assert r.returncode == 0
