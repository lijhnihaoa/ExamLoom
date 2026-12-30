"""在线构建 Windows 安装器：联网安装依赖、下载原生工具，不依赖离线 kit。"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WINDOWS = Path(__file__).resolve().parent
REPO = WINDOWS.parents[1]
FRONTEND = REPO / "frontend"
BACKEND = REPO / "backend"


def run(args, cwd=None, env=None):
    subprocess.run([str(a) for a in args], cwd=cwd, env=env, check=True)


def main() -> int:
    gtk_bin = Path(os.environ["GTK3_RUNTIME_BIN"])
    libreoffice = Path(os.environ["LIBREOFFICE_DIR"])
    vc_runtime = Path(os.environ["VC_RUNTIME_DIR"])
    inno = Path(os.environ["INNO_ISCC"])
    output = Path(os.environ["OUTPUT_DIR"])

    # [1/4] 前端：在线 npm
    print("[1/4] Frontend (npm ci online)", flush=True)
    npm = shutil.which("npm.cmd") or shutil.which("npm") or "npm"
    run([npm, "ci"], cwd=FRONTEND)
    run([npm, "run", "build"], cwd=FRONTEND)

    # [2/4] 后端：在线 pip + PyInstaller（仅安装运行时依赖，避免混入 dev 测试包）
    print("[2/4] Backend (pip install online + PyInstaller)", flush=True)
    run([sys.executable, "-m", "pip", "install", "-e", "."], cwd=BACKEND)
    run([sys.executable, "-m", "pip", "install", "pyinstaller"], cwd=BACKEND)
    run([sys.executable, "-m", "pip", "check"], cwd=BACKEND)

    work = Path(tempfile.mkdtemp(prefix="pm-online-"))
    try:
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PIP_", "VIRTUAL_ENV", "CONDA_"))}
        env["GTK3_RUNTIME_BIN"] = str(gtk_bin)

        run([sys.executable, "-I", "-m", "PyInstaller", "--noconfirm",
             "--workpath", work / "pyi", "--distpath", work / "dist",
             WINDOWS / "PaperSplitter.spec"], cwd=BACKEND, env=env)
        dist = work / "dist" / "PaperSplitter"

        # [3/4] 收集许可证
        print("[3/4] collect_notices", flush=True)
        notices = work / "notices"
        run([sys.executable, "-I", WINDOWS / "collect_notices.py",
             "--analysis", work / "pyi" / "PaperSplitter" / "Analysis-00.toc",
             "--output", notices, "--gtk-bin", gtk_bin,
             "--libreoffice", libreoffice, "--vc-runtime", vc_runtime])

        # [4/4] 编译安装器
        print("[4/4] ISCC", flush=True)
        compiled = work / "compiled"
        compiled.mkdir()
        run([inno, "/Qp", f"/O{compiled}",
             f"/DAppDist={dist}", f"/DNoticesDir={notices}",
             f"/DLibreOfficeDir={libreoffice}", f"/DVCRuntimeDir={vc_runtime}",
             WINDOWS / "installer.iss"])

        output.mkdir(parents=True, exist_ok=True)
        artifacts = list(compiled.glob("ExamLoom-Setup-*.exe"))
        if not artifacts:
            raise FileNotFoundError(f"未在 {compiled} 找到安装器产物")
        for artifact in artifacts:
            shutil.copy2(artifact, output / artifact.name)
        print("OK:", [a.name for a in artifacts], flush=True)
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())