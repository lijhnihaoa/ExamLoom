"""Extract only the verified dependency tree. Never run the kit's project checkout."""
import argparse
import json
import re
import shutil
from pathlib import Path, PureWindowsPath
from zipfile import ZipFile


def unpack(archive, destination):
    destination.mkdir(parents=True, exist_ok=False)
    with ZipFile(archive) as bundle:
        manifest = json.loads(bundle.read("KIT-INFO.json"))
        if manifest["target"] != "win32-x64" or not manifest["deps_sha256"]:
            raise ValueError("kit 的目标或依赖清单不正确")
        files = {entry.filename for entry in bundle.infolist() if entry.filename.startswith("deps/") and not entry.is_dir()}
        if files != {"deps/" + name for name in manifest["deps_sha256"]}:
            raise ValueError("kit 依赖目录与摘要清单不一致")
        seen = set()
        for name, digest in manifest["deps_sha256"].items():
            parts = name.split("/")
            if (not re.fullmatch(r"[a-fA-F0-9]{64}", digest)
                    or any(not part or part in (".", "..") or "\\" in part or ":" in part
                           or part != part.rstrip(" .") or PureWindowsPath(part).is_reserved() for part in parts)
                    or name.casefold() in seen):
                raise ValueError(f"无效的 kit 依赖条目：{name}")
            seen.add(name.casefold())
            target = destination.joinpath("deps", *parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open("deps/" + name) as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst, length=1024 * 1024)
        # The Tag's build.py checks each extracted file against these hashes.
        (destination / "KIT-INFO.json").write_bytes(bundle.read("KIT-INFO.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    unpack(args.archive, args.destination)
