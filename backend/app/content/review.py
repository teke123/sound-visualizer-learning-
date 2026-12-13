# -*- coding: utf-8 -*-
"""2.0 人审位用例：草稿 → 提交审核 → 通过/驳回 → 下架。

口径来源：第 6 周 CMS 四状态机（`UNIT_STATUS_TRANSITIONS`）与 Z-Zhou 分支的
`CMS_API.md`；差异是把状态落在 main 的 `level` 表上，而不是旧 `pronunciation_units`。

规则（与分工表 / 第 7 周规范一致）：
- 录入即草稿；只有 `draft` / `rejected` 允许改内容；
- 状态只能走本模块的流转函数，编辑接口不得直改 `review_status`；
- 驳回必须带原因；
- 创建人不可自审（`reviewer == creator` 直接拒绝）；
- `published` 布尔列是对外可见口径，与 `review_status == "published"` 保持一致。
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.content.models import LevelRow
from app.db import now
from app.platform.envelope import ApiError

DRAFT = "draft"
PENDING = "pending_review"
REJECTED = "rejected"
PUBLISHED = "published"

STATUSES = (DRAFT, PENDING, REJECTED, PUBLISHED)

# 单一事实来源：允许的动作 → 目标状态
TRANSITIONS: dict[str, dict[str, str]] = {
    DRAFT: {"submit_review": PENDING},
    REJECTED: {"submit_review": PENDING},
    PENDING: {"approve": PUBLISHED, "reject": REJECTED},
    PUBLISHED: {"unpublish": DRAFT},
}

EDITABLE_STATUSES = (DRAFT, REJECTED)

STATUS_LABEL = {
    DRAFT: "草稿",
    PENDING: "待审核",
    REJECTED: "已驳回",
    PUBLISHED: "已发布",
}


def _level(db: Session, level_id: str) -> LevelRow:
    level = db.get(LevelRow, level_id)
    if level is None:
        raise ApiError(404, "NOT_FOUND", "关卡不存在")
    return level


def _require_status(level: LevelRow, action: str) -> str:
    """校验当前状态是否允许该动作，返回目标状态。"""
    current = level.review_status or (PUBLISHED if level.published else DRAFT)
    target = TRANSITIONS.get(current, {}).get(action)
    if target is None:
        raise ApiError(
            409, "STATE_CONFLICT",
            f"关卡当前状态为「{STATUS_LABEL.get(current, current)}」，不能执行「{action}」",
            data={"reviewStatus": current, "allowed": sorted(TRANSITIONS.get(current, {}))},
        )
    return target


def review_view(level: LevelRow) -> dict:
    return {
        "reviewStatus": level.review_status or (PUBLISHED if level.published else DRAFT),
        "submittedAt": level.submitted_at.isoformat() if level.submitted_at else None,
        "reviewedAt": level.reviewed_at.isoformat() if level.reviewed_at else None,
        "reviewer": level.reviewer,
        "reviewComment": level.review_comment,
        "creator": level.creator,
        "version": level.version or 1,
    }


def ensure_editable(level: LevelRow) -> None:
    """内容编辑守卫：待审 / 已发布不允许改内容。"""
    current = level.review_status or (PUBLISHED if level.published else DRAFT)
    if current not in EDITABLE_STATUSES:
        raise ApiError(
            409, "STATE_CONFLICT",
            f"「{STATUS_LABEL.get(current, current)}」状态不允许修改内容，请先退回草稿",
            data={"reviewStatus": current},
        )


def submit_review(db: Session, level_id: str, operator: str) -> dict:
    level = _level(db, level_id)
    _require_status(level, "submit_review")
    level.review_status = PENDING
    level.submitted_at = now()
    # 重新提交时清空上一轮审核结论（避免旧驳回意见挂在新稿上）
    level.reviewed_at = None
    level.reviewer = None
    level.review_comment = None
    level.updated_at = now()
    db.commit()
    return {"levelId": level_id, **review_view(level)}


def approve(db: Session, level_id: str, operator: str) -> dict:
    level = _level(db, level_id)
    _require_status(level, "approve")
    if level.creator and operator and level.creator == operator:
        raise ApiError(403, "SELF_REVIEW_FORBIDDEN", "创建人不能审核自己录的关卡")
    level.review_status = PUBLISHED
    level.published = True
    level.reviewed_at = now()
    level.reviewer = operator or "admin"
    level.updated_at = now()
    db.commit()
    return {"levelId": level_id, **review_view(level)}


def reject(db: Session, level_id: str, operator: str, comment: str) -> dict:
    level = _level(db, level_id)
    _require_status(level, "reject")
    if not (comment or "").strip():
        raise ApiError(422, "VALIDATION_ERROR", "驳回必须填写原因")
    level.review_status = REJECTED
    level.published = False
    level.reviewed_at = now()
    level.reviewer = operator or "admin"
    level.review_comment = comment.strip()
    level.updated_at = now()
    db.commit()
    return {"levelId": level_id, **review_view(level)}


def unpublish(db: Session, level_id: str, operator: str) -> dict:
    level = _level(db, level_id)
    _require_status(level, "unpublish")
    level.review_status = DRAFT
    level.published = False
    level.updated_at = now()
    db.commit()
    return {"levelId": level_id, **review_view(level)}


def sync_for_publish(level: LevelRow, published: bool) -> None:
    """兼容旧的一键开放接口：保持 published 与 review_status 一致。"""
    if published:
        level.review_status = PUBLISHED
        if level.reviewed_at is None:
            level.reviewed_at = now()
        level.reviewer = level.reviewer or "admin"
    elif (level.review_status or PUBLISHED) == PUBLISHED:
        level.review_status = DRAFT
