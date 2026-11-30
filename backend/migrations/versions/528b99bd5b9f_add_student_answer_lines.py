"""add student_answer_lines

Revision ID: 528b99bd5b9f
Revises: 5f74facde537
Create Date: 2026-05-09 09:32:42.019240

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '528b99bd5b9f'
down_revision: Union[str, Sequence[str], None] = '5f74facde537'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('student_answer_lines', sa.Integer(), nullable=False,
                      server_default='8')
        )


def downgrade() -> None:
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.drop_column('student_answer_lines')
