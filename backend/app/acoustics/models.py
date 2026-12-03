"""acoustics 模块表：audio（用户上传）、cache（评分去重缓存 + 声学特征缓存合一，kind 判别）。"""
from __future__ import annotations

import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AudioRow(Base):
    __tablename__ = "audio"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("user.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(16))       # recording | calibration
    original_filename: Mapped[str | None] = mapped_column(String(255))
    original_mime: Mapped[str | None] = mapped_column(String(128))
    storage_path: Mapped[str] = mapped_column(String(512))
    duration_sec: Mapped[float] = mapped_column(Float)
    pcm_sha256: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime)
    deleted_at: Mapped[datetime.datetime | None] = mapped_column(DateTime)


class CacheRow(Base):
    """feature_cache + score_cache 合并表（kind 判别列）。

    kind='feature'：声学特征缓存（F0/共振峰/图片），user_id/level_id/pcm_sha256
    为 NULL，算法去重键 = (audio_id, subkind, algorithm_version)；
    kind='score'：讯飞评分去重缓存，algorithm_version 为 NULL，
    去重键 = (user_id, pcm_sha256, level_id, provider_version)。
    """
    __tablename__ = "cache"
    __table_args__ = (
        Index("idx_cache_audio_kind", "audio_id", "kind"),
        Index("uq_cache_feature", "audio_id", "subkind", "algorithm_version",
              unique=True, sqlite_where=text("kind = 'feature'")),
        Index("uq_cache_score", "user_id", "pcm_sha256", "level_id", "provider_version",
              unique=True, sqlite_where=text("kind = 'score'")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(16))          # score | feature
    subkind: Mapped[str | None] = mapped_column(String(16))  # feature 行：f0 | formants | formants_png | spectrogram_png
    user_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("user.id", ondelete="CASCADE"))
    audio_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("audio.id", ondelete="CASCADE"), index=True)
    pcm_sha256: Mapped[str | None] = mapped_column(String(64))
    level_id: Mapped[str | None] = mapped_column(
        String(16), ForeignKey("level.id", ondelete="SET NULL"))
    algorithm_version: Mapped[str | None] = mapped_column(String(64))
    provider_version: Mapped[str | None] = mapped_column(String(32))
    payload: Mapped[str] = mapped_column(Text)             # JSON（图片则文件相对路径）
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime)
