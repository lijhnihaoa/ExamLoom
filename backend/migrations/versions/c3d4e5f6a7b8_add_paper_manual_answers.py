"""add paper_manual_answers table

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-06-30 12:00:00.000000
"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa


revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, Sequence[str], None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _create_paper_manual_answers() -> None:
    op.create_table(
        "paper_manual_answers",
        sa.Column("paper_id", sa.String(), nullable=False),
        sa.Column("num", sa.Integer(), nullable=False),
        sa.Column("content_text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["paper_id"], ["papers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("paper_id", "num"),
    )


def upgrade() -> None:
    if context.is_offline_mode():
        _create_paper_manual_answers()
        return

    if not sa.inspect(op.get_bind()).has_table("paper_manual_answers"):
        _create_paper_manual_answers()


def downgrade() -> None:
    if context.is_offline_mode():
        op.drop_table("paper_manual_answers")
        return

    if sa.inspect(op.get_bind()).has_table("paper_manual_answers"):
        op.drop_table("paper_manual_answers")
