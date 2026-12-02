"""Build the Windows installer using only the extracted offline kit and Windows."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WINDOWS = Path(__file__).resolve().parents[1]
REPO = WINDOWS.parents[1]
FRONTEND = REPO / "frontend"
BACKEND = REPO / "backend"


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build(deps, output):
    manifest = deps.parent / "KIT-INFO.json"
    if manifest.is_file():
        print("Checking offline kit files...", flush=True)
        for rel, expected in json.loads(manifest.read_text("utf-8"))["deps_sha256"].items():
            if sha256(deps / rel) != expected:
                raise ValueError(f"Damaged offline kit file: {rel}")
    lock = WINDOWS / "offline/requirements-win-x64.lock"
    if sha256(deps / "requirements-win-x64.lock") != sha256(lock):
        raise ValueError("Python dependency lock differs from the source checkout")
    required = [
        "node/node.exe", "node/node_modules/npm/bin/npm-cli.js", "inno/ISCC.exe",
        "inno/Languages/ChineseSimplified.isl", "libreoffice/program/soffice.exe",
        "libreoffice/program/soffice.bin", "libreoffice/program/swlo.dll",
        "gtk/etc/fonts/fonts.conf", "vc-runtime/msvcp140.dll", "vc-runtime/vcruntime140_1.dll",
    ]
    for rel in required:
        if not (deps / rel).is_file():
            raise FileNotFoundError(deps / rel)
    version = json.loads((FRONTEND / "package.json").read_text("utf-8"))["version"]
    artifact = output / f"PaperSplitter-Setup-v{version}.exe"
    if artifact.exists():
        raise FileExistsError(f"Choose a new output directory: {artifact}")
    output.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix="pm-") as tmp, tempfile.TemporaryDirectory(dir=output) as compiled:
        work = Path(tmp)
        venv = work / "venv"
        python = venv / "Scripts/python.exe"
        system = Path(os.environ["SystemRoot"])
        # Child processes must not pick up Python, npm, GTK or Office from the build machine.
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(
            ("PIP_", "PYTHON", "NPM_", "NODE_", "VIRTUAL_ENV", "CONDA_"))}
        # Locked wheels target Windows x64, including SQLAlchemy's platform-specific greenlet dependency.
        # Launchers may clear this variable; pip must resolve the same target locally and on a runner.
        env.update({
            "PROCESSOR_ARCHITECTURE": "AMD64",
            "PATH": os.pathsep.join(map(str, [deps / "node", venv / "Scripts", deps / "vc-runtime",
                                              deps / "gtk/bin", system / "System32", system])),
            "PIP_CONFIG_FILE": os.devnull, "PIP_NO_INDEX": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1",
            "PIP_NO_CACHE_DIR": "1", "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1",
            "NPM_CONFIG_USERCONFIG": str(work / "user.npmrc"), "NPM_CONFIG_GLOBALCONFIG": str(work / "global.npmrc"),
            "NPM_CONFIG_OFFLINE": "true", "NPM_CONFIG_UPDATE_NOTIFIER": "false",
            "PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD": "1", "GTK3_RUNTIME_BIN": str(deps / "gtk/bin"),
            "WEASYPRINT_DLL_DIRECTORIES": str(deps / "gtk/bin"), "FONTCONFIG_PATH": str(deps / "gtk/etc/fonts"),
            "PYINSTALLER_CONFIG_DIR": str(work / "pyi-cache"),
        })

        def run(args, cwd=BACKEND):
            subprocess.run(list(map(str, args)), cwd=cwd, env=env, check=True)

        print("[1/4] Frontend (offline npm cache)", flush=True)
        cache = work / "npm-cache"
        shutil.copytree(deps / "npm-cache/_cacache", cache / "_cacache")
        npm = [deps / "node/node.exe", deps / "node/node_modules/npm/bin/npm-cli.js"]
        run(npm + ["ci", "--offline", "--ignore-scripts", "--include=dev", "--include=optional",
                   "--no-audit", "--no-fund", "--cache", cache], FRONTEND)
        run(npm + ["run", "build"], FRONTEND)
        print("[2/4] Backend (hashed local wheels)", flush=True)
        run([sys.executable, "-I", "-B", "-m", "venv", venv])
        # CPython 3.8+ does not use PATH when loading a .pyd's dependencies.
        # This also applies to PyInstaller's child interpreters during analysis.
        search_path = venv / "Lib/site-packages/papermaker_build_dlls.pth"
        vc_dir = ascii(str(deps / "vc-runtime"))
        search_path.write_text(
            f"import os; os._papermaker_build_dlls = os.add_dll_directory({vc_dir})\n",
            encoding="ascii",
        )
        pip = [python, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check"]
        run(pip + ["install", "--no-cache-dir", "--no-index", "--find-links", deps / "wheels",
                   "--require-hashes", "-r", lock])
        run(pip + ["install", "--no-cache-dir", "--no-index", "--no-build-isolation", "--no-deps", "-e", BACKEND])
        run(pip + ["check"])
        print("[3/4] Freeze and collect licenses", flush=True)
        run([python, "-I", "-m", "PyInstaller", "--noconfirm", "--workpath", work / "pyi",
             "--distpath", work / "dist", WINDOWS / "PaperSplitter.spec"])
        dist = work / "dist/PaperSplitter"
        # Use app-local Microsoft libraries even when PyInstaller found a host copy.
        for dll in (deps / "vc-runtime").glob("*.dll"):
            shutil.copy2(dll, dist / "_internal" / dll.name)
        notices = work / "notices"
        run([python, "-I", WINDOWS / "collect_notices.py", "--analysis", work / "pyi/PaperSplitter/Analysis-00.toc",
             "--output", notices, "--gtk-bin", deps / "gtk/bin", "--libreoffice", deps / "libreoffice",
             "--vc-runtime", deps / "vc-runtime"])
        print("[4/4] Build installer", flush=True)
        run([deps / "inno/ISCC.exe", "/Qp", f"/O{compiled}", f"/DAppDist={dist}", f"/DNoticesDir={notices}",
             f"/DLibreOfficeDir={deps / 'libreoffice'}", f"/DVCRuntimeDir={deps / 'vc-runtime'}",
             WINDOWS / "installer.iss"])
        (Path(compiled) / artifact.name).rename(artifact)
    print(artifact, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deps", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    build(args.deps.resolve(), args.output.resolve())
