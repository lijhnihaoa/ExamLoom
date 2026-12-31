from contextlib import contextmanager
from pathlib import Path
import sys
import threading

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.engine import Engine, URL
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import NullPool


class Base(DeclarativeBase):
    pass


_ENGINES: dict[Path, Engine] = {}
_ENGINES_LOCK = threading.RLock()


def _normalize_db_path(db_path: Path) -> Path:
    return Path(db_path).expanduser().resolve()


def _default_alembic_paths() -> tuple[Path, Path]:
    """定位默认 alembic.ini 与 migrations 目录（兼容冻结环境与源码目录）。"""
    if getattr(sys, "frozen", False):
        frozen_base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        frozen_ini = frozen_base / "alembic.ini"
        frozen_mig = frozen_base / "migrations"
        if frozen_ini.exists() and frozen_mig.exists():
            return frozen_ini, frozen_mig

    backend_dir = Path(__file__).resolve().parents[1]
    return backend_dir / "alembic.ini", backend_dir / "migrations"


def sqlite_url(db_path: Path | str) -> URL:
    """构造结构化 SQLite URL，避免 SQLAlchemy 2.1 对路径中的 %xx 执行 URL 百分号解码。"""
    return URL.create("sqlite", database=str(db_path))


def make_engine(url: str | URL):
    if (
        isinstance(url, str)
        and url.startswith("sqlite:///")
        and "?" not in url
        and url != "sqlite:///:memory:"
    ):
        url = sqlite_url(url[len("sqlite:///"):])
    engine = create_engine(url, future=True,
                           connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi, _):
        # WAL：写不阻塞读、读不阻塞写。上传高峰期 ParseQueue worker
        # 频繁写 blocks / progress 时，前端 GET /blocks 不再排队等写锁
        # 直到 axios 60s 超时（root cause of "题目 0" 间歇 bug）。
        # busy_timeout：拿不到锁时等 5s 而非立即 SQLITE_BUSY。
        cursor = dbapi.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


def _schema_matches_head(insp) -> bool:
    """检查数据库是否已具备当前 ORM 定义的全部表与列。"""
    existing_tables = set(insp.get_table_names())
    for table_name, table_obj in Base.metadata.tables.items():
        if table_name not in existing_tables:
            return False
        actual_cols = {c["name"] for c in insp.get_columns(table_name)}
        expected_cols = {c.name for c in table_obj.columns}
        if not expected_cols.issubset(actual_cols):
            return False
    return True


def _infer_legacy_revision(insp) -> str:
    """对无 alembic_version 的早期存量库推断其对应的迁移起始版本。"""
    existing_tables = set(insp.get_table_names())
    if "projects" not in existing_tables or "project_blocks" not in existing_tables:
        return "acfc31890d10"

    paper_cols = {c["name"] for c in insp.get_columns("papers")}
    block_cols = {c["name"] for c in insp.get_columns("blocks")}
    project_cols = {c["name"] for c in insp.get_columns("projects")}

    if "formulas" not in block_cols:
        return "e7a8abbb89f0"
    if "tables" not in block_cols:
        return "0610f75a3118"
    if "answer_items" not in block_cols:
        return "42f190fd716e"
    if "content_hash" not in paper_cols:
        return "c019c288d39e"
    if "student_answer_lines" not in project_cols:
        return "5f74facde537"
    if "image_meta" not in block_cols:
        return "528b99bd5b9f"
    if "media_status" not in block_cols:
        return "7f8a9b0c1d2e"
    if "source" not in block_cols:
        return "8a1b2c3d4e5f"
    if "archived" not in paper_cols:
        return "06e8b967487a"
    if "archived" not in project_cols:
        return "a1b2c3d4e5f6"
    return "b2c3d4e5f6a7"


def run_db_migrations(
    alembic_ini: Path | None = None,
    script_location: Path | None = None,
    db_path: Path | None = None,
) -> None:
    """统一执行幂等 Alembic 迁移，兼容无 alembic_version 的存量 create_all 数据库与含 % 路径。"""
    from alembic import command
    from alembic.config import Config
    import paper_splitter.models  # noqa: F401  确保所有 ORM 表已注册
    from paper_splitter.services.paths import data_home

    default_ini, default_migrations = _default_alembic_paths()
    resolved_ini = Path(alembic_ini) if alembic_ini is not None else default_ini
    resolved_migrations = (
        Path(script_location) if script_location is not None else default_migrations
    )
    target_db = (
        _normalize_db_path(db_path)
        if db_path is not None
        else _normalize_db_path(data_home() / "paper_splitter.db")
    )
    target_db.parent.mkdir(parents=True, exist_ok=True)

    cfg = Config(str(resolved_ini))
    # 若 alembic.ini 所在目录包含 %，转义 defaults['here'] 防止 %(here)s 递归插值崩溃
    if cfg.file_config is not None:
        defaults = cfg.file_config.defaults()
        if "here" in defaults:
            defaults["here"] = defaults["here"].replace("%", "%%")
    cfg.set_main_option("script_location", str(resolved_migrations).replace("%", "%%"))
    cfg.attributes["db_path"] = target_db

    if not target_db.exists() or target_db.stat().st_size == 0:
        command.upgrade(cfg, "head")
        return

    probe_engine = create_engine(
        sqlite_url(target_db), future=True, poolclass=NullPool
    )
    has_papers = False
    current_rev: str | None = None
    schema_is_head = False
    inferred_rev: str | None = None
    try:
        insp = inspect(probe_engine)
        existing_tables = set(insp.get_table_names())
        has_papers = "papers" in existing_tables
        if "alembic_version" in existing_tables:
            with probe_engine.connect() as conn:
                current_rev = conn.exec_driver_sql(
                    "SELECT version_num FROM alembic_version LIMIT 1"
                ).scalar()
        if has_papers and current_rev is None:
            schema_is_head = _schema_matches_head(insp)
            if not schema_is_head:
                inferred_rev = _infer_legacy_revision(insp)
    finally:
        probe_engine.dispose()

    if has_papers and current_rev is None:
        if schema_is_head:
            command.stamp(cfg, "head")
            return
        assert inferred_rev is not None
        command.stamp(cfg, inferred_rev)
        command.upgrade(cfg, "head")
        return

    command.upgrade(cfg, "head")


def get_or_create_engine(db_path: Path) -> Engine:
    """获取或初始化指定数据库文件的受管单例 Engine。"""
    resolved = _normalize_db_path(db_path)
    with _ENGINES_LOCK:
        existing = _ENGINES.get(resolved)
        if existing is not None:
            return existing

        resolved.parent.mkdir(parents=True, exist_ok=True)
        ini_path, migrations_dir = _default_alembic_paths()
        if ini_path.exists() and migrations_dir.exists():
            run_db_migrations(
                alembic_ini=ini_path,
                script_location=migrations_dir,
                db_path=resolved,
            )
            engine = make_engine(sqlite_url(resolved))
        else:
            import paper_splitter.models  # noqa: F401
            engine = make_engine(sqlite_url(resolved))
            Base.metadata.create_all(engine)

        _ENGINES[resolved] = engine
        return engine


def dispose_engine(db_path: Path | None = None) -> None:
    """释放指定路径（或全部缓存）的受管 Engine 连接池句柄。"""
    with _ENGINES_LOCK:
        if db_path is not None:
            resolved = _normalize_db_path(db_path)
            engine = _ENGINES.pop(resolved, None)
            engines_to_dispose = [engine] if engine is not None else []
        else:
            engines_to_dispose = list(_ENGINES.values())
            _ENGINES.clear()

    for engine in engines_to_dispose:
        engine.dispose()


@contextmanager
def session_scope(engine):
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    s = SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()
