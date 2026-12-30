import sys
from pathlib import Path
import pytest
from paper_splitter.cli import main


def test_cli_no_args_starts_server(monkeypatch, tmp_path):
    """无参数：调 uvicorn.run"""
    called = {}

    def fake_run(*args, **kwargs):
        called['args'] = args
        called['kwargs'] = kwargs

    monkeypatch.setattr(sys, 'argv', ['paper-splitter'])
    monkeypatch.setattr('paper_splitter.cli.uvicorn.run', fake_run)
    # 防止真打开浏览器
    monkeypatch.setattr('paper_splitter.cli.webbrowser.open', lambda *a, **k: None)
    monkeypatch.setattr('paper_splitter.cli.data_home', lambda: tmp_path)
    main()
    assert called, "uvicorn.run should be called"


def test_cli_reparse_paper_id_dispatch(monkeypatch, tmp_path):
    """--paper-id <id> 走 reparse 路径"""
    calls = []
    monkeypatch.setattr(sys, 'argv', ['paper-splitter', 'reparse', '--paper-id', 'P_TEST_123'])
    monkeypatch.setattr('paper_splitter.cli.data_home', lambda: tmp_path)
    monkeypatch.setattr('paper_splitter.cli.reparse_paper',
                        lambda engine, pid: calls.append(pid) or {'updated': 1})
    # build_engine / Paper 查询都跳过
    monkeypatch.setattr('paper_splitter.cli._build_engine_for_cli', lambda: object())
    main()
    assert calls == ['P_TEST_123']


def test_cli_reparse_all_dispatch(monkeypatch, tmp_path):
    """--all 收集所有 paper id 调一次 reparse_paper / paper"""
    calls = []
    monkeypatch.setattr(sys, 'argv', ['paper-splitter', 'reparse', '--all'])
    monkeypatch.setattr('paper_splitter.cli.data_home', lambda: tmp_path)
    monkeypatch.setattr('paper_splitter.cli.reparse_paper',
                        lambda engine, pid: calls.append(pid) or {'updated': 1})
    monkeypatch.setattr('paper_splitter.cli._build_engine_for_cli', lambda: object())
    monkeypatch.setattr('paper_splitter.cli._list_all_paper_ids',
                        lambda engine: ['A', 'B', 'C'])
    main()
    assert calls == ['A', 'B', 'C']


def test_cli_reparse_no_target_exits_nonzero(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, 'argv', ['paper-splitter', 'reparse'])
    monkeypatch.setattr('paper_splitter.cli.data_home', lambda: tmp_path)
    with pytest.raises(SystemExit) as ei:
        main()
    assert ei.value.code != 0


def test_serve_waits_for_port_in_daemon_thread_before_opening_browser(monkeypatch, tmp_path):
    """非 reload 模式下不应在 uvicorn.run 前同步调用 webbrowser.open，而应通过守护线程等待端口就绪。"""
    sync_open_called = []
    started_threads = []

    class FakeThread:
        def __init__(self, target=None, args=(), kwargs=None, daemon=False):
            self.target = target
            self.args = args
            self.kwargs = kwargs or {}
            self.daemon = daemon
            started_threads.append(self)

        def start(self):
            self.started = True

    monkeypatch.setattr(sys, 'argv', ['paper-splitter'])
    monkeypatch.setattr('paper_splitter.cli.data_home', lambda: tmp_path)
    monkeypatch.setattr('paper_splitter.cli.webbrowser.open', lambda *a, **k: sync_open_called.append(a))
    monkeypatch.setattr('paper_splitter.cli.uvicorn.run', lambda *a, **k: None)
    monkeypatch.setattr('paper_splitter.cli.threading.Thread', FakeThread)
    main()

    assert sync_open_called == []
    assert len(started_threads) == 1
    assert started_threads[0].daemon is True
    assert started_threads[0].started is True


def test_wait_and_open_browser_waits_until_ready():
    from paper_splitter.cli import _wait_and_open_browser

    attempts = {'count': 0}
    opened = []

    class DummyConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_connect(addr, timeout=0.2):
        attempts['count'] += 1
        if attempts['count'] < 3:
            raise OSError('connection refused')
        return DummyConn()

    ok = _wait_and_open_browser(
        '0.0.0.0',
        4100,
        open_fn=lambda url: opened.append(url),
        timeout=2.0,
        interval=0.01,
        connect_fn=fake_connect,
    )
    assert ok is True
    assert attempts['count'] == 3
    assert opened == ['http://127.0.0.1:4100']

