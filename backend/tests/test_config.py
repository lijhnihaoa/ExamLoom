import pytest

from paper_splitter.config import load_config
from paper_splitter.services.paths import data_home


def test_load_default_config(monkeypatch, tmp_path):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    cfg = load_config()
    assert cfg.server.host == "127.0.0.1"
    assert cfg.server.port == 4100
    assert cfg.server.auto_open_browser is True
    assert cfg.parser.concurrency == 2
    assert cfg.parser.max_file_mb == 50
    assert cfg.parser.confidence_structured_threshold == 0.75


def test_data_home_respects_env(monkeypatch, tmp_path):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    assert data_home() == tmp_path


def test_load_config_reads_data_home_config_yaml(monkeypatch, tmp_path):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        "server:\n  host: 127.0.0.2\n  port: 4321\n  auto_open_browser: false\n"
        "parser:\n  max_file_mb: 120\n",
        encoding="utf-8-sig",
    )

    cfg = load_config()
    assert cfg.server.host == "127.0.0.2"
    assert cfg.server.port == 4321
    assert cfg.server.auto_open_browser is False
    assert cfg.parser.max_file_mb == 120
    # 未声明字段保留默认值
    assert cfg.parser.concurrency == 2


def test_load_config_handles_empty_yaml(monkeypatch, tmp_path):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    (tmp_path / "config.yaml").write_text("", encoding="utf-8")
    cfg = load_config()
    assert cfg.server.port == 4100


def test_load_config_env_overrides_yaml(monkeypatch, tmp_path):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    (tmp_path / "config.yaml").write_text(
        "server:\n  host: 127.0.0.2\n  port: 4321\n  auto_open_browser: true\n"
        "parser:\n  max_file_mb: 80\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PAPER_SPLITTER_HOST", "0.0.0.0")
    monkeypatch.setenv("PAPER_SPLITTER_PORT", "5200")
    monkeypatch.setenv("PAPER_SPLITTER_AUTO_OPEN_BROWSER", "false")
    monkeypatch.setenv("PAPER_SPLITTER_MAX_FILE_MB", "200")

    cfg = load_config()
    assert cfg.server.host == "0.0.0.0"
    assert cfg.server.port == 5200
    assert cfg.server.auto_open_browser is False
    assert cfg.parser.max_file_mb == 200


@pytest.mark.parametrize(
    ("env_name", "env_value"),
    [
        ("PAPER_SPLITTER_PORT", "abc"),
        ("PAPER_SPLITTER_PORT", "0"),
        ("PAPER_SPLITTER_PORT", "70000"),
        ("PAPER_SPLITTER_AUTO_OPEN_BROWSER", "maybe"),
        ("PAPER_SPLITTER_MAX_FILE_MB", "0"),
        ("PAPER_SPLITTER_MAX_FILE_MB", "-5"),
    ],
)
def test_load_config_rejects_invalid_env_values(monkeypatch, tmp_path, env_name, env_value):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    monkeypatch.setenv(env_name, env_value)
    with pytest.raises(ValueError):
        load_config()
