import argparse
import socket
import sys
import threading
import time
import webbrowser

import uvicorn

from sqlalchemy.engine import Engine

from paper_splitter.config import load_config
from paper_splitter.db import (
    dispose_engine,
    get_or_create_engine,
    run_db_migrations,
    session_scope,
)
from paper_splitter.services.paths import data_home
from paper_splitter.services.reparse import reparse_paper


def _build_engine_for_cli() -> Engine:
    # 默认 sqlite:///{data_home}/paper_splitter.db ——与 web 服务一致
    db_path = data_home() / 'paper_splitter.db'
    return get_or_create_engine(db_path)


def _list_all_paper_ids(engine) -> list[str]:
    from paper_splitter.models.paper import Paper
    with session_scope(engine) as s:
        return [p.id for p in s.query(Paper).order_by(Paper.id).all()]


def _connect_host(host: str) -> str:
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


def _wait_and_open_browser(
    host: str,
    port: int,
    *,
    url: str | None = None,
    open_fn=webbrowser.open,
    timeout: float = 15.0,
    interval: float = 0.1,
    connect_fn=socket.create_connection,
) -> bool:
    """轮询等待服务端口就绪后再打开浏览器，避免 CLI 冷启动白屏竞态。"""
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


def _serve(reload: bool = False) -> None:
    home = data_home()
    home.mkdir(parents=True, exist_ok=True)
    run_db_migrations(db_path=home / "paper_splitter.db")
    cfg = load_config()
    url = _format_url(cfg.server.host, cfg.server.port)
    print(f"ExamLoom starting on {url}" + (" (reload)" if reload else ""))
    # reload 模式下不自动开浏览器：reloader 会父子双进程,避免开两次
    if cfg.server.auto_open_browser and not reload:
        threading.Thread(
            target=_wait_and_open_browser,
            args=(cfg.server.host, cfg.server.port),
            kwargs={"url": url},
            daemon=True,
        ).start()
    uvicorn.run(
        "paper_splitter.main:create_app",
        factory=True,
        host=cfg.server.host,
        port=cfg.server.port,
        reload=reload,
    )


def _cmd_reparse(args: argparse.Namespace) -> None:
    if not args.all and not args.paper_id:
        print('ERROR: --all 或 --paper-id <id> 必选其一', file=sys.stderr)
        sys.exit(2)
    home = data_home()
    home.mkdir(parents=True, exist_ok=True)
    db_path = home / 'paper_splitter.db'
    run_db_migrations(db_path=db_path)
    engine = _build_engine_for_cli()
    try:
        if args.all:
            ids = _list_all_paper_ids(engine)
        else:
            ids = [args.paper_id]
        for pid in ids:
            try:
                stats = reparse_paper(engine, pid)
                print(f'{pid}: {stats}')
            except FileNotFoundError as e:
                print(f'{pid}: SKIP ({e})', file=sys.stderr)
    finally:
        dispose_engine(db_path)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--reload', action='store_true',
                        help='开发模式：代码改动自动重启（生产/打包勿用）')
    sub = parser.add_subparsers(dest='cmd')
    rp = sub.add_parser('reparse', help='重解析已上传试卷，覆盖 blocks（保留 id）')
    g = rp.add_mutually_exclusive_group()
    g.add_argument('--all', action='store_true', help='重解析所有试卷')
    g.add_argument('--paper-id', help='只重解析指定 id 的试卷')
    args = parser.parse_args()
    if args.cmd == 'reparse':
        _cmd_reparse(args)
    else:
        _serve(reload=args.reload)
