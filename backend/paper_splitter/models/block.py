import time
from sqlalchemy import String, Integer, Text, Float, ForeignKey, Index, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from paper_splitter.db import Base
from paper_splitter.models.paper import Paper


class Block(Base):
    __tablename__ = "blocks"
    id:              Mapped[str] = mapped_column(String, primary_key=True)
    paper_id:        Mapped[str] = mapped_column(String, ForeignKey("papers.id", ondelete="CASCADE"), nullable=False)
    # relationship 用于让 SQLAlchemy unit-of-work 感知 Paper→Block 依赖顺序，
    # 避免同一 session 里先 flush blocks 触发 FK 违反
    paper:           Mapped["Paper"] = relationship("Paper")
    region:          Mapped[str] = mapped_column(String, nullable=False)
    type:            Mapped[str] = mapped_column(String, nullable=False)
    original_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    order_in_region: Mapped[int] = mapped_column(Integer, nullable=False)
    content_json:    Mapped[str | None] = mapped_column(Text, nullable=True)
    image_path:      Mapped[str | None] = mapped_column(String, nullable=True)
    # JSON 数组：每项对应 image_path 中的同序图片，存像素尺寸和统一显示尺寸
    image_meta:      Mapped[str | None] = mapped_column(Text, nullable=True)
    bbox_json:       Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence:      Mapped[float | None] = mapped_column(Float, nullable=True)
    fallback_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    editable:        Mapped[int] = mapped_column(Integer, default=0)
    paired_block_id: Mapped[str | None] = mapped_column(String, ForeignKey("blocks.id"), nullable=True)
    # JSON 数组：每项对应 content_json 里的 ⟦F{i}⟧ 占位符，存公式原始 XML 和依赖媒体
    formulas:        Mapped[str | None] = mapped_column(Text, nullable=True)
    # JSON 数组：每项对应 content_json 里的 ⟦T{i}⟧ 占位符,存表格 cells 二维 + 原 XML
    tables:          Mapped[str | None] = mapped_column(Text, nullable=True)
    # JSON 数组:每项 {num:int, content_text:str, formulas?:list}, 代表一组选择/填空题答案
    answer_items:    Mapped[str | None] = mapped_column(Text, nullable=True)
    media_status:        Mapped[str] = mapped_column(String, default="pending", server_default="pending", nullable=False)
    missing_media_count: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"), nullable=False)
    media_error:         Mapped[str | None] = mapped_column(Text, nullable=True)
    source:          Mapped[str] = mapped_column(String, default="upload", server_default="upload", nullable=False)
    created_at:      Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))


Index("idx_blocks_paper", Block.paper_id, Block.region, Block.order_in_region)
