import os
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

from paper_splitter.db import Base
import paper_splitter.models  # noqa: F401  注册所有表

target_metadata = Base.metadata
config = context.config

# 动态解析数据库路径：PAPER_SPLITTER_HOME 未设置时回退到 ~/.paper_splitter
# 原因：alembic.ini 对 ${VAR:-default} 语法不支持，这里集中处理
_home = os.environ.get("PAPER_SPLITTER_HOME") or str(Path.home() / ".paper_splitter")
_db_path = Path(_home).expanduser() / "paper_splitter.db"
config.set_main_option("sqlalchemy.url", f"sqlite:///{_db_path}")


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
        )
        with context.begin_transaction():
            context.run_migrations()


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
