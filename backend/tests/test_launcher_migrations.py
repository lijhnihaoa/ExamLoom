import importlib.util
import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from sqlalchemy import create_engine, inspect

from paper_splitter.db import Base
import paper_splitter.models  # noqa: F401  确保所有 ORM 表已注册

LAUNCHER = Path(__file__).resolve().parents[2] / "packaging" / "windows" / "launcher.py"


def _load_launcher():
    spec = importlib.util.spec_from_file_location("ps_launcher", LAUNCHER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_run_migrations_creates_schema(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))

    backend = Path(__file__).resolve().parents[1]
    launcher = _load_launcher()
    launcher.run_migrations(backend / "alembic.ini", backend / "migrations")

    db = home / "paper_splitter.db"
    assert db.exists()
    from sqlalchemy.engine import URL
    engine = create_engine(URL.create("sqlite", database=str(db)))
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    assert "alembic_version" in tables
    assert "paper_manual_answers" in tables
    assert set(Base.metadata.tables.keys()).issubset(tables)


def test_run_migrations_percent_in_home_path(tmp_path, monkeypatch):
    home = tmp_path / "dir%20test"
    home.mkdir()
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))

    backend = Path(__file__).resolve().parents[1]
    launcher = _load_launcher()
    launcher.run_migrations(backend / "alembic.ini", backend / "migrations")

    db = home / "paper_splitter.db"
    assert db.exists()
    from sqlalchemy.engine import URL
    engine = create_engine(URL.create("sqlite", database=str(db)))
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    assert "paper_manual_answers" in tables
    assert set(Base.metadata.tables.keys()).issubset(tables)


def test_rotate_log_if_needed_rotates_and_replaces_backup(tmp_path):
    launcher = _load_launcher()
    log = tmp_path / "runtime.log"
    backup = tmp_path / "runtime.log.1"

    log.write_bytes(b"a" * 10)
    launcher.rotate_log_if_needed(log, max_bytes=20)
    assert log.exists()
    assert not backup.exists()

    backup.write_bytes(b"old-backup")
    log.write_bytes(b"b" * 30)
    launcher.rotate_log_if_needed(log, max_bytes=20)
    assert not log.exists()
    assert backup.read_bytes() == b"b" * 30


def _serve_once(status_code: int, body: bytes):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):  # noqa: A002
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def test_probe_port_state_detects_running_examloom():
    launcher = _load_launcher()
    payload = json.dumps({"status": "ok", "version": "1.2.1"}).encode("utf-8")
    server, thread = _serve_once(200, payload)
    try:
        port = server.server_address[1]
        assert launcher.probe_port_state("127.0.0.1", port) == "examloom_running"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_probe_port_state_detects_port_conflict():
    launcher = _load_launcher()
    payload = json.dumps({"service": "other"}).encode("utf-8")
    server, thread = _serve_once(200, payload)
    try:
        port = server.server_address[1]
        assert launcher.probe_port_state("127.0.0.1", port) == "port_in_use"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_probe_port_state_detects_free_port():
    launcher = _load_launcher()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        free_port = sock.getsockname()[1]
    assert launcher.probe_port_state("127.0.0.1", free_port) == "free"


def test_wait_and_open_browser_waits_for_port_ready():
    launcher = _load_launcher()
    attempts = 0
    opened: list[str] = []

    class DummySock:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_connect(addr, timeout=0.2):
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise OSError("not ready")
        return DummySock()

    ok = launcher.wait_and_open_browser(
        "127.0.0.1",
        4100,
        open_fn=opened.append,
        timeout=2.0,
        interval=0.01,
        connect_fn=fake_connect,
    )
    assert ok is True
    assert attempts == 3
    assert opened == ["http://127.0.0.1:4100"]


def test_wait_and_open_browser_skips_open_on_timeout():
    launcher = _load_launcher()
    opened: list[str] = []

    def always_fail(addr, timeout=0.2):
        raise OSError("refused")

    ok = launcher.wait_and_open_browser(
        "127.0.0.1",
        4100,
        open_fn=opened.append,
        timeout=0.05,
        interval=0.01,
        connect_fn=always_fail,
    )
    assert ok is False
    assert opened == []
