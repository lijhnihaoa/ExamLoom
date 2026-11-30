import importlib.util
from pathlib import Path

from sqlalchemy import create_engine, inspect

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
    tables = set(inspect(create_engine(f"sqlite:///{db}")).get_table_names())
    assert "papers" in tables
    assert "alembic_version" in tables
