"""Match the tagged source review and its required ZIP members to the installed release."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path, PureWindowsPath
from zipfile import BadZipFile, ZipFile

if __package__:
    from .check_public_repo import check_paths
    from .release_inventory import REVIEW_PATH, SHA256, read_inventory
else:
    from check_public_repo import check_paths
    from release_inventory import REVIEW_PATH, SHA256, read_inventory


def required_materials(review, fingerprints, errors):
    if review.get("schema") != 1:
        raise ValueError("Expected source review schema 1")
    groups = review["groups"]
    files = {}
    for group, digest in fingerprints.items():
        row = groups.get(group)
        if not isinstance(row, dict):
            errors.append(f"{group}: missing review")
            continue
        if row.get("inventory_sha256") != digest:
            errors.append(f"{group}: installed inventory differs from the reviewed build")
        if not isinstance(row.get("basis"), str) or not row["basis"].strip():
            errors.append(f"{group}: missing source or license review basis")
        open_items = row.get("open_items")
        if not isinstance(open_items, list) or not all(isinstance(x, str) and x.strip() for x in open_items):
            errors.append(f"{group}: invalid open_items")
        else:
            errors.extend(f"{group}: {item}" for item in open_items)
        materials = row.get("materials")
        if not isinstance(materials, dict) or not materials:
            errors.append(f"{group}: no source or notice material recorded")
            continue
        for name, sha in materials.items():
            if not isinstance(sha, str) or not SHA256.fullmatch(sha) or (name in files and files[name] != sha):
                raise ValueError(f"{group}: invalid or conflicting SHA-256 for {name}")
            files[name] = sha
    for group in groups.keys() - fingerprints.keys():
        errors.append(f"{group}: reviewed component missing from installed inventory")
    return files


def check_sources(root: Path, version: str, inventory: Path, archive: Path) -> list[str]:
    *_, inputs = read_inventory(root, inventory, version)
    review = json.loads((root / REVIEW_PATH).read_bytes())
    errors = []
    files = required_materials(review, inputs, errors)
    # installer.iss installs this directory alongside the build's wheel notices.
    notice_dir = (root / "packaging/windows/licenses").resolve()
    for name, expected in review.get("tag_notices", {}).items():
        notice = notice_dir / name
        if (name != PureWindowsPath(name).name or notice.resolve().parent != notice_dir
                or not isinstance(expected, str) or not SHA256.fullmatch(expected)):
            raise ValueError(f"Invalid tagged notice: {name}")
        if not notice.is_file() or hashlib.sha256(notice.read_bytes()).hexdigest() != expected:
            errors.append(f"Missing or changed tagged notice: {name}")
    # Never extract an externally supplied source archive. Hash reviewed members in bounded chunks.
    with ZipFile(archive) as bundle:
        members = {}
        seen = set()
        allowed_dirs = {parent.as_posix() for name in files for parent in Path(name).parents}
        for item in bundle.infolist():
            name = item.filename
            parts = name.rstrip("/").split("/")
            if PureWindowsPath(name).drive or "\\" in name or any(p in {"", ".", ".."} for p in parts):
                raise ValueError(f"Unsafe ZIP member: {name}")
            folded = name.rstrip("/").casefold()
            if folded in seen:
                raise ValueError(f"Duplicate ZIP member: {name}")
            seen.add(folded)
            if ".git" in (part.lower() for part in parts) or check_paths(["third-party/" + "/".join(parts)]):
                errors.append(f"Local or private file in public archive: {name}")
            if item.is_dir():
                if name.rstrip("/") not in allowed_dirs:
                    errors.append(f"Unreviewed archive directory: {name}")
            else:
                members[name] = item
        errors.extend(f"Unreviewed archive member: {name}" for name in sorted(members.keys() - files.keys()))
        for name, expected in sorted(files.items()):
            if name not in members or members[name].file_size == 0:
                errors.append(f"Missing or empty material: {name}")
                continue
            with bundle.open(members[name]) as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    errors.append(f"Source/notice SHA-256 differs: {name}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--version", required=True)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--print-inputs", action="store_true", help="Print build group fingerprints for a new review")
    args = parser.parse_args()
    try:
        if args.print_inputs:
            *_, inputs = read_inventory(args.root, args.inventory, args.version)
            print(json.dumps(inputs, indent=2, sort_keys=True))
            return 0
        if not args.archive:
            parser.error("--archive is required when verifying release materials")
        errors = check_sources(args.root, args.version, args.inventory, args.archive)
        for error in errors:
            print(error, file=sys.stderr)
        return 1 if errors else 0
    except (BadZipFile, OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
