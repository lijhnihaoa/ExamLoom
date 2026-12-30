"""ExamLoom 冻结启动器（PyInstaller 入口）。

负责冻结环境下的：前端目录与 soffice 路径定位、首启数据库迁移、开浏览器、起 uvicorn。
非冻结环境下也可直接 `python packaging/windows/launcher.py` 跑（开发自测）。
"""
import os
import sys
import webbrowser
from pathlib import Path


def resolve_base() -> Path:
    """资源根目录。冻结时为 PyInstaller 解包目录 _MEIPASS，否则为仓库 backend 上级。"""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


def run_migrations(alembic_ini: Path, script_location: Path) -> None:
    """委托统一数据库迁移入口执行幂等迁移（兼容存量无版本数据库与含 % 路径）。"""
    from paper_splitter.db import run_db_migrations

    run_db_migrations(alembic_ini=alembic_ini, script_location=script_location)


def main() -> None:
    base = resolve_base()
    exe_dir = Path(sys.executable).parent if getattr(sys, "frozen", False) else base

    # 0) 冻结为无控制台的 windowed 应用 (console=False) 时 sys.stdout/stderr 为 None，
    #    uvicorn/alembic 的日志格式化器会调用 sys.stdout.isatty() 而崩溃
    #    （ValueError: Unable to configure formatter 'default'）。
    #    把为 None 的标准流重定向到数据目录下的 runtime.log（兼作目标机排错日志）。
    from paper_splitter.services.paths import data_home

    if sys.stdout is None or sys.stderr is None:
        log_dir = data_home()
        log_dir.mkdir(parents=True, exist_ok=True)
        _log_fp = open(log_dir / "runtime.log", "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = _log_fp
        if sys.stderr is None:
            sys.stderr = _log_fp

    # 1) 前端目录：打包后 frontend/dist 收进 _MEIPASS
    os.environ.setdefault("PAPER_SPLITTER_FRONTEND_DIST", str(base / "frontend" / "dist"))
    if getattr(sys, "frozen", False):
        os.environ.setdefault("FONTCONFIG_PATH", str(base / "etc" / "fonts"))

    # 2) 捆绑 soffice：安装目录 <exe目录>\libreoffice\program\soffice.exe
    soffice = exe_dir / "libreoffice" / "program" / "soffice.exe"
    if soffice.exists():
        os.environ.setdefault("PAPER_SPLITTER_SOFFICE", str(soffice))

    # 3) 首启迁移（幂等）。先确保数据目录存在，否则 sqlite 报 unable to open database file
    #    （与 cli.py 的 _serve 一致；冻结环境无 cli 入口，这里补上）。
    data_home().mkdir(parents=True, exist_ok=True)
    ini_path = base / "alembic.ini" if (base / "alembic.ini").exists() else base / "backend" / "alembic.ini"
    mig_path = base / "migrations" if (base / "migrations").exists() else base / "backend" / "migrations"
    run_migrations(ini_path, mig_path)

    # 4) 起服务 + 开浏览器
    from paper_splitter.config import load_config

    cfg = load_config()
    url = f"http://{cfg.server.host}:{cfg.server.port}"
    if cfg.server.auto_open_browser:
        webbrowser.open(url)

    import uvicorn

    uvicorn.run(
        "paper_splitter.main:create_app",
        factory=True,
        host=cfg.server.host,
        port=cfg.server.port,
        reload=False,
    )


if __name__ == "__main__":
    main()
