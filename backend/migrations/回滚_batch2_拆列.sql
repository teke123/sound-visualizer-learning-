-- ============================================================
-- DB 重构第二批回滚 SQL（第 15 周交付：level/article 拆列的逆操作）
-- 15 表 22 外键 → 15 表 21 外键（恢复第二批迁移前结构）
-- 前提：对执行过《迁移_batch2_拆列.sql》的库运行；SQLite 3.35+（DROP COLUMN）
--
-- 说明：
--   · 把 8 + 5 个拆出列的值以 json_set 写回各自内容文档 JSON，随后删列；
--   · 回滚判定：任一校验项失败即停止，走文件级恢复（迁移前备份的 app.db 快照）。
-- ============================================================
PRAGMA foreign_keys = ON;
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

PRAGMA foreign_keys = OFF;   -- 结构重建期间暂停外键检查（会话数据不变）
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
PRAGMA foreign_keys = ON;

COMMIT;

-- ------------------------------------------------------------
-- 回滚后校验
-- ------------------------------------------------------------
-- 1) 外键总数应回到 21（article.demo_media_id 已删）：
--    逐表 PRAGMA foreign_key_list 累加核对。
-- 2) content JSON 键恢复：
--    SELECT COUNT(*) FROM level
--    WHERE json_extract(content, '$.type') IS NOT NULL;  -- 与迁移前行数一致
-- 3) 接口响应与迁移前一致（冒烟复测）。
