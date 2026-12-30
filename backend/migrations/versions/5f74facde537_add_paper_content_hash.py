"""add paper content_hash

Revision ID: 5f74facde537
Revises: c019c288d39e
Create Date: 2026-05-06 10:05:20.046290

"""
from typing import Sequence, Union
from pathlib import Path
import os

from alembic import context, op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5f74facde537'
down_revision: Union[str, Sequence[str], None] = 'c019c288d39e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _data_home() -> Path:
    env = os.environ.get("PAPER_SPLITTER_HOME")
    return Path(env) if env else Path.home() / ".paper_splitter"


def _sha256(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def upgrade() -> None:
    with op.batch_alter_table('papers', schema=None) as batch_op:
        batch_op.add_column(sa.Column('content_hash', sa.String(), nullable=True))
        batch_op.create_index('ix_papers_content_hash', ['content_hash'], unique=False)

    if not context.is_offline_mode():
        # 一次性回填：扫所有 paper 文件计算 hash
        bind = op.get_bind()
        rows = bind.execute(sa.text("SELECT id, file_path FROM papers")).fetchall()
        home = _data_home()
        for row in rows:
            pid, file_path = row[0], row[1]
            if not file_path:
                continue
            abs_path = home / file_path
            if not abs_path.exists():
                continue
            try:
                h = _sha256(abs_path)
            except OSError:
                continue
            bind.execute(
                sa.text("UPDATE papers SET content_hash = :h WHERE id = :pid"),
                {"h": h, "pid": pid},
            )


def downgrade() -> None:
    with op.batch_alter_table('papers', schema=None) as batch_op:
        batch_op.drop_index('ix_papers_content_hash')
        batch_op.drop_column('content_hash')
