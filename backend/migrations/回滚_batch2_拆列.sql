-- ============================================================
-- DB 重构第二批回滚 SQL（第 15 周交付，第 16 周增补同步）
-- 15 表 23 外键 → 15 表 21 外键（恢复第二批迁移前结构）
-- 前提：对执行过《迁移_batch2_拆列.sql》的库运行；SQLite 3.35+（DROP COLUMN）
--
-- 说明：
--   · 把 8 + 5 个拆出列的值以 json_set 写回各自内容文档 JSON，随后删列；
--   · 第 16 周增补列的逆操作：level.zone 直接删列（再迁移按 layer 重推导）、
--     level 人审七列删列（下次启动 create_all 会自动补回，回滚目标为迁移前结构）、
--     recording.follow_up_of 为表级自引用外键，SQLite 不支持直接 DROP，
--     对 recording 重建表移除；
--   · 重建表需在事务外先关闭外键检查（SQLite 事务内改外键开关是空操作），
--     事务结束再恢复；回滚判定：任一校验项失败即停止，走文件级恢复
--     （迁移前备份的 app.db 快照）。
-- ============================================================
PRAGMA foreign_keys = OFF;   -- 重建表期间关闭外键检查（事务外生效）
BEGIN;

-- ------------------------------------------------------------
-- R-level：8 列值写回 content JSON 后删列
-- ------------------------------------------------------------
UPDATE level SET content = json_set(content,
    '$.type', type,
    '$.author', author,
    '$.license', license,
    '$.changeNote', change_note,
    '$.professional.description', professional_description,
    '$.detection.evaluationText', evaluation_text,
    '$.detection.evaluationPinyin', evaluation_pinyin,
    '$.detection.promptText', prompt_text
);

ALTER TABLE level DROP COLUMN type;
ALTER TABLE level DROP COLUMN author;
ALTER TABLE level DROP COLUMN license;
ALTER TABLE level DROP COLUMN change_note;
ALTER TABLE level DROP COLUMN professional_description;
ALTER TABLE level DROP COLUMN evaluation_text;
ALTER TABLE level DROP COLUMN evaluation_pinyin;
ALTER TABLE level DROP COLUMN prompt_text;

-- ------------------------------------------------------------
-- R-level 增补列（第 16 周）：zone / 人审七列直接删列
-- ------------------------------------------------------------
ALTER TABLE level DROP COLUMN zone;
ALTER TABLE level DROP COLUMN review_status;
ALTER TABLE level DROP COLUMN submitted_at;
ALTER TABLE level DROP COLUMN reviewed_at;
ALTER TABLE level DROP COLUMN reviewer;
ALTER TABLE level DROP COLUMN review_comment;
ALTER TABLE level DROP COLUMN creator;
ALTER TABLE level DROP COLUMN version;

-- ------------------------------------------------------------
-- R-recording（第 16 周）：follow_up_of 为表级自引用外键，重建表移除
-- ------------------------------------------------------------
CREATE TABLE recording_rollback (
    id                     VARCHAR(64) NOT NULL PRIMARY KEY,
    user_id                VARCHAR(64) NOT NULL,
    audio_id               VARCHAR(64) NOT NULL,
    level_id               VARCHAR(16) NOT NULL,
    submission_id          VARCHAR(128) NOT NULL,
    submission_payload_hash VARCHAR(64) NOT NULL,
    status                 VARCHAR(16) NOT NULL,
    stage                  VARCHAR(16),
    outcome                VARCHAR(16),
    retryable              BOOLEAN,
    attempt                INTEGER NOT NULL,
    deadline_at            DATETIME NOT NULL,
    range_snapshot_id      VARCHAR(64),
    accepted_request_id    VARCHAR(64),
    created_at             DATETIME NOT NULL,
    completed_at           DATETIME,
    deleted_at             DATETIME,
    result_payload         TEXT,
    result_created_at      DATETIME,
    advice_status          VARCHAR(16),
    advice_items           TEXT,
    script_status          VARCHAR(16),
    script                 TEXT,
    CONSTRAINT uq_recording_submission UNIQUE (user_id, submission_id),
    FOREIGN KEY(user_id) REFERENCES user(id) ON DELETE CASCADE,
    FOREIGN KEY(audio_id) REFERENCES audio(id) ON DELETE CASCADE,
    FOREIGN KEY(level_id) REFERENCES level(id) ON DELETE RESTRICT,
    FOREIGN KEY(range_snapshot_id) REFERENCES pitch_range(id) ON DELETE CASCADE
);
INSERT INTO recording_rollback (
    id, user_id, audio_id, level_id, submission_id, submission_payload_hash,
    status, stage, outcome, retryable, attempt, deadline_at, range_snapshot_id,
    accepted_request_id, created_at, completed_at, deleted_at,
    result_payload, result_created_at, advice_status, advice_items,
    script_status, script)
SELECT id, user_id, audio_id, level_id, submission_id, submission_payload_hash,
    status, stage, outcome, retryable, attempt, deadline_at, range_snapshot_id,
    accepted_request_id, created_at, completed_at, deleted_at,
    result_payload, result_created_at, advice_status, advice_items,
    script_status, script
FROM recording;
DROP TABLE recording;
ALTER TABLE recording_rollback RENAME TO recording;

-- ------------------------------------------------------------
-- R-article：5 列值写回 content JSON 后重建表（demo_media_id 为表级外键，
-- SQLite 不支持直接 DROP 参与表级外键约束的列，重建表移除全部 5 列）
-- ------------------------------------------------------------
UPDATE article SET content = json_set(content,
    '$.title', title,
    '$.summary', summary,
    '$.markdown', markdown,
    '$.demoMediaId', demo_media_id,
    '$.demoText', demo_text
);

CREATE TABLE article_rollback (
    slug        VARCHAR(128) NOT NULL PRIMARY KEY,
    published   BOOLEAN NOT NULL,
    category_id INTEGER,
    content     TEXT NOT NULL,
    created_at  DATETIME NOT NULL,
    updated_at  DATETIME NOT NULL,
    FOREIGN KEY(category_id) REFERENCES category(id) ON DELETE RESTRICT
);
INSERT INTO article_rollback (slug, published, category_id, content, created_at, updated_at)
SELECT slug, published, category_id, content, created_at, updated_at FROM article;
DROP TABLE article;
ALTER TABLE article_rollback RENAME TO article;

COMMIT;
PRAGMA foreign_keys = ON;   -- 事务外恢复外键检查

-- ------------------------------------------------------------
-- 回滚后校验
-- ------------------------------------------------------------
-- 1) 外键总数应回到 21（article.demo_media_id、recording.follow_up_of 已删）：
--    逐表 PRAGMA foreign_key_list 累加核对。
-- 2) content JSON 键恢复：
--    SELECT COUNT(*) FROM level
--    WHERE json_extract(content, '$.type') IS NOT NULL;  -- 与迁移前行数一致
-- 3) level 表列数回到 13（第一批后结构：无拆列、无 zone、无人审列）：
--    PRAGMA table_info(level);
-- 4) recording 行数与 advice/script 列值保留（重建表后逐行核对）；
-- 5) 接口响应与迁移前一致（冒烟复测）。
