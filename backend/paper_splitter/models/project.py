import time
from sqlalchemy import String, Integer, text
from sqlalchemy.orm import Mapped, mapped_column
from paper_splitter.db import Base


class Project(Base):
    __tablename__ = "projects"
    id:                     Mapped[str] = mapped_column(String, primary_key=True)
    name:                   Mapped[str] = mapped_column(String, nullable=False)
    drag_with_answer:       Mapped[int] = mapped_column(Integer, default=1)
    answer_display_mode:    Mapped[str] = mapped_column(String, default="per_question")
    paper_size:             Mapped[str] = mapped_column(String, default="A4")
    margin_preset:          Mapped[str] = mapped_column(String, default="normal")
    student_answer_lines:   Mapped[int] = mapped_column(Integer, default=8, server_default=text("8"), nullable=False)
    archived:               Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    created_at:             Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))
    updated_at:             Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))
