# -*- coding: utf-8 -*-
"""人审四态（第14周②）回归测试：内存 SQLite，不依赖外部服务。"""
from __future__ import annotations

import datetime
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models_registry  # noqa: F401  注册全部表
from app.content import review
from app.content.models import LevelRow
from app.db import Base, JSONText, create_all
from app.platform.envelope import ApiError

NOW = datetime.datetime(2026, 12, 6, 12, 0, 0)


class ReviewFlowTest(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite://", future=True)
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine, expire_on_commit=False)()
        self.db.add(LevelRow(
            id="L01", order=1, layer="final", zone="final", published=False, skeleton_public=True,
            content=JSONText.dump({"title": "测试关", "targetSound": "an、ang"}),
            review_status=review.DRAFT, creator="C", version=1,
            created_at=NOW, updated_at=NOW,
        ))
        self.db.commit()

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()

    def _lv(self) -> LevelRow:
        lv = self.db.get(LevelRow, "L01")
        self.db.refresh(lv)
        return lv

    def test_closed_seed_level_can_enter_review_after_startup(self) -> None:
        level = self._lv()
        level.creator = "seed"
        level.review_status = review.PUBLISHED
        self.db.commit()

        with patch("app.db._engine", self.engine):
            create_all()
            self.assertEqual(self._lv().review_status, review.DRAFT)
            review.submit_review(self.db, "L01", "C")
            create_all()

        self.assertEqual(self._lv().review_status, review.PENDING)

    def test_submit_then_edit_is_blocked(self) -> None:
        review.submit_review(self.db, "L01", "C")
        self.assertEqual(self._lv().review_status, review.PENDING)
        self.assertIsNotNone(self._lv().submitted_at)
        with self.assertRaises(ApiError) as ctx:
            review.ensure_editable(self._lv())
        self.assertEqual(ctx.exception.status, 409)

    def test_creator_cannot_approve_self(self) -> None:
        review.submit_review(self.db, "L01", "C")
        with self.assertRaises(ApiError) as ctx:
            review.approve(self.db, "L01", "C")
        self.assertEqual(ctx.exception.code, "SELF_REVIEW_FORBIDDEN")
        self.assertEqual(self._lv().review_status, review.PENDING)

    def test_other_reviewer_approves(self) -> None:
        review.submit_review(self.db, "L01", "C")
        review.approve(self.db, "L01", "J")
        lv = self._lv()
        self.assertEqual(lv.review_status, review.PUBLISHED)
        self.assertTrue(lv.published)
        self.assertEqual(lv.reviewer, "J")
        self.assertIsNotNone(lv.reviewed_at)

    def test_reject_requires_comment_and_clears_on_resubmit(self) -> None:
        review.submit_review(self.db, "L01", "C")
        with self.assertRaises(ApiError) as ctx:
            review.reject(self.db, "L01", "J", "   ")
        self.assertEqual(ctx.exception.status, 422)

        review.reject(self.db, "L01", "J", "练习文案与目标音不一致")
        lv = self._lv()
        self.assertEqual(lv.review_status, review.REJECTED)
        self.assertEqual(lv.review_comment, "练习文案与目标音不一致")
        self.assertFalse(lv.published)

        review.submit_review(self.db, "L01", "C")
        lv = self._lv()
        self.assertEqual(lv.review_status, review.PENDING)
        self.assertIsNone(lv.reviewer)
        self.assertIsNone(lv.review_comment)

    def test_illegal_transition_is_rejected(self) -> None:
        with self.assertRaises(ApiError) as ctx:      # 草稿直接通过
            review.approve(self.db, "L01", "J")
        self.assertEqual(ctx.exception.status, 409)

        review.submit_review(self.db, "L01", "C")
        review.approve(self.db, "L01", "J")
        with self.assertRaises(ApiError) as ctx:      # 已发布直接提交审核
            review.submit_review(self.db, "L01", "C")
        self.assertEqual(ctx.exception.status, 409)

    def test_unpublish_returns_to_draft(self) -> None:
        review.submit_review(self.db, "L01", "C")
        review.approve(self.db, "L01", "J")
        review.unpublish(self.db, "L01", "J")
        lv = self._lv()
        self.assertEqual(lv.review_status, review.DRAFT)
        self.assertFalse(lv.published)
        review.ensure_editable(lv)                    # 回到草稿后可编辑


if __name__ == "__main__":
    unittest.main()
