"""ExamLoom 冻结启动器（PyInstaller 入口）。

负责冻结环境下的：前端目录与 soffice 路径定位、日志轮转、单实例复用与端口冲突检测、
首启数据库迁移、端口就绪后再开浏览器、起 uvicorn。
非冻结环境下也可直接 `python packaging/windows/launcher.py` 跑（开发自测）。
"""
import ctypes
import json
import os
import socket
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

LOG_MAX_BYTES = 5 * 1024 * 1024
_MB_ICONERROR = 0x10


def resolve_base() -> Path:
    """资源根目录。冻结时为 PyInstaller 解包目录 _MEIPASS，否则为仓库 backend 上级。"""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


def run_migrations(alembic_ini: Path, script_location: Path) -> None:
    """委托统一数据库迁移入口执行幂等迁移（兼容存量无版本数据库与含 % 路径）。"""
    from paper_splitter.db import run_db_migrations

    run_db_migrations(alembic_ini=alembic_ini, script_location=script_location)


def rotate_log_if_needed(log_path: Path, max_bytes: int = LOG_MAX_BYTES) -> None:
    """日志文件超出阈值时轮转为 .1 备份（覆盖旧备份），防止无限追加。"""
    if log_path.is_file() and log_path.stat().st_size > max_bytes:
        backup = log_path.with_name(f"{log_path.name}.1")
        os.replace(log_path, backup)


def _connect_host(host: str) -> str:
    """将通配监听地址映射为本机回环地址，便于探测与打开浏览器。"""
    stripped = host.strip()
    if stripped == "0.0.0.0":
        return "127.0.0.1"
    if stripped == "::":
        return "::1"
    return stripped


def _format_url(host: str, port: int) -> str:
    connect_host = _connect_host(host)
    if ":" in connect_host and not connect_host.startswith("["):
        return f"http://[{connect_host}]:{port}"
    return f"http://{connect_host}:{port}"


def probe_port_state(host: str, port: int, timeout: float = 0.5) -> str:
    """探测目标端口状态：free / examloom_running / port_in_use。"""
    connect_host = _connect_host(host)
    try:
        with socket.create_connection((connect_host, port), timeout=timeout):
            pass
    except OSError:
        return "free"

    health_url = f"{_format_url(host, port)}/api/health"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(health_url, timeout=timeout) as resp:
            if getattr(resp, "status", 200) != 200:
                return "port_in_use"
            data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, dict) and data.get("status") == "ok":
                return "examloom_running"
    except (urllib.error.URLError, OSError, ValueError):
        return "port_in_use"
    return "port_in_use"


def wait_and_open_browser(
    host: str,
    port: int,
    *,
    url: str | None = None,
    open_fn=webbrowser.open,
    timeout: float = 15.0,
    interval: float = 0.1,
    connect_fn=socket.create_connection,
) -> bool:
    """轮询等待服务端口就绪后再打开浏览器，避免冷启动 ERR_CONNECTION_REFUSED 白屏。"""
    target_host = _connect_host(host)
    target_url = url or _format_url(host, port)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with connect_fn((target_host, port), timeout=0.2):
                open_fn(target_url)
                return True
        except OSError:
            time.sleep(interval)
    return False


def show_error_dialog(title: str, message: str) -> None:
    """记录错误日志，并在 Windows 冻结 GUI 环境下弹出友好错误对话框。"""
    if sys.stderr is not None:
        print(f"[ExamLoom] {title}: {message}", file=sys.stderr, flush=True)
    if getattr(sys, "frozen", False) and os.name == "nt":
        try:
            ctypes.windll.user32.MessageBoxW(None, message, title, _MB_ICONERROR)
        except Exception:
            pass


def main() -> None:
    base = resolve_base()
    exe_dir = Path(sys.executable).parent if getattr(sys, "frozen", False) else base

    # 0) 冻结为无控制台的 windowed 应用 (console=False) 时 sys.stdout/stderr 为 None，
    #    uvicorn/alembic 的日志格式化器会调用 sys.stdout.isatty() 而崩溃。
    #    先做日志轮转，再把为 None 的标准流重定向到数据目录下的 runtime.log。
    from paper_splitter.services.paths import data_home

    log_dir = data_home()
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "runtime.log"
    if sys.stdout is None or sys.stderr is None:
        rotate_log_if_needed(log_path)
        _log_fp = open(log_path, "a", encoding="utf-8", buffering=1)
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

    # 3) 读取配置并检查单实例复用 / 端口冲突（在跑迁移与启动 uvicorn 之前）
    from paper_splitter.config import load_config

    try:
        cfg = load_config()
    except Exception as exc:
        if sys.stderr is not None:
            traceback.print_exc(file=sys.stderr)
        show_error_dialog(
            "织卷 ExamLoom 配置错误",
            f"无法读取配置：{exc}\n\n"
            f"请检查 %USERPROFILE%\\.paper_splitter\\config.yaml 或环境变量。\n"
            f"日志路径：{log_path}",
        )
        raise SystemExit(1) from exc

    url = _format_url(cfg.server.host, cfg.server.port)
    state = probe_port_state(cfg.server.host, cfg.server.port)
    if state == "examloom_running":
        if cfg.server.auto_open_browser:
            webbrowser.open(url)
        return
    if state == "port_in_use":
        show_error_dialog(
            "织卷 ExamLoom 启动失败",
            f"端口 {cfg.server.host}:{cfg.server.port} 已被其他程序占用。\n\n"
            "可通过 %USERPROFILE%\\.paper_splitter\\config.yaml 中的 server.port，"
            "或环境变量 PAPER_SPLITTER_PORT 修改端口后重试。\n\n"
            f"日志路径：{log_path}",
        )
        raise SystemExit(1)

    # 4) 首启迁移（幂等）。失败时写日志并弹窗告知用户，避免静默闪退。
    ini_path = base / "alembic.ini" if (base / "alembic.ini").exists() else base / "backend" / "alembic.ini"
    mig_path = base / "migrations" if (base / "migrations").exists() else base / "backend" / "migrations"
    try:
        run_migrations(ini_path, mig_path)
    except Exception as exc:
        if sys.stderr is not None:
            traceback.print_exc(file=sys.stderr)
        show_error_dialog(
            "织卷 ExamLoom 数据库升级失败",
            f"数据库升级失败：{exc}\n\n请查看日志获取详情：\n{log_path}",
        )
        raise SystemExit(1) from exc

    # 5) 端口就绪后再开浏览器 + 起服务
    if cfg.server.auto_open_browser:
        threading.Thread(
            target=wait_and_open_browser,
            args=(cfg.server.host, cfg.server.port),
            kwargs={"url": url},
            daemon=True,
        ).start()

    import uvicorn

    try:
        uvicorn.run(
            "paper_splitter.main:create_app",
            factory=True,
            host=cfg.server.host,
            port=cfg.server.port,
            reload=False,
        )
    except OSError as exc:
        if sys.stderr is not None:
            traceback.print_exc(file=sys.stderr)
        show_error_dialog(
            "织卷 ExamLoom 启动失败",
            f"无法监听 {cfg.server.host}:{cfg.server.port}（{exc}）。\n\n"
            "可通过 %USERPROFILE%\\.paper_splitter\\config.yaml 中的 server.port，"
            "或环境变量 PAPER_SPLITTER_PORT 修改端口后重试。\n\n"
            f"日志路径：{log_path}",
        )
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
