"""临时暂存目录管理：用于粘贴新题流程中 preview→confirm 之间存放图片。

目录结构：$PAPER_SPLITTER_HOME/scratch_tmp/<preview_id>/...

confirm 时把保留的图片移到正式 blocks 目录；其他文件随 cleanup_tmp_dir 删除。
未 confirm 也未 delete 的目录由 cleanup_expired 兜底（默认 30 分钟）。
"""
import shutil
import time
from pathlib import Path
from paper_splitter.services.paths import (
    data_home,
    safe_subpath,
    validate_safe_id,
)


def _scratch_root() -> Path:
    d = data_home() / "scratch_tmp"
    d.mkdir(parents=True, exist_ok=True)
    return d


def tmp_dir_path(preview_id: str) -> Path:
    validate_safe_id(preview_id)
    return safe_subpath(_scratch_root(), preview_id)


def create_tmp_dir(preview_id: str) -> Path:
    d = tmp_dir_path(preview_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def cleanup_tmp_dir(preview_id: str) -> None:
    d = tmp_dir_path(preview_id)
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)


def cleanup_expired(max_age_seconds: int = 30 * 60) -> int:
    root = _scratch_root()
    if not root.exists():
        return 0
    now = time.time()
    removed = 0
    for child in root.iterdir():
        if not child.is_dir():
            continue
        try:
            if now - child.stat().st_mtime > max_age_seconds:
                shutil.rmtree(child, ignore_errors=True)
                removed += 1
        except OSError:
            continue
    return removed
