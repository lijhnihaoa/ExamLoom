"""Stage the Windows runtime from the pinned upstream distributions."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path


def check(path, expected):
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"Unexpected distribution: {path} (SHA-256 {actual})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("deps", "gtk", "libreoffice", "vc-cab"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    check(args.gtk / "bin/libgtk-3-0.dll", "920a2c35146d75ba28fe73e57686f57d3f5359da211162d6c448c1939373fa04")
    check(args.libreoffice / "program/soffice.exe", "3c24436274cb9b5ccd363a517b377d07991eae82072690227e41c62ca9ca718b")
    check(args.vc_cab, "c346d91193246b18301cce532f2ae784fb377cb068d77bd22edec238e5746aa7")
    args.deps.mkdir(parents=True, exist_ok=True)
    names = ("gtk", "libreoffice", "vc-runtime")
    for name in names:
        if (args.deps / name).exists():
            raise FileExistsError(f"Choose a fresh staging directory: {args.deps / name}")
    with tempfile.TemporaryDirectory(dir=args.deps) as tmp:
        work = Path(tmp)
        gtk = work / "gtk"
        (gtk / "bin").mkdir(parents=True)
        # PE imports of the Pango, Fontconfig and Cairo entry points used for PDF.
        # Avoid GTK UI plugins with unrelated codecs and missing optional dependencies.
        native = json.loads(Path(__file__).with_name("gtk-dlls.json").read_text("utf-8"))
        for name, expected in native.items():
            dll = args.gtk / "bin" / name
            check(dll, expected)
            shutil.copy2(dll, gtk / "bin")
        shutil.copytree(args.gtk / "etc/fonts", gtk / "etc/fonts")
        (gtk / "gtk3-runtime").mkdir()
        shutil.copy2(args.gtk / "gtk3-runtime/license.txt", gtk / "gtk3-runtime")
        shutil.copytree(args.libreoffice, work / "libreoffice",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"))
        vc = work / "vc-runtime"
        vc.mkdir()
        subprocess.run(["expand.exe", "-F:*.dll_amd64", str(args.vc_cab), str(vc)], check=True)
        for dll in vc.glob("*.dll_amd64"):
            dll.rename(dll.with_suffix(".dll"))
        if not (vc / "msvcp140.dll").is_file() or not (vc / "vcruntime140_1.dll").is_file():
            raise ValueError("Incomplete Microsoft VC++ x64 runtime")
        for name in names:
            (work / name).rename(args.deps / name)


if __name__ == "__main__":
    main()
