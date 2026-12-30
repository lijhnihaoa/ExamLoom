import os
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

from paper_splitter.db import Base
import paper_splitter.models  # noqa: F401  注册所有表

target_metadata = Base.metadata
config = context.config

# 动态解析数据库路径：优先取编程调用传入的 db_path，否则依 PAPER_SPLITTER_HOME（回退 ~/.paper_splitter）
# 注意：ConfigParser 会对 % 做插值解析，包含 % 的路径必须转义为 %%
_attr_db_path = config.attributes.get("db_path")
if _attr_db_path is not None:
    _db_path = Path(_attr_db_path).expanduser()
else:
    _home = os.environ.get("PAPER_SPLITTER_HOME") or str(Path.home() / ".paper_splitter")
    _db_path = Path(_home).expanduser() / "paper_splitter.db"
config.set_main_option("sqlalchemy.url", f"sqlite:///{_db_path}".replace("%", "%%"))


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    try:
        with connectable.connect() as connection:
            # SQLite batch_alter_table 重建父表会执行 DROP TABLE；必须在事务外显式关闭外键级联，
            # 防止连接启用 foreign_keys=ON 时误触发 ON DELETE CASCADE 清空 blocks / project_blocks 子表。
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            connection.commit()

            with connection.begin():
                context.configure(
                    connection=connection,
                    target_metadata=target_metadata,
                    render_as_batch=True,
                )
                with context.begin_transaction():
                    context.run_migrations()

                violations = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
                if violations:
                    raise RuntimeError(f"Foreign key check failed after migration: {violations}")
    finally:
        connectable.dispose()


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    offline_opts: dict = {
        "url": url,
        "target_metadata": target_metadata,
        "literal_binds": True,
        "dialect_opts": {"paramstyle": "named"},
        "render_as_batch": True,
    }
    if getattr(config, "stdout", None) is not None:
        offline_opts["output_buffer"] = config.stdout
    context.configure(**offline_opts)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
