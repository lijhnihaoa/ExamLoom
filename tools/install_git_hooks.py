#!/usr/bin/env python3
"""把 tools/git-hooks/* 装到 .git/hooks/, 加可执行权限。"""
import shutil
import stat
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "tools" / "git-hooks"
DST = REPO / ".git" / "hooks"


def main() -> int:
    if not (REPO / ".git").exists():
        print(f"❌ 不在 git 仓库根目录: {REPO}", file=sys.stderr)
        return 1
    if not SRC.exists():
        print(f"❌ 找不到 hook 源目录: {SRC}", file=sys.stderr)
        return 1
    DST.mkdir(parents=True, exist_ok=True)

    installed = 0
    for src in SRC.iterdir():
        if not src.is_file():
            continue
        dst = DST / src.name
        shutil.copy2(src, dst)
        # +x for owner / group / others
        dst.chmod(dst.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        print(f"✓ {src.name} → {dst}")
        installed += 1

    if installed == 0:
        print("(没找到任何 hook)")
    else:
        print(f"\n装好 {installed} 个 hook。卸载: rm .git/hooks/<name>")
    return 0


if __name__ == "__main__":
    sys.exit(main())
