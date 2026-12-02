"""Package a committed source tree and prepared dependencies as an offline Windows ZIP."""
import argparse
import hashlib
import json
import os
import subprocess
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TOOLS = ("python", "wheels", "requirements-win-x64.lock", "node", "inno", "NODE-INNO.md",
         "npm-cache/_cacache", "npm-cache/packages.json", "npm-cache/sources",
         "libreoffice", "gtk", "vc-runtime")
LOCAL_ONLY = {".git", ".claude", ".claude.json", ".codex", ".superpowers", ".agents",
              "agents.md", "claude.md", "claude.local.md"}


def files(entry):
    if entry.is_file():
        yield entry
    elif entry.is_dir():
        for directory, subdirs, names in os.walk(entry):
            subdirs[:] = sorted(d for d in subdirs if d != "__pycache__")
            for name in sorted(names):
                if not name.lower().endswith((".pyc", ".pyo")):
                    yield Path(directory, name)
    else:
        raise FileNotFoundError(entry)


def pack(repo, deps, output, deps_only=False):
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    commit = subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip()
    manifest = {"source_commit": commit, "target": "win32-x64", "deps_sha256": {}}
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        public = Path(tmp) / "tracked.zip"
        bundle = Path(tmp) / "kit.zip"
        with zipfile.ZipFile(bundle, "x", zipfile.ZIP_DEFLATED, compresslevel=3) as out:
            if not deps_only:
                subprocess.run(["git", "-C", repo, "archive", "--format=zip", "-o", public, commit], check=True)
                with zipfile.ZipFile(public) as src:
                    for info in src.infolist():
                        parts = {s.casefold() for s in Path(info.filename).parts}
                        if parts & (LOCAL_ONLY | {"private", ".planning", "test_paper", ".env", "node_modules", ".venv"}):
                            raise ValueError(f"Local file in source revision: {info.filename}")
                        if not info.is_dir():
                            out.writestr("source/" + info.filename, src.read(info))
                    out.writestr("build.cmd", src.read("packaging/windows/offline/build.cmd"))
            else:
                del manifest["source_commit"]
            for rel in TOOLS:
                for file in files(deps / rel):
                    name = file.relative_to(deps).as_posix()
                    if LOCAL_ONLY.intersection(name.casefold().split("/")) or file.is_symlink():
                        raise ValueError(f"Unexpected file in dependency distribution: {name}")
                    h = hashlib.sha256()
                    with file.open("rb") as inp, out.open("deps/" + name, "w") as dest:
                        while chunk := inp.read(1024 * 1024):
                            h.update(chunk)
                            dest.write(chunk)
                    manifest["deps_sha256"][name] = h.hexdigest()
            out.writestr("KIT-INFO.json", json.dumps(manifest, sort_keys=True, indent=2) + "\n")
        bundle.rename(output)
    print(f"{output} ({len(manifest['deps_sha256'])} dependency files, source {commit})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT, help="public source checkout, exports HEAD only")
    parser.add_argument("--deps", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--deps-only", action="store_true", help="build input for Actions; excludes project files")
    args = parser.parse_args()
    pack(args.repo.resolve(), args.deps.resolve(), args.output.resolve(), args.deps_only)
