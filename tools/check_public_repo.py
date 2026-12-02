"""检查公开仓库中不应出现的文件，并验证公开设计文档链接。"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from typing import Iterable, Sequence
from urllib.parse import unquote, urlsplit


_MARKDOWN_LINK = re.compile(r"(?<!!)\[[^]\n]+\]\((<[^>\n]+>|[^)\n]+)\)")
_GITHUB_REPOSITORY_ROUTES = {
    "actions",
    "compare",
    "discussions",
    "issues",
    "pulls",
    "releases",
    "security",
}
_FORBIDDEN_PARTS = {
    ".agents",
    ".claude",
    ".codex",
    ".superpowers",
    "private",
    ".planning",
    ".run",
    "test_paper",
    "test_paper_run",
    "pictureerror",
}
_FORBIDDEN_NAMES = {
    ".claude.json",
    "agents.md",
    "claude.md",
    "claude.local.md",
}


def _normalise(path: str) -> str:
    normalised = path.replace("\\", "/")
    while normalised.startswith("./"):
        normalised = normalised[2:]
    return normalised


def check_paths(paths: Iterable[str]) -> list[str]:
    """返回不应出现在公开仓库中的路径。"""
    errors: list[str] = []
    for raw in paths:
        path = _normalise(raw)
        parts = path.lower().split("/")
        local_env = any((p == ".env" or p.startswith(".env.")) and p != ".env.example" for p in parts)
        private_snapshot = parts[:3] == ["backend", "tests", "snapshots"]
        internal_doc = parts[0] == "docs" and not (
            parts == ["docs", "readme.md"] or
            (len(parts) == 3 and parts[1] == "design" and parts[2].endswith(".md"))
        )
        if (set(parts) & _FORBIDDEN_PARTS or parts[-1] in _FORBIDDEN_NAMES
                or local_env or private_snapshot or internal_doc):
            errors.append(raw)
    return errors


def _relative_target(root: Path, document: Path, link: str) -> tuple[str, Path] | None:
    parsed = urlsplit(link)
    if parsed.scheme or parsed.netloc or not parsed.path:
        return None
    path = parsed.path.strip()
    if path.startswith("<") and path.endswith(">"):
        path = path[1:-1]
    decoded_path = unquote(path)
    target = (document.parent / decoded_path).resolve()
    return (path, target)


def _is_github_repository_route(link: str) -> bool:
    path = urlsplit(link.strip()).path
    parts = [part for part in path.split("/") if part not in {"", ".", ".."}]
    return path.startswith("../") and bool(parts) and parts[0] in _GITHUB_REPOSITORY_ROUTES


def check_markdown_links(root: Path, files: Iterable[Path]) -> list[str]:
    """返回 Markdown 中指向不存在文件的相对链接。"""
    errors: list[str] = []
    root = root.resolve()
    for document in files:
        if not document.exists():
            continue
        text = document.read_text(encoding="utf-8")
        document_name = document.resolve().relative_to(root).as_posix()
        for link in _MARKDOWN_LINK.findall(text):
            if _is_github_repository_route(link):
                continue
            target_info = _relative_target(root, document, link)
            if target_info is None:
                continue
            displayed_target, target = target_info
            if not target.is_relative_to(root):
                # GitHub repository links such as ../../issues and ../../releases
                # intentionally resolve outside the checkout.
                continue
            if not target.exists():
                errors.append(f"{document_name}: missing {displayed_target}")
    return errors


def check_design_index(root: Path) -> list[str]:
    """确保 docs/README.md 链接到 docs/design 下的每篇文档。"""
    root = root.resolve()
    index = root / "docs" / "README.md"
    design_dir = root / "docs" / "design"
    if not index.exists() or not design_dir.exists():
        return []

    indexed: set[str] = set()
    for link in _MARKDOWN_LINK.findall(index.read_text(encoding="utf-8")):
        target_info = _relative_target(root, index, link)
        if target_info is None:
            continue
        _, target = target_info
        try:
            relative = target.relative_to(design_dir.resolve()).as_posix()
        except ValueError:
            continue
        indexed.add(f"docs/design/{relative}")

    errors: list[str] = []
    for document in sorted(design_dir.rglob("*.md")):
        relative = document.relative_to(root).as_posix()
        if relative not in indexed:
            errors.append(f"docs/README.md: design index missing {relative}")
    return errors


def _tracked_files(root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    return [item for item in result.stdout.decode("utf-8").split("\0") if item]


def main(argv: Sequence[str] | None = None) -> int:
    root = Path((argv or sys.argv[1:])[0] if (argv or sys.argv[1:]) else ".").resolve()
    tracked = _tracked_files(root)
    errors = check_paths(tracked)
    markdown = [root / path for path in tracked if path.lower().endswith(".md")]
    errors.extend(check_markdown_links(root, markdown))
    errors.extend(check_design_index(root))

    if errors:
        print("公开仓库策略检查失败：")
        for error in errors:
            print(f"- {error}")
        return 1

    print(f"公开仓库策略检查通过：{len(tracked)} 个跟踪路径，{len(markdown)} 个 Markdown 文件。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
