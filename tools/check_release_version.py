"""Validate a release Tag against every version source in the repository."""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path


TAG_PATTERN = re.compile(r"^v(?P<version>\d+\.\d+\.\d+)$")
_PYTHON_VERSION = re.compile(r'(?m)^__version__\s*=\s*["\'](?P<version>[^"\']+)["\']\s*$')
_INSTALLER_VERSION = re.compile(
    r'(?m)^#define\s+AppVersion\s+["\'](?P<version>[^"\']+)["\']\s*$'
)


def parse_tag(tag: str) -> str:
    """Return the semantic version encoded by a release Tag."""
    match = TAG_PATTERN.fullmatch(tag.strip())
    if match is None:
        raise ValueError(f"Tag 必须符合 vMAJOR.MINOR.PATCH 格式：{tag!r}")
    return match.group("version")


def _read_regex(path: Path, pattern: re.Pattern[str]) -> str:
    match = pattern.search(path.read_text(encoding="utf-8-sig"))
    if match is None:
        raise ValueError(f"无法从 {path.as_posix()} 读取版本号")
    return match.group("version")


def read_versions(root: Path) -> dict[str, str]:
    """Read all version declarations used by source and Windows packaging."""
    root = root.resolve()
    pyproject = root / "backend/pyproject.toml"
    package_json = root / "frontend/package.json"
    package_lock = root / "frontend/package-lock.json"
    init_py = root / "backend/paper_splitter/__init__.py"
    installer = root / "packaging/windows/installer.iss"

    pyproject_data = tomllib.loads(pyproject.read_text(encoding="utf-8-sig"))
    package_data = json.loads(package_json.read_text(encoding="utf-8-sig"))
    lock_data = json.loads(package_lock.read_text(encoding="utf-8-sig"))
    lock_package_version = lock_data["packages"][""]["version"]
    if str(lock_data["version"]) != str(lock_package_version):
        raise ValueError(
            "frontend/package-lock.json 的顶层 version 与 packages[''].version 不一致"
        )

    return {
        "backend/pyproject.toml": str(pyproject_data["project"]["version"]),
        "backend/paper_splitter/__init__.py": _read_regex(init_py, _PYTHON_VERSION),
        "frontend/package.json": str(package_data["version"]),
        "frontend/package-lock.json": str(lock_data["version"]),
        "packaging/windows/installer.iss": _read_regex(installer, _INSTALLER_VERSION),
    }


def validate_release(root: Path, tag: str) -> str:
    """Validate a checkout and return the version represented by ``tag``."""
    version = parse_tag(tag)
    versions = read_versions(root)
    mismatches = {path: actual for path, actual in versions.items() if actual != version}
    if mismatches:
        details = ", ".join(f"{path}={actual!r}" for path, actual in mismatches.items())
        raise ValueError(f"Tag {tag} 的版本为 {version!r}，但项目版本不一致：{details}")
    return version


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", help="要验证的版本 Tag，例如 v1.2.0")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="项目根目录")
    args = parser.parse_args(argv)
    try:
        version = validate_release(args.root, args.tag)
    except (OSError, KeyError, TypeError, ValueError) as error:
        print(f"版本检查失败：{error}", file=sys.stderr)
        return 1
    print(f"版本检查通过：{args.tag} -> {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
