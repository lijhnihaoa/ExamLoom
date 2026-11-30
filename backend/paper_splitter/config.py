from pathlib import Path

import yaml
from pydantic import BaseModel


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


def load_config(path: Path | None = None) -> Config:
    if path and path.exists():
        return Config(**yaml.safe_load(path.read_text("utf-8")))
    return Config()
