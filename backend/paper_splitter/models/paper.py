import time
from sqlalchemy import String, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column
from paper_splitter.db import Base


class Paper(Base):
    __tablename__ = "papers"
    id:              Mapped[str] = mapped_column(String, primary_key=True)
    filename:        Mapped[str] = mapped_column(String, nullable=False)
    file_path:       Mapped[str] = mapped_column(String, nullable=False)
    file_type:       Mapped[str] = mapped_column(String, nullable=False)
    status:          Mapped[str] = mapped_column(String, nullable=False)
    progress:        Mapped[int] = mapped_column(Integer, default=0)
    # 归档:1=已归档(从试卷栏收起,块仍在→成品可重复导出),0=活跃。散题集不参与。
    archived:        Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"), nullable=False)
    stage_message:   Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message:   Mapped[str | None] = mapped_column(Text, nullable=True)
    meta_json:       Mapped[str | None] = mapped_column(Text, nullable=True)
    content_hash:    Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    created_at:      Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))
    updated_at:      Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))
