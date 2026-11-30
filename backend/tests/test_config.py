from pathlib import Path

from paper_splitter.config import load_config
from paper_splitter.services.paths import data_home


def test_load_default_config():
    cfg = load_config()
    assert cfg.server.port == 4100
    assert cfg.parser.concurrency == 2
    assert cfg.parser.confidence_structured_threshold == 0.75


def test_data_home_respects_env(monkeypatch, tmp_path):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    assert data_home() == tmp_path
