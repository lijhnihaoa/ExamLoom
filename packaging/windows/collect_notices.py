"""Collect local license files for a Windows build, without fetching or modifying inputs."""

import argparse
import ast
import configparser
import hashlib
import json
import os
import re
import shutil
import sys
from importlib import metadata
from pathlib import Path


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
LEGAL_NAME = re.compile(r"^(licen[sc]es?|copying|copyright|notice[s]?|ofl)([._-].*)?$", re.I)
LEGAL_DIRS = {"license", "licence", "licenses", "licences"}


def copy(source, dest):
    if not source.is_file() or not source.stat().st_size:
        raise ValueError(f"Missing or empty notice: {source}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def key(path):
    # PyInstaller may expand Windows 8.3 paths that still appear in wheel RECORD locations.
    return os.path.normcase(os.path.realpath(path))


def find_vendored_license(base_name, version, licenses_dir=None):
    """按精确版本、无版本号通用补丁、同包名前缀版本文件三级顺序查找许可补丁。"""
    root = Path(licenses_dir) if licenses_dir is not None else HERE / "licenses"
    exact = root / f"{base_name}-{version}.txt"
    if exact.is_file():
        return exact
    generic = root / f"{base_name}.txt"
    if generic.is_file():
        return generic
    pattern = re.compile(rf"^{re.escape(base_name)}-(\d+(?:\.\d+)*)\.txt$")
    candidates = []
    target_major = version.split(".", 1)[0]
    if root.is_dir():
        for entry in root.iterdir():
            if not entry.is_file():
                continue
            match = pattern.fullmatch(entry.name)
            if not match:
                continue
            ver_tuple = tuple(int(part) for part in match.group(1).split("."))
            same_major = 1 if match.group(1).split(".", 1)[0] == target_major else 0
            candidates.append((same_major, ver_tuple, entry))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return candidates[0][2]


def python_notices(analysis, out, review):
    # PyInstaller's analysis stores (destination, original path, entry type)
    # triples for modules, binaries and data. Match origins to wheel RECORDs.
    toc = ast.literal_eval(analysis.read_text(encoding="utf-8"))
    origins = {
        key(row[1]) for group in toc if isinstance(group, list)
        for row in group if isinstance(row, tuple) and len(row) == 3
        and isinstance(row[1], str) and os.path.isabs(row[1])
    }
    if not origins:
        raise ValueError(f"No PyInstaller input files found: {analysis}")
    packages = {}
    for dist in metadata.distributions():
        name = dist.metadata["Name"]
        if name.lower() == "paper-splitter":
            continue
        files = dist.files or []
        owned = {key(dist.locate_file(item)) for item in files} & origins
        if not owned and name.lower() != "pyinstaller":
            continue
        origins -= owned
        target = out / "python" / f"{name}-{dist.version}"
        count = 0
        for item in files:
            rel = Path(item)
            if rel.is_absolute() or ".." in rel.parts:
                continue
            if not (LEGAL_NAME.fullmatch(rel.name) or LEGAL_DIRS.intersection(
                part.lower() for part in rel.parts[:-1]
            )):
                continue
            copy(Path(dist.locate_file(item)), target / rel)
            count += 1
        # Some wheels carry the full grant only in the License metadata field.
        declared = dist.metadata.get("License") or ""
        if declared:
            target.mkdir(parents=True, exist_ok=True)
            (target / "METADATA-License.txt").write_text(declared + "\n", encoding="utf-8")
        vendored = find_vendored_license(name.lower(), dist.version)
        if not count and vendored is not None:
            copy(vendored, target / vendored.name)
        if not count and vendored is None and not ("copyright" in declared.lower() and len(declared) > 600):
            review.append(f"Python {name} {dist.version}: no full license text identified")
        packages[name] = dist.version
    if not {"pymupdf", "pyinstaller"} <= {name.lower() for name in packages}:
        raise ValueError("Run with the Python installation that produced Analysis-00.toc (PyMuPDF missing)")
    unmatched = sorted({Path(p).name for p in origins if "site-packages" in Path(p).parts})
    if unmatched:
        review.append("Unmatched site-packages inputs: " + ", ".join(unmatched))
    # The interpreter DLL and standard library are not wheel distributions.
    copy(Path(sys.base_prefix) / "LICENSE.txt", out / "python" / "CPython-LICENSE.txt")
    return dict(sorted(packages.items(), key=lambda pair: pair[0].lower()))


def node_notices(frontend, out, review):
    lock = json.loads((frontend / "package-lock.json").read_text(encoding="utf-8"))
    packages = {}
    for rel, entry in lock["packages"].items():
        if not rel or entry.get("dev"):
            continue
        directory = frontend / rel
        if not directory.is_dir() and entry.get("optional"):
            continue
        package = json.loads((directory / "package.json").read_text(encoding="utf-8"))
        if package["version"] != entry["version"]:
            raise ValueError(f"Lockfile mismatch: {rel}; run npm ci in the build checkout")
        name, version = package["name"], package["version"]
        packages[rel] = version
        target = out / "npm" / f"{name.replace('/', '+')}-{version}"
        notices = [p for p in directory.iterdir() if p.is_file() and LEGAL_NAME.fullmatch(p.name)]
        for p in notices:
            copy(p, target / p.name)
        if not notices:
            vendored = find_vendored_license(name.replace("/", "+"), version)
            if vendored is not None:
                copy(vendored, target / vendored.name)
            else:
                review.append(f"npm {name} {version}: no license file in package")
    return packages


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis", type=Path, required=True, help="Analysis-00.toc from this freeze")
    parser.add_argument("--output", type=Path, required=True, help="new or empty staging directory")
    parser.add_argument("--frontend", type=Path, default=REPO / "frontend")
    parser.add_argument("--libreoffice", type=Path, default=HERE / "vendor" / "libreoffice")
    parser.add_argument("--gtk-bin", type=Path, required=True)
    parser.add_argument("--vc-runtime", type=Path, required=True)
    args = parser.parse_args()
    out = args.output.resolve()
    if out.exists() and any(out.iterdir()):
        raise ValueError(f"Choose a fresh output directory: {out}")
    out.mkdir(parents=True, exist_ok=True)
    review = []
    lo = args.libreoffice
    for filename in ("license.txt", "NOTICE", "LICENSE.html", "program/version.ini", "program/soffice.exe"):
        if not (lo / filename).is_file():
            raise ValueError(f"Incomplete LibreOffice distribution: {lo / filename}")
    version = configparser.ConfigParser(interpolation=None)
    version.read(lo / "program/version.ini", encoding="utf-8-sig")
    inventory = {
        "scope": "Python inputs matched to wheel records; installed production npm tree (may include unused code).",
        "python": sys.version.split()[0],
        "python_packages": python_notices(args.analysis, out, review),
        "npm_packages": node_notices(args.frontend, out, review),
        "package_lock_sha256": digest(args.frontend / "package-lock.json"),
        "libreoffice_buildid": version.get("Version", "buildid"),
        "libreoffice_soffice_sha256": digest(lo / "program/soffice.exe"),
        "review": review,
    }
    import pymupdf
    inventory["mupdf_version"] = pymupdf.mupdf_version
    for name, folder, required in (("gtk", args.gtk_bin, "libpangoft2-1.0-0.dll"),
                                   ("vc_runtime", args.vc_runtime, "msvcp140.dll")):
        if not (folder / required).is_file():
            raise FileNotFoundError(folder / required)
        inventory[name + "_dlls_sha256"] = {
            dll.name: digest(dll) for dll in sorted(folder.glob("*.dll"))
        }
    copy(args.gtk_bin.parent / "gtk3-runtime/license.txt", out / "gtk/runtime-notice.txt")
    # Some standalone Python builds ship additional notices beside the interpreter.
    for notice in Path(sys.base_prefix).glob("LICENSE*"):
        if notice.is_file() and notice.name.lower() != "license.txt":
            copy(notice, out / "python" / notice.name)
    review.append("GTK runtime: match DLLs to upstream terms, notices and corresponding sources.")
    review.append("Supply matching Corresponding Source, build scripts and required third-party source access separately.")
    (out / "inventory.json").write_text(json.dumps(inventory, ensure_ascii=False,
        indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{len(inventory['python_packages'])} Python distributions; "
          f"{len(inventory['npm_packages'])} npm entries. Review {out / 'inventory.json'} before distribution.")


if __name__ == "__main__":
    main()
