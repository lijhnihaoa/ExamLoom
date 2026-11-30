"""add block media status fields

Revision ID: 8a1b2c3d4e5f
Revises: 7f8a9b0c1d2e
Create Date: 2026-05-12 10:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8a1b2c3d4e5f"
down_revision: Union[str, Sequence[str], None] = "7f8a9b0c1d2e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("blocks", schema=None) as batch_op:
        batch_op.add_column(sa.Column(
            "media_status",
            sa.String(),
            nullable=False,
            server_default="pending",
        ))
        batch_op.add_column(sa.Column(
            "missing_media_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ))
        batch_op.add_column(sa.Column("media_error", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("blocks", schema=None) as batch_op:
        batch_op.drop_column("media_error")
        batch_op.drop_column("missing_media_count")
        batch_op.drop_column("media_status")
