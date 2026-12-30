import importlib.util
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
    engine = create_engine(f"sqlite:///{db}")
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
    engine = create_engine(f"sqlite:///{db}")
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    assert "paper_manual_answers" in tables
    assert set(Base.metadata.tables.keys()).issubset(tables)
