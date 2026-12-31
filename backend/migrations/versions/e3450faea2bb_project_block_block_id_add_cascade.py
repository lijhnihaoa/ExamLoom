"""project_block.block_id add cascade

Revision ID: e3450faea2bb
Revises: 0610f75a3118
Create Date: 2026-04-23 18:07:30.849941

project_blocks 历史上只给 project_id 加了 ON DELETE CASCADE,block_id 没加;
删 paper → blocks 级联删 → project_blocks 成孤儿引用 → API delete 500。
SQLite 不支持 ALTER 修 FK,用 "重建 + 拷贝" 套路。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e3450faea2bb'
down_revision: Union[str, Sequence[str], None] = '0610f75a3118'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """重建 project_blocks,block_id FK 加 ON DELETE CASCADE。"""
    op.execute("""
        CREATE TABLE project_blocks_new (
            id VARCHAR NOT NULL,
            project_id VARCHAR NOT NULL,
            block_id VARCHAR NOT NULL,
            slot VARCHAR NOT NULL,
            sort_order INTEGER NOT NULL,
            options_json VARCHAR,
            created_at INTEGER NOT NULL,
            PRIMARY KEY (id),
            FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE,
            FOREIGN KEY(block_id)   REFERENCES blocks (id)   ON DELETE CASCADE
        )
    """)
    op.execute(
        "INSERT INTO project_blocks_new "
        "SELECT id, project_id, block_id, slot, sort_order, options_json, created_at "
        "FROM project_blocks "
        "WHERE block_id IN (SELECT id FROM blocks) "
        "AND project_id IN (SELECT id FROM projects)"
    )
    op.execute("DROP TABLE project_blocks")
    op.execute("ALTER TABLE project_blocks_new RENAME TO project_blocks")
    op.execute("CREATE INDEX idx_pb_project_order ON project_blocks (project_id, sort_order)")


def downgrade() -> None:
    """还原 block_id FK 为无 cascade。"""
    op.execute("""
        CREATE TABLE project_blocks_old (
            id VARCHAR NOT NULL,
            project_id VARCHAR NOT NULL,
            block_id VARCHAR NOT NULL,
            slot VARCHAR NOT NULL,
            sort_order INTEGER NOT NULL,
            options_json VARCHAR,
            created_at INTEGER NOT NULL,
            PRIMARY KEY (id),
            FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE,
            FOREIGN KEY(block_id)   REFERENCES blocks (id)
        )
    """)
    op.execute("INSERT INTO project_blocks_old SELECT id, project_id, block_id, slot, sort_order, options_json, created_at FROM project_blocks")
    op.execute("DROP TABLE project_blocks")
    op.execute("ALTER TABLE project_blocks_old RENAME TO project_blocks")
    op.execute("CREATE INDEX idx_pb_project_order ON project_blocks (project_id, sort_order)")
