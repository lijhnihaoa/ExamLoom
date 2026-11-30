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
