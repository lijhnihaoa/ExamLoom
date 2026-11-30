import time
from sqlalchemy import String, Integer, Text, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from paper_splitter.db import Base
from paper_splitter.models.paper import Paper


class PaperManualAnswer(Base):
    __tablename__ = "paper_manual_answers"
    paper_id:     Mapped[str] = mapped_column(
        String, ForeignKey("papers.id", ondelete="CASCADE"), primary_key=True,
    )
    # relationship 用于让 SQLAlchemy unit-of-work 感知 Paper→PaperManualAnswer 依赖顺序，
    # 避免同一 session 里先 flush paper_manual_answers 触发 FK 违反
    paper:        Mapped["Paper"] = relationship("Paper")
    num:          Mapped[int] = mapped_column(Integer, primary_key=True)
    content_text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at:   Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))
    updated_at:   Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))
