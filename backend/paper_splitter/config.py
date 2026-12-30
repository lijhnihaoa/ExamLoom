import os
from pathlib import Path

import yaml
from pydantic import BaseModel

from paper_splitter.services.paths import data_home


class ServerCfg(BaseModel):
    host: str = "127.0.0.1"
    port: int = 4100
    auto_open_browser: bool = True


class ParserCfg(BaseModel):
    concurrency: int = 2
    max_file_mb: int = 50
    max_queue: int = 20
    confidence_structured_threshold: float = 0.75
    confidence_low_threshold: float = 0.5


class ExporterCfg(BaseModel):
    default_paper: str = "A4"
    default_margin: str = "normal"


class LogCfg(BaseModel):
    level: str = "INFO"
    retain_days: int = 30


class Config(BaseModel):
    server: ServerCfg = ServerCfg()
    parser: ParserCfg = ParserCfg()
    exporter: ExporterCfg = ExporterCfg()
    log: LogCfg = LogCfg()


def _parse_bool_env(name: str, raw: str) -> bool:
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"环境变量 {name} 的布尔值无效：{raw!r}")


def _parse_int_env(name: str, raw: str, *, minimum: int, maximum: int | None = None) -> int:
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"环境变量 {name} 必须是整数：{raw!r}") from exc
    if value < minimum or (maximum is not None and value > maximum):
        raise ValueError(f"环境变量 {name} 超出允许范围：{value}")
    return value


def load_config(path: Path | None = None) -> Config:
    """加载配置，优先级：默认值 < config.yaml（默认 data_home()/config.yaml） < 环境变量。"""
    config_path = path if path is not None else data_home() / "config.yaml"
    if config_path.exists():
        raw = yaml.safe_load(config_path.read_text("utf-8-sig")) or {}
        if not isinstance(raw, dict):
            raise ValueError(f"配置文件格式无效（应为 YAML 映射）：{config_path}")
        cfg = Config(**raw)
    else:
        cfg = Config()

    server_updates: dict[str, object] = {}
    env_host = os.environ.get("PAPER_SPLITTER_HOST")
    if env_host is not None and env_host.strip():
        server_updates["host"] = env_host.strip()
    env_port = os.environ.get("PAPER_SPLITTER_PORT")
    if env_port is not None and env_port.strip():
        server_updates["port"] = _parse_int_env(
            "PAPER_SPLITTER_PORT", env_port, minimum=1, maximum=65535
        )
    env_open = os.environ.get("PAPER_SPLITTER_AUTO_OPEN_BROWSER")
    if env_open is not None and env_open.strip():
        server_updates["auto_open_browser"] = _parse_bool_env(
            "PAPER_SPLITTER_AUTO_OPEN_BROWSER", env_open
        )

    parser_updates: dict[str, object] = {}
    env_max_mb = os.environ.get("PAPER_SPLITTER_MAX_FILE_MB")
    if env_max_mb is not None and env_max_mb.strip():
        parser_updates["max_file_mb"] = _parse_int_env(
            "PAPER_SPLITTER_MAX_FILE_MB", env_max_mb, minimum=1
        )

    updates: dict[str, object] = {}
    if server_updates:
        updates["server"] = cfg.server.model_copy(update=server_updates)
    if parser_updates:
        updates["parser"] = cfg.parser.model_copy(update=parser_updates)
    if updates:
        cfg = cfg.model_copy(update=updates)
    return cfg
