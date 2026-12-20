-- ============================================================
-- DB 重构第二批迁移 SQL（第 15 周交付，第 16 周增补）
-- 15 表 21 外键 → 15 表 23 外键
--   第 15 周：level 8 列 + article 5 列拆列（article.demo_media_id 新增外键）
--   第 16 周增补：level.zone 分区列、recording.follow_up_of 对照重录列（自引用外键）、
--                level 人审七列（与 db/__init__.create_all 的自动补列同口径）
-- 基线：main @ 9b68828（第一批迁移已落地），SQLite 3.35+
--
-- 依据：《DB重构冻结版 v1.3 增补》+《迁移草案_batch2_v1.1修订.sql》
--   · level 拆列 8 列：type、author、license、change_note、
--     professional_description、evaluation_text、evaluation_pinyin、prompt_text；
--     representativeChar 与 tags 保留在 content JSON（C 回复：搜索保持应用层，
--     SQL 列过滤无法等价）。
--   · article 拆列 5 列：title、summary、markdown、demo_media_id（外键）、demo_text。
--   · 搜索实现不变（应用层）；不新增搜索索引。
--   · 第 16 周：zone 按 layer 推导回填（迁移基线的库尚无声调区关，vowel/final/
--     initial 一一对应，其余归 syllable；新关一律由 seed 按分区写入）；
--     follow_up_of 通过列级 REFERENCES 建自引用外键；人审七列的回填口径
--     与 create_all 启动补丁一致（published=1 → published，否则 draft）。
--
-- 用法（快照库路径，对副本执行）：
--   cp data/app.db data/app.db.mig-test.db
--   sqlite3 data/app.db.mig-test.db < 迁移_batch2_拆列.sql
-- 执行后跑文件末尾校验语句；开发环境常规演进仍走 seed.py --reset。
-- ============================================================
PRAGMA foreign_keys = ON;
BEGIN;

-- ------------------------------------------------------------
-- level 拆列（8 列）
-- ------------------------------------------------------------
ALTER TABLE level ADD COLUMN type TEXT;
ALTER TABLE level ADD COLUMN author TEXT;
ALTER TABLE level ADD COLUMN license TEXT;
ALTER TABLE level ADD COLUMN change_note TEXT;
ALTER TABLE level ADD COLUMN professional_description TEXT;
ALTER TABLE level ADD COLUMN evaluation_text TEXT;
ALTER TABLE level ADD COLUMN evaluation_pinyin TEXT;
ALTER TABLE level ADD COLUMN prompt_text TEXT;

UPDATE level SET
    type = json_extract(content, '$.type'),
    author = json_extract(content, '$.author'),
    license = json_extract(content, '$.license'),
    change_note = json_extract(content, '$.changeNote'),
    professional_description = json_extract(content, '$.professional.description'),
    evaluation_text = json_extract(content, '$.detection.evaluationText'),
    evaluation_pinyin = json_extract(content, '$.detection.evaluationPinyin'),
    prompt_text = json_extract(content, '$.detection.promptText');

UPDATE level SET content = json_remove(
    content,
    '$.type', '$.author', '$.license', '$.changeNote',
    '$.professional.description', '$.detection.evaluationText',
    '$.detection.evaluationPinyin', '$.detection.promptText'
);

-- ------------------------------------------------------------
-- level 分区列（第 16 周增补：六区学习路径，LevelSummary/LevelDetail 契约字段）
-- ------------------------------------------------------------
ALTER TABLE level ADD COLUMN zone TEXT NOT NULL DEFAULT 'syllable';
UPDATE level SET zone = CASE
    WHEN layer = 'vowel' THEN 'vowel'
    WHEN layer = 'final' THEN 'final'
    WHEN layer = 'initial' THEN 'initial'
    ELSE 'syllable' END;

-- ------------------------------------------------------------
-- level 人审七列（第 16 周增补：V2-AC01 人审位；与 db.__init__ 启动补列同口径）
-- ------------------------------------------------------------
ALTER TABLE level ADD COLUMN review_status VARCHAR(16);
ALTER TABLE level ADD COLUMN submitted_at DATETIME;
ALTER TABLE level ADD COLUMN reviewed_at DATETIME;
ALTER TABLE level ADD COLUMN reviewer VARCHAR(64);
ALTER TABLE level ADD COLUMN review_comment TEXT;
ALTER TABLE level ADD COLUMN creator VARCHAR(64);
ALTER TABLE level ADD COLUMN version INTEGER;
UPDATE level SET review_status =
    CASE WHEN published = 1 THEN 'published' ELSE 'draft' END
WHERE review_status IS NULL;

-- ------------------------------------------------------------
-- recording 对照重录列（第 16 周增补：大模型话术对照重录，自引用外键）
-- ------------------------------------------------------------
ALTER TABLE recording ADD COLUMN follow_up_of TEXT
    REFERENCES recording(id) ON DELETE SET NULL;

-- ------------------------------------------------------------
-- article 拆列（5 列，含 demo_media_id 外键）
-- ------------------------------------------------------------
ALTER TABLE article ADD COLUMN title TEXT;
ALTER TABLE article ADD COLUMN summary TEXT;
ALTER TABLE article ADD COLUMN markdown TEXT;
ALTER TABLE article ADD COLUMN demo_media_id TEXT REFERENCES media_asset(id) ON DELETE SET NULL;
ALTER TABLE article ADD COLUMN demo_text TEXT;

UPDATE article SET
    title = json_extract(content, '$.title'),
    summary = json_extract(content, '$.summary'),
    markdown = json_extract(content, '$.markdown'),
    demo_media_id = json_extract(content, '$.demoMediaId'),
    demo_text = json_extract(content, '$.demoText');

UPDATE article SET content = json_remove(
    content, '$.title', '$.summary', '$.markdown', '$.demoMediaId', '$.demoText'
);

COMMIT;

-- ------------------------------------------------------------
-- 迁移后校验（逐项可核对）
-- ------------------------------------------------------------
-- 1) 外键总数应为 23（第一批后 21 + article.demo_media_id + recording.follow_up_of）：
--    逐表 PRAGMA foreign_key_list 累加。
-- 2) level 双写已清除（期望 0）：
--    SELECT COUNT(*) FROM level
--    WHERE json_extract(content, '$.type') IS NOT NULL;   -- 期望 0
--    （8 个拆出键逐一核对）
-- 3) representativeChar 保留在 JSON（与迁移前一致）：
--    SELECT COUNT(*) FROM level
--    WHERE json_extract(content, '$.representativeChar') IS NOT NULL;
-- 4) article 双写已清除（期望 0）：
--    SELECT COUNT(*) FROM article
--    WHERE json_extract(content, '$.title') IS NOT NULL;
-- 5) 列值与 JSON 原值一致（迁移前先记录抽查行 json_extract 值再比对）；
-- 6) zone 回填：vowel/final/initial 层与 zone 一一对应，其余为 syllable；
--    SELECT layer, zone, COUNT(*) FROM level GROUP BY layer, zone;
-- 7) 冒烟：/api/levels、/api/levels/{id}、/api/search、/api/articles、
--    /api/me/recordings 等接口响应与迁移前逐字段一致，0 个 500。
