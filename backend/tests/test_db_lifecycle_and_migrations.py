"""Task 2: 数据库单例 Engine 生命周期与幂等 Alembic 迁移测试。"""
import importlib.util
import io
import shutil
import time
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.engine import Engine

from paper_splitter.db import (
    Base,
    dispose_engine,
    get_or_create_engine,
    make_engine,
    run_db_migrations,
    session_scope,
)
from paper_splitter.main import create_app
from paper_splitter.models.block import Block
from paper_splitter.models.paper import Paper
from paper_splitter.models.paper_manual_answer import PaperManualAnswer
from paper_splitter.models.project import Project
from paper_splitter.models.project_block import ProjectBlock
from paper_splitter.routers.papers import get_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"
MIGRATIONS_DIR = BACKEND_DIR / "migrations"
LAUNCHER_PATH = BACKEND_DIR.parent / "packaging" / "windows" / "launcher.py"


def _load_launcher():
    spec = importlib.util.spec_from_file_location("ps_launcher_t2", LAUNCHER_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_alembic_cfg(stdout: io.StringIO | None = None) -> Config:
    cfg = Config(str(ALEMBIC_INI), stdout=stdout) if stdout is not None else Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR).replace("%", "%%"))
    return cfg


def test_singleton_engine_reused_across_requests_and_disposed_on_shutdown(
    tmp_path, monkeypatch
):
    """验证 HTTP 请求期间复用唯一 Engine 实例、不重复 create_all，且退出 lifespan 后彻底释放句柄。"""
    home = tmp_path / "app_home"
    home.mkdir()
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))

    app = create_app()
    initial_engine = get_engine()

    create_all_calls = []
    orig_create_all = Base.metadata.create_all

    def _spy_create_all(*args, **kwargs):
        create_all_calls.append((args, kwargs))
        return orig_create_all(*args, **kwargs)

    monkeypatch.setattr(Base.metadata, "create_all", _spy_create_all)

    closed_dbapi_conns = []

    @event.listens_for(initial_engine.pool, "close")
    def _on_pool_close(dbapi_conn, _conn_record):
        closed_dbapi_conns.append(dbapi_conn)

    observed_engine_ids: list[int] = []
    with TestClient(app) as client:
        for i in range(5):
            r_papers = client.get("/api/papers")
            assert r_papers.status_code == 200
            observed_engine_ids.append(id(get_engine()))

            r_proj = client.post("/api/projects", json={"name": f"proj-{i}"})
            assert r_proj.status_code == 201
            observed_engine_ids.append(id(get_engine()))

        assert initial_engine.pool.checkedin() >= 1

    # 10 次请求 + 初始调用全部指向同一个 Engine 对象
    assert set(observed_engine_ids) == {id(initial_engine)}
    # 请求期间不再反复调用 Base.metadata.create_all
    assert create_all_calls == []
    # 退出 lifespan 后连接池已 dispose，底层连接已关闭
    assert initial_engine.pool.checkedin() == 0
    assert len(closed_dbapi_conns) >= 1
    # Windows 下若仍有未释放句柄，shutil.rmtree(ignore_errors=False) 会抛 PermissionError
    shutil.rmtree(home)
    assert not home.exists()


def test_get_or_create_engine_isolates_distinct_paths_and_dispose_all(tmp_path):
    """验证不同 db_path 获得各自隔离的单例 Engine，dispose_engine() 可精确或全量释放。"""
    db1 = tmp_path / "one" / "paper_splitter.db"
    db2 = tmp_path / "two" / "paper_splitter.db"
    try:
        e1_a = get_or_create_engine(db1)
        e1_b = get_or_create_engine(db1)
        e2 = get_or_create_engine(db2)

        assert e1_a is e1_b
        assert e1_a is not e2

        dispose_engine(db1)
        e1_c = get_or_create_engine(db1)
        assert e1_c is not e1_a
        assert get_or_create_engine(db2) is e2
    finally:
        dispose_engine()


def test_fresh_migration_covers_all_orm_tables_and_columns(tmp_path, monkeypatch):
    """验证空库迁移后完整覆盖全部 ORM 表与列，且 Project server_default 零漂移。"""
    home = tmp_path / "fresh_home"
    home.mkdir()
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))

    launcher = _load_launcher()
    launcher.run_migrations(ALEMBIC_INI, MIGRATIONS_DIR)

    db_file = home / "paper_splitter.db"
    engine = create_engine(f"sqlite:///{db_file}")
    try:
        insp = inspect(engine)
        actual_tables = set(insp.get_table_names())
        assert "paper_manual_answers" in actual_tables
        assert set(Base.metadata.tables.keys()).issubset(actual_tables)

        for table_name, table_obj in Base.metadata.tables.items():
            actual_cols = {c["name"] for c in insp.get_columns(table_name)}
            expected_cols = {c.name for c in table_obj.columns}
            assert expected_cols == actual_cols, f"Column mismatch on {table_name}"
    finally:
        engine.dispose()

    # ORM Project 的 server_default 与 Alembic 迁移脚本对齐
    assert Project.__table__.c.student_answer_lines.server_default is not None
    assert Project.__table__.c.archived.server_default is not None


def test_legacy_db_with_precreated_paper_manual_answers_upgrades_cleanly(
    tmp_path, monkeypatch
):
    """场景 3A：已跑过 b2c3d4e5f6a7 且被旧 get_engine 提前建出 paper_manual_answers 表的存量库平滑升至 head。"""
    home = tmp_path / "legacy_a"
    home.mkdir()
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))

    cfg = _make_alembic_cfg()
    command.upgrade(cfg, "b2c3d4e5f6a7")

    db_file = home / "paper_splitter.db"
    engine = create_engine(f"sqlite:///{db_file}")
    now = int(time.time())
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql(
                """
                CREATE TABLE paper_manual_answers (
                    paper_id VARCHAR NOT NULL,
                    num INTEGER NOT NULL,
                    content_text TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    PRIMARY KEY (paper_id, num),
                    FOREIGN KEY(paper_id) REFERENCES papers (id) ON DELETE CASCADE
                )
                """
            )
            conn.exec_driver_sql(
                "INSERT INTO papers (id, filename, file_path, file_type, status, progress, archived, created_at, updated_at) "
                "VALUES ('p_old', 'old.docx', 'papers/p_old/original.docx', 'docx', 'done', 100, 0, :now, :now)",
                {"now": now},
            )
            conn.exec_driver_sql(
                "INSERT INTO paper_manual_answers (paper_id, num, content_text, created_at, updated_at) "
                "VALUES ('p_old', 2, '选D', :now, :now)",
                {"now": now},
            )
    finally:
        engine.dispose()

    launcher = _load_launcher()
    launcher.run_migrations(ALEMBIC_INI, MIGRATIONS_DIR)

    verify_engine = create_engine(f"sqlite:///{db_file}")
    try:
        with verify_engine.connect() as conn:
            ver = conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar()
            assert ver == "c3d4e5f6a7b8"
            ans = conn.exec_driver_sql(
                "SELECT content_text FROM paper_manual_answers WHERE paper_id = 'p_old' AND num = 2"
            ).scalar()
            assert ans == "选D"
    finally:
        verify_engine.dispose()


def test_legacy_create_all_db_without_alembic_version_bridges_to_head(
    tmp_path, monkeypatch
):
    """场景 3B：仅跑过 Base.metadata.create_all 而无 alembic_version 的存量库平滑纳入 Alembic 管理。"""
    home = tmp_path / "legacy_b"
    home.mkdir()
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))

    db_file = home / "paper_splitter.db"
    seed_engine = make_engine(f"sqlite:///{db_file}")
    try:
        Base.metadata.create_all(seed_engine)
        with session_scope(seed_engine) as s:
            s.add(
                Paper(
                    id="p_cli_user",
                    filename="cli_paper.docx",
                    file_path="papers/p_cli_user/original.docx",
                    file_type="docx",
                    status="done",
                    progress=100,
                )
            )
            s.add(
                PaperManualAnswer(
                    paper_id="p_cli_user",
                    num=1,
                    content_text="A",
                )
            )
        assert "alembic_version" not in inspect(seed_engine).get_table_names()
    finally:
        seed_engine.dispose()

    launcher = _load_launcher()
    launcher.run_migrations(ALEMBIC_INI, MIGRATIONS_DIR)

    verify_engine = create_engine(f"sqlite:///{db_file}")
    try:
        with verify_engine.connect() as conn:
            ver = conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar()
            assert ver == "c3d4e5f6a7b8"
            filename = conn.exec_driver_sql(
                "SELECT filename FROM papers WHERE id = 'p_cli_user'"
            ).scalar()
            assert filename == "cli_paper.docx"
            manual = conn.exec_driver_sql(
                "SELECT content_text FROM paper_manual_answers WHERE paper_id = 'p_cli_user' AND num = 1"
            ).scalar()
            assert manual == "A"
    finally:
        verify_engine.dispose()


def test_legacy_partial_schema_without_alembic_version_upgrades_to_head(
    tmp_path, monkeypatch
):
    """边界补充：无 alembic_version 且缺少后续版本新表/新列的早期存量库可自动定位起始版本并升级至 head。"""
    home = tmp_path / "legacy_partial"
    home.mkdir()
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))

    cfg = _make_alembic_cfg()
    # 先用 acfc31890d10 造出最早期表结构，再删掉 alembic_version 模拟早期 create_all 库
    command.upgrade(cfg, "acfc31890d10")
    db_file = home / "paper_splitter.db"
    now = int(time.time())
    raw_engine = create_engine(f"sqlite:///{db_file}")
    try:
        with raw_engine.begin() as conn:
            conn.exec_driver_sql("DROP TABLE alembic_version")
            conn.exec_driver_sql(
                "INSERT INTO papers (id, filename, file_path, file_type, status, progress, created_at, updated_at) "
                "VALUES ('p_early', 'early.docx', 'x.docx', 'docx', 'done', 100, :now, :now)",
                {"now": now},
            )
    finally:
        raw_engine.dispose()

    run_db_migrations()

    verify_engine = create_engine(f"sqlite:///{db_file}")
    try:
        insp = inspect(verify_engine)
        assert set(Base.metadata.tables.keys()).issubset(set(insp.get_table_names()))
        with verify_engine.connect() as conn:
            ver = conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar()
            assert ver == "c3d4e5f6a7b8"
            row = conn.exec_driver_sql(
                "SELECT filename, archived FROM papers WHERE id = 'p_early'"
            ).one()
            assert row[0] == "early.docx"
            assert row[1] == 0
    finally:
        verify_engine.dispose()


def test_cascade_migration_cleans_orphan_project_blocks(tmp_path, monkeypatch):
    """验证 e3450faea2bb 重建 project_blocks 时自动剔除历史孤儿引用，不触发外键违规。"""
    home = tmp_path / "orphan_pb"
    home.mkdir()
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))

    cfg = _make_alembic_cfg()
    command.upgrade(cfg, "0610f75a3118")

    db_file = home / "paper_splitter.db"
    now = int(time.time())
    raw_engine = create_engine(f"sqlite:///{db_file}")
    try:
        with raw_engine.begin() as conn:
            conn.exec_driver_sql(
                "INSERT INTO papers (id, filename, file_path, file_type, status, progress, created_at, updated_at) "
                "VALUES ('p1', 'a.docx', 'a.docx', 'docx', 'done', 100, :now, :now)",
                {"now": now},
            )
            conn.exec_driver_sql(
                "INSERT INTO blocks (id, paper_id, region, type, order_in_region, editable, created_at) "
                "VALUES ('b_valid', 'p1', 'question', 'structured', 1, 0, :now)",
                {"now": now},
            )
            conn.exec_driver_sql(
                "INSERT INTO projects (id, name, drag_with_answer, answer_display_mode, paper_size, margin_preset, created_at, updated_at) "
                "VALUES ('proj1', '测试卷', 1, 'per_question', 'A4', 'normal', :now, :now)",
                {"now": now},
            )
            conn.exec_driver_sql(
                "INSERT INTO project_blocks (id, project_id, block_id, slot, sort_order, created_at) "
                "VALUES ('pb_valid', 'proj1', 'b_valid', 'question', 100, :now)",
                {"now": now},
            )
            # 历史无 CASCADE 时期因删除试卷遗留下的孤儿 project_block
            conn.exec_driver_sql(
                "INSERT INTO project_blocks (id, project_id, block_id, slot, sort_order, created_at) "
                "VALUES ('pb_orphan', 'proj1', 'b_deleted_long_ago', 'question', 200, :now)",
                {"now": now},
            )
    finally:
        raw_engine.dispose()

    command.upgrade(cfg, "head")

    verify_engine = create_engine(f"sqlite:///{db_file}")
    try:
        with verify_engine.connect() as conn:
            ids = [
                r[0]
                for r in conn.exec_driver_sql("SELECT id FROM project_blocks").fetchall()
            ]
            assert ids == ["pb_valid"]
            assert conn.exec_driver_sql("PRAGMA foreign_key_check").fetchall() == []
    finally:
        verify_engine.dispose()


def test_downgrade_and_upgrade_with_foreign_keys_on_preserves_child_rows(
    tmp_path, monkeypatch
):
    """场景 4：连接启用 foreign_keys=ON 时，downgrade 重建父表绝不级联清空 blocks 与 project_blocks。"""
    home = tmp_path / "fk_cascade_guard"
    home.mkdir()
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))

    cfg = _make_alembic_cfg()
    command.upgrade(cfg, "head")

    db_file = home / "paper_splitter.db"
    seed_engine = make_engine(f"sqlite:///{db_file}")
    try:
        with session_scope(seed_engine) as s:
            s.add(
                Paper(
                    id="p_fk",
                    filename="fk.docx",
                    file_path="fk.docx",
                    file_type="docx",
                    status="done",
                    progress=100,
                )
            )
            s.add(
                Block(
                    id="b_fk",
                    paper_id="p_fk",
                    region="question",
                    type="structured",
                    order_in_region=1,
                    content_json="1. 已知函数 f(x)",
                )
            )
            s.add(Project(id="proj_fk", name="级联保护测试组卷"))
            s.add(
                ProjectBlock(
                    id="pb_fk",
                    project_id="proj_fk",
                    block_id="b_fk",
                    slot="question",
                    sort_order=100,
                )
            )
    finally:
        seed_engine.dispose()

    def _force_fk_on(dbapi_conn, _conn_record):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    event.listen(Engine, "connect", _force_fk_on)
    try:
        # 先降 2 级（触发 projects 的 batch_alter_table drop_column 重建），
        # 再降 1 级（触发 papers 的 batch_alter_table drop_column 重建），再升回 head
        command.downgrade(cfg, "-2")
        command.downgrade(cfg, "-1")
        command.upgrade(cfg, "head")
    finally:
        event.remove(Engine, "connect", _force_fk_on)

    verify_engine = create_engine(f"sqlite:///{db_file}")
    try:
        with verify_engine.connect() as conn:
            block_cnt = conn.exec_driver_sql(
                "SELECT COUNT(*) FROM blocks WHERE id = 'b_fk'"
            ).scalar()
            pb_cnt = conn.exec_driver_sql(
                "SELECT COUNT(*) FROM project_blocks WHERE id = 'pb_fk'"
            ).scalar()
            assert block_cnt == 1, "blocks 子表在 papers 重建时被错误级联清空！"
            assert pb_cnt == 1, "project_blocks 子表在 projects 重建时被错误级联清空！"
    finally:
        verify_engine.dispose()


def test_migration_raises_on_foreign_key_violation_check(tmp_path, monkeypatch):
    """验证迁移完成提交前执行 PRAGMA foreign_key_check，若存在外键违规会抛 RuntimeError。"""
    home = tmp_path / "fk_violation"
    home.mkdir()
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))

    cfg = _make_alembic_cfg()
    command.upgrade(cfg, "b2c3d4e5f6a7")

    db_file = home / "paper_splitter.db"
    now = int(time.time())
    raw_engine = create_engine(f"sqlite:///{db_file}")
    try:
        with raw_engine.begin() as conn:
            conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
            # 故意写入一条指向不存在 paper_id 的损坏 block
            conn.exec_driver_sql(
                "INSERT INTO blocks (id, paper_id, region, type, order_in_region, editable, created_at) "
                "VALUES ('bad_blk', 'missing_paper', 'question', 'structured', 1, 0, :now)",
                {"now": now},
            )
    finally:
        raw_engine.dispose()

    with pytest.raises(RuntimeError, match="Foreign key check failed"):
        command.upgrade(cfg, "head")


def test_percent_character_in_paths_does_not_crash_configparser(tmp_path, monkeypatch):
    """场景 5：PAPER_SPLITTER_HOME 与迁移脚本路径均含 % 时不触发 ConfigParser 插值崩溃。"""
    home = tmp_path / "dir%20home%percent"
    home.mkdir()
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))

    pkg_dir = tmp_path / "pkg%20bundle"
    pkg_dir.mkdir()
    ini_copy = pkg_dir / "alembic.ini"
    migrations_copy = pkg_dir / "migrations"
    shutil.copy2(ALEMBIC_INI, ini_copy)
    shutil.copytree(MIGRATIONS_DIR, migrations_copy)

    launcher = _load_launcher()
    launcher.run_migrations(ini_copy, migrations_copy)

    db_file = home / "paper_splitter.db"
    assert db_file.exists()
    verify_engine = create_engine(sa.engine.URL.create("sqlite", database=str(db_file)))
    try:
        tables = set(inspect(verify_engine).get_table_names())
        assert "paper_manual_answers" in tables
        assert set(Base.metadata.tables.keys()).issubset(tables)
    finally:
        verify_engine.dispose()


def test_percent_encoded_path_survives_sqlalchemy21_url_unquoting(tmp_path, monkeypatch):
    """回归测试：SQLAlchemy 2.1 会对字符串 sqlite:///... 执行 percent-unquote (%20 -> 空格)，
    迁移与受管 Engine 必须通过 URL.create 传递原始文件路径，不得因 %20 被解码为空格而打不开库。"""
    import urllib.parse
    import sqlalchemy.engine.create as sa_create
    import paper_splitter.db as db_mod

    real_create_engine = sa_create.create_engine

    def sa21_strict_create_engine(url, *args, **kwargs):
        if isinstance(url, str) and url.startswith("sqlite:///") and url != "sqlite:///:memory:":
            raw_db = url[len("sqlite:///"):]
            url = sa.engine.URL.create("sqlite", database=urllib.parse.unquote(raw_db))
        return real_create_engine(url, *args, **kwargs)

    monkeypatch.setattr(sa, "create_engine", sa21_strict_create_engine)
    monkeypatch.setattr(sa_create, "create_engine", sa21_strict_create_engine)
    monkeypatch.setattr(db_mod, "create_engine", sa21_strict_create_engine)

    home = tmp_path / "dir%20home%percent"
    home.mkdir()
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))

    launcher = _load_launcher()
    launcher.run_migrations(ALEMBIC_INI, MIGRATIONS_DIR)

    db_file = home / "paper_splitter.db"
    assert db_file.exists()
    try:
        eng = get_or_create_engine(db_file)
        assert "paper_manual_answers" in set(inspect(eng).get_table_names())
    finally:
        dispose_engine(db_file)


def test_offline_sql_upgrade_succeeds_without_attribute_error(tmp_path, monkeypatch):
    """场景 6：离线 --sql 模式生成完整 SQL 且不抛 AttributeError。"""
    home = tmp_path / "offline_sql"
    home.mkdir()
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))

    buf = io.StringIO()
    cfg = _make_alembic_cfg(stdout=buf)
    command.upgrade(cfg, "head", sql=True)

    sql_output = buf.getvalue()
    assert "CREATE TABLE papers" in sql_output
    assert "CREATE TABLE paper_manual_answers" in sql_output
