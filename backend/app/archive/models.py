"""按用户和题目保存小测的最近一次作答。"""
from __future__ import annotations

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class QuizAnswerRow(Base):
    __tablename__ = "quiz_answer"

    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    level_id: Mapped[str] = mapped_column(
        String(16), ForeignKey("level.id", ondelete="CASCADE"), primary_key=True)
    question_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    choice_index: Mapped[int] = mapped_column(Integer)
