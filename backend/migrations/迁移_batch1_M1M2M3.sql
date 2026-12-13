-- ============================================================
-- DB 重构第一批迁移 SQL（第 14 周交付：M1 + M2 + M3）
-- 18 表 25 外键 → 15 表 21 外键（article.demo_media_id 外键随第二批拆列新增）
-- 基线：main @ be9bc9a（18 表、25 外键），SQLite 3.35+（需支持 DROP COLUMN 与 json_group_array ORDER BY）
--
-- 与《DB重构冻结版 v1.1》草案的差异（见《DB重构冻结版_v1.2增补》）：
--   · cache 增加 subkind 列：草案把 feature_cache.kind（f0/formants/…）直接丢弃，
--     合并后特征缓存无法按细类查询且唯一键冲突；改为 kind('feature') + subkind 两列。
--   · takes_payload 元素补充 created_at：草案漏了，会导致前端 createdAt 字段丢失。
--   · cache.id 用 INTEGER 自增主键（草案写 TEXT，与旧两表 INTEGER 不一致）。
--   · 去重唯一性用部分唯一索引（SQLite 表级 UNIQUE 无法按 kind 区分两套键）。
--
-- 用法（快照库路径，对副本执行）：
--   cp data/app.db data/app.db.mig-test.db
--   sqlite3 data/app.db.mig-test.db < 迁移_batch1_M1M2M3.sql
-- 执行后跑文件末尾校验语句；开发环境常规演进仍走 seed.py --reset。
-- ============================================================
PRAGMA foreign_keys = ON;
BEGIN;

-- ------------------------------------------------------------
-- M1：pronunciation_advice → recording（1:1，advice + 四步话术内联）
-- 2026-12-13 更新：基线升至 main @ 9b68828，pronunciation_advice 已新增
-- script_status / script 两列（四步话术双产出，a566b3f），一并内联。
-- ------------------------------------------------------------
ALTER TABLE recording ADD COLUMN advice_status TEXT;
ALTER TABLE recording ADD COLUMN advice_items TEXT;
ALTER TABLE recording ADD COLUMN script_status TEXT;
ALTER TABLE recording ADD COLUMN script TEXT;

UPDATE recording
SET advice_status = (SELECT status FROM pronunciation_advice
                     WHERE pronunciation_advice.recording_id = recording.id),
    advice_items  = (SELECT items  FROM pronunciation_advice
                     WHERE pronunciation_advice.recording_id = recording.id),
    script_status = (SELECT script_status FROM pronunciation_advice
                     WHERE pronunciation_advice.recording_id = recording.id),
    script        = (SELECT script        FROM pronunciation_advice
                     WHERE pronunciation_advice.recording_id = recording.id)
WHERE EXISTS (SELECT 1 FROM pronunciation_advice
              WHERE pronunciation_advice.recording_id = recording.id);

DROP TABLE pronunciation_advice;

-- ------------------------------------------------------------
-- M2：calibration_take → calibration_session（1:N，takes 内联 JSON 数组）
-- 元素顺序按记录 id 升序（与现状 API order_by(id) 一致）；
-- created_at 转为 ISO 格式（replace(' ','T')）与代码写入格式一致；
-- API 侧 result → measurements 的映射在服务层完成，响应字段不变；
-- 音频引用完整性转为服务层校验（提交 take 时检查 audio 存在）。
-- ------------------------------------------------------------
ALTER TABLE calibration_session ADD COLUMN takes_payload TEXT;

UPDATE calibration_session
SET takes_payload = (
    SELECT json_group_array(
               json_object('ordinal', ordinal, 'audio_id', audio_id,
                           'kind', kind, 'vowel', vowel,
                           'status', status, 'result', json(result),
                           'created_at', replace(created_at, ' ', 'T'))
               ORDER BY id)
    FROM calibration_take
    WHERE calibration_take.session_id = calibration_session.id
)
WHERE EXISTS (SELECT 1 FROM calibration_take
              WHERE calibration_take.session_id = calibration_session.id);

DROP TABLE calibration_take;

-- ------------------------------------------------------------
-- M3：feature_cache + score_cache → cache（kind 判别列 + subkind 保留特征细类）
-- kind：score | feature；subkind 仅 feature 行有值（f0|formants|formants_png|spectrogram_png）
-- user_id/level_id/pcm_sha256 仅 score 行有值；algorithm_version 仅 feature 行有值
-- ------------------------------------------------------------
CREATE TABLE cache (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    kind              TEXT NOT NULL,
    subkind           TEXT,
    user_id           TEXT REFERENCES user(id)  ON DELETE CASCADE,
    audio_id          TEXT NOT NULL REFERENCES audio(id) ON DELETE CASCADE,
    pcm_sha256        TEXT,
    level_id          TEXT REFERENCES level(id) ON DELETE SET NULL,
    algorithm_version TEXT,
    provider_version  TEXT,
    payload           TEXT NOT NULL,
    created_at        TEXT NOT NULL
);

INSERT INTO cache (kind, subkind, user_id, audio_id, pcm_sha256, level_id,
                   algorithm_version, provider_version, payload, created_at)
SELECT 'feature', kind, NULL, audio_id, NULL, NULL,
       algorithm_version, NULL, payload, created_at
FROM feature_cache;

INSERT INTO cache (kind, subkind, user_id, audio_id, pcm_sha256, level_id,
                   algorithm_version, provider_version, payload, created_at)
SELECT 'score', NULL, user_id, audio_id, pcm_sha256, level_id,
       NULL, provider_version, payload, created_at
FROM score_cache;

DROP TABLE feature_cache;
DROP TABLE score_cache;

CREATE INDEX idx_cache_audio_kind ON cache (audio_id, kind);
CREATE UNIQUE INDEX uq_cache_feature
    ON cache (audio_id, subkind, algorithm_version) WHERE kind = 'feature';
CREATE UNIQUE INDEX uq_cache_score
    ON cache (user_id, pcm_sha256, level_id, provider_version) WHERE kind = 'score';

COMMIT;

-- ------------------------------------------------------------
-- 迁移后校验（逐项可核对；期望值写在各条注释）
-- ------------------------------------------------------------
-- 1) 表数量应为 15（期望 15）：
--    SELECT COUNT(*) FROM sqlite_master
--    WHERE type='table' AND name NOT LIKE 'sqlite_%';
-- 2) 外键总数应为 21（article.demo_media_id 属第二批拆列，+1 后为 22）：
--    逐表 PRAGMA foreign_key_list 累加（见《DB重构冻结版 v1.1》第 4 节清单）；
-- 3) recording 内联无孤儿（期望 0）：
--    SELECT COUNT(*) FROM recording
--    WHERE advice_status IS NOT NULL AND deleted_at IS NOT NULL;  -- 示例口径，按需调整
-- 4) calibration_session takes_payload 元素数与迁移前 calibration_take 行数一致；
-- 5) cache 合并无损（与迁移前两表行数分别相等）：
--    SELECT kind, COUNT(*) FROM cache GROUP BY kind;
-- 6) 特征细类无损：
--    SELECT subkind, COUNT(*) FROM cache WHERE kind='feature' GROUP BY subkind;
--    -- 与迁移前 feature_cache 按 kind 分组计数一致
-- 7) 无孤儿行（抽样）：
--    SELECT COUNT(*) FROM recording r
--    WHERE r.level_id IS NOT NULL
--      AND NOT EXISTS (SELECT 1 FROM level l WHERE l.id = r.level_id);  -- 期望 0
