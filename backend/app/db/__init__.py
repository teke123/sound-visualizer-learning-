"""SQLite（WAL、外键、busy_timeout）连接（ADR-1 / 技术选型）。

单进程单 worker；写事务保持短小，任何外部调用（Provider、ffmpeg、特征提取）
不得在事务内进行。sessionmaker 以 begin 语义提供，用例层自行提交。
"""
from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app import config


class Base(DeclarativeBase):
    pass


def _now() -> datetime.datetime:
    # SQLite 不保存时区；全库统一 naive UTC，避免 aware/naive 比较错误
    return _dt.datetime.now(_dt.timezone.utc).replace(tzinfo=None)


def engine_for(path: Path | None = None):
    path = path or config.DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    eng = create_engine(
        f"sqlite:///{path}",
        connect_args={"check_same_thread": False, "timeout": 30},
        pool_pre_ping=True,
    )

    @event.listens_for(eng, "connect")
    def _set_sqlite_pragma(dbapi_conn, _):  # noqa: ANN001
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()

    return eng


_engine = None
_SessionLocal: sessionmaker | None = None


def init_engine():
    global _engine, _SessionLocal
    if _engine is None:
        config.ensure_dirs()
        _engine = engine_for()
        _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


def get_session() -> Session:
    init_engine()
    assert _SessionLocal is not None
    return _SessionLocal()


def _ensure_column(table: str, column: str, ddl_type: str) -> None:
    """老库补列（1.0 无迁移历史，create_all 不会给已存在的表加列）。"""
    from sqlalchemy import inspect, text

    assert _engine is not None
    insp = inspect(_engine)
    if table not in insp.get_table_names():
        return
    if column in {c["name"] for c in insp.get_columns(table)}:
        return
    with _engine.begin() as conn:
        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl_type}"))


def create_all() -> None:
    """建全表。开发阶段以删库重建（seed.py --reset）演进结构，无迁移历史。"""
    from app import models_registry  # noqa: F401  确保全部表已注册

    init_engine()
    Base.metadata.create_all(_engine)
    # 2.0 人审位：老库补列后按 published 回填，保持两套口径一致
    for col, ddl in (
        ("review_status", "VARCHAR(16)"),
        ("submitted_at", "DATETIME"),
        ("reviewed_at", "DATETIME"),
        ("reviewer", "VARCHAR(64)"),
        ("review_comment", "TEXT"),
        ("creator", "VARCHAR(64)"),
        ("version", "INTEGER"),
    ):
        _ensure_column("level", col, ddl)
    from sqlalchemy import text

    with _engine.begin() as conn:
        conn.execute(text(
            "UPDATE level SET review_status = CASE WHEN published = 1 THEN 'published' "
            "ELSE 'draft' END WHERE review_status IS NULL"))
        # 旧种子给未开放的骨架也写了 published 审核态，纠正后可正常送审。
        conn.execute(text(
            "UPDATE level SET review_status = 'draft' "
            "WHERE creator = 'seed' AND published = 0 AND review_status = 'published'"))
        conn.execute(text("UPDATE level SET version = 1 WHERE version IS NULL"))


# --- JSON 便捷序列化（SQLite 存 JSON 文本列）---
class JSONText:
    """列上的 JSON 编解码助手（存取用 dumps/loads，保持 UTC ISO 时间）。"""

    @staticmethod
    def dump(obj) -> str:
        return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))

    @staticmethod
    def load(text, default=None):
        if not text:
            return default
        try:
            return json.loads(text)
        except (TypeError, ValueError):
            return default


def now() -> datetime.datetime:
    return _now()
