"""add scratchpad paper and block source

Revision ID: 06e8b967487a
Revises: 8a1b2c3d4e5f
Create Date: 2026-05-29 09:40:24.749432

"""
from typing import Sequence, Union
import time
from alembic import op
import sqlalchemy as sa


revision: str = '06e8b967487a'
down_revision: Union[str, Sequence[str], None] = '8a1b2c3d4e5f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('blocks', schema=None) as batch_op:
        batch_op.add_column(sa.Column('source', sa.String(), nullable=False, server_default='upload'))

    now = int(time.time())
    op.execute(sa.text(
        "INSERT OR IGNORE INTO papers "
        "(id, filename, file_path, file_type, status, progress, created_at, updated_at) "
        f"VALUES ('scratchpad', '散题集', '', 'scratchpad', 'ready', 100, {now}, {now})"
    ))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM papers WHERE id = 'scratchpad'"))
    with op.batch_alter_table('blocks', schema=None) as batch_op:
        batch_op.drop_column('source')
