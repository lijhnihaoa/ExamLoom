import os
from pathlib import Path


class UnsafePathError(ValueError):
    """检测到不安全的路径或标识符。"""


def validate_safe_id(identifier: str) -> str:
    """校验标识符（paper_id / preview_id / block_id 等）不含路径穿越或非法字符。"""
    if not isinstance(identifier, str) or not identifier:
        raise UnsafePathError("标识符不能为空")
    if identifier in {".", ".."} or ".." in identifier:
        raise UnsafePathError(f"非法标识符: {identifier!r}")
    if any(ch in identifier for ch in ("/", "\\", ":")):
        raise UnsafePathError(f"非法标识符: {identifier!r}")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in identifier):
        raise UnsafePathError(f"标识符含控制字符: {identifier!r}")
    if not identifier.strip(" .") or identifier.endswith((".", " ")):
        raise UnsafePathError(f"非法标识符: {identifier!r}")
    return identifier


def safe_subpath(
    root: Path,
    rel: str | Path,
    *,
    allow_symlinks: bool = True,
) -> Path:
    """将相对路径安全解析在 root 内部，严禁绝对路径、盘符覆盖或越界穿透。"""
    if rel is None or not isinstance(rel, (str, Path)):
        raise UnsafePathError("非法相对路径")
    rel_str = str(rel)
    if not rel_str or not rel_str.strip():
        raise UnsafePathError("相对路径不能为空")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in rel_str):
        raise UnsafePathError("路径含控制字符")
    if rel_str.startswith(("/", "\\")) or ":" in rel_str:
        raise UnsafePathError(f"禁止绝对路径或盘符路径: {rel_str!r}")

    # 统一将反斜杠归一化为正斜杠，确保 POSIX (Linux/macOS) 下同样识别 '..\' 路径穿越
    rel_norm = rel_str.replace("\\", "/")
    rel_path = Path(rel_norm)
    if rel_path.is_absolute() or rel_path.drive or rel_path.root:
        raise UnsafePathError(f"禁止绝对路径或根路径: {rel_str!r}")

    try:
        safe_base = os.path.realpath(os.fspath(root))
        base_prefix = safe_base if safe_base.endswith(os.sep) else safe_base + os.sep
        norm_target = os.path.normpath(os.path.join(safe_base, rel_norm))
    except (OSError, ValueError, RuntimeError) as exc:
        raise UnsafePathError(f"路径解析失败: {rel_str!r}") from exc

    if not norm_target.startswith(base_prefix):
        raise UnsafePathError(f"路径越界: {rel_str!r}")

    if not allow_symlinks and os.path.islink(norm_target):
        raise UnsafePathError(f"禁止符号链接路径: {rel_str!r}")

    try:
        target_path = os.path.realpath(norm_target)
    except (OSError, ValueError, RuntimeError) as exc:
        raise UnsafePathError(f"路径解析失败: {rel_str!r}") from exc

    if not target_path.startswith(base_prefix):
        raise UnsafePathError(f"路径越界: {rel_str!r}")
    return Path(target_path)


def data_home() -> Path:
    env = os.environ.get("PAPER_SPLITTER_HOME")
    if env:
        return Path(env)
    return Path.home() / ".paper_splitter"


def papers_dir() -> Path:
    d = data_home() / "papers"
    d.mkdir(parents=True, exist_ok=True)
    return d


def paper_dir_path(paper_id: str) -> Path:
    """返回试卷目录安全路径（不创建目录，供只读检查或删除场景使用）。"""
    validate_safe_id(paper_id)
    return safe_subpath(data_home() / "papers", paper_id)


def paper_dir(paper_id: str) -> Path:
    d = paper_dir_path(paper_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def resolve_media_path(raw_path: str | Path) -> Path:
    """统一解析媒体路径：兼容历史存量绝对路径，相对路径严格限制在 data_home() 内。"""
    if raw_path is None or not isinstance(raw_path, (str, Path)):
        raise UnsafePathError("非法媒体路径")
    raw_str = str(raw_path)
    if not raw_str or not raw_str.strip() or "\x00" in raw_str:
        raise UnsafePathError("媒体路径不能为空或含空字节")
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate
    return safe_subpath(data_home(), candidate)
