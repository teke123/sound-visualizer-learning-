"""scoring 模块表：音域行（标定值与受理快照共用一张表，kind 判别）、
个人标定会话（会话内录音条目 takes 内联为 JSON）。

音域行即插入即冻结：标定完成插 calibration 行（当前音域 = 该用户最新一行），
录音受理插 submission_snapshot 行供该次评测固定参考范围。
"""
from __future__ import annotations

import datetime

from sqlalchemy import DateTime, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class PitchRangeRow(Base):
    __tablename__ = "pitch_range"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)   # new_id("prs_")
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("user.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))   # calibration | submission_snapshot
    f_lo: Mapped[float] = mapped_column(Float)
    f_hi: Mapped[float] = mapped_column(Float)
    vowel_space: Mapped[str | None] = mapped_column(Text)  # JSON：六元音 F1/F2 均值与总体统计
    algorithm_version: Mapped[str] = mapped_column(String(64))
    created_from: Mapped[str | None] = mapped_column(Text)  # JSON：来源说明
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime)
    deleted_at: Mapped[datetime.datetime | None] = mapped_column(DateTime)


class CalibrationSessionRow(Base):
    """个人标定会话：四元音各 2–3 条 + 一条短文的多录音标定进度与最终结果。

    会话创建时固定短文版本；最终计算成功时在同一事务写入标定行与会话完成状态。
    takes 内联在 takes_payload：JSON 数组，元素按记录 id 升序（即提交顺序），
    元素字段 ordinal / audio_id / kind / vowel / status / result / created_at。
    """
    __tablename__ = "calibration_session"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("user.id", ondelete="CASCADE"), index=True)
    text_version: Mapped[str] = mapped_column(String(16))
    passage_text: Mapped[str] = mapped_column(Text)        # 会话创建时固定的短文正文
    passage_pinyin: Mapped[str] = mapped_column(Text)      # JSON：逐字 [{text, pinyin}]
    status: Mapped[str] = mapped_column(String(16), default="active")   # active | completed
    calc_state: Mapped[str] = mapped_column(String(16), default="idle")  # idle | processing | done | failed
    last_error: Mapped[str | None] = mapped_column(Text)
    extra: Mapped[str | None] = mapped_column(Text)   # JSON：会话级扩展状态（各元音自动补录预算）
    snapshot_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("pitch_range.id", ondelete="CASCADE"))
    takes_payload: Mapped[str | None] = mapped_column(Text)  # JSON：标定录音条目数组
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime)
