import time
from sqlalchemy import String, Integer, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from paper_splitter.db import Base
from paper_splitter.models.project import Project
from paper_splitter.models.block import Block


class ProjectBlock(Base):
    __tablename__ = "project_blocks"
    id:           Mapped[str] = mapped_column(String, primary_key=True)
    project_id:   Mapped[str] = mapped_column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    block_id:     Mapped[str] = mapped_column(String, ForeignKey("blocks.id", ondelete="CASCADE"), nullable=False)
    # relationship 用于 unit-of-work 推断 INSERT 顺序
    project:      Mapped["Project"] = relationship("Project")
    block:        Mapped["Block"]   = relationship("Block")
    slot:         Mapped[str] = mapped_column(String, nullable=False)   # 'question' | 'answer'
    sort_order:   Mapped[int] = mapped_column(Integer, nullable=False)
    options_json: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at:   Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))


Index("idx_pb_project_order", ProjectBlock.project_id, ProjectBlock.sort_order)
