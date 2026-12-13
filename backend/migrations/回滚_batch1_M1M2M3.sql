-- ============================================================
-- DB 重构第一批回滚 SQL（第 14 周交付：M1 + M2 + M3 的逆操作）
-- 15 表 21 外键 → 18 表 25 外键（恢复迁移前结构）
-- 前提：对执行过《迁移_batch1_M1M2M3.sql》的库运行；SQLite 3.35+（DROP COLUMN）
--
-- 说明：
--   · 恢复 pronunciation_advice / calibration_take / feature_cache / score_cache
--     四张表并回填数据，随后移除 recording / calibration_session 的追加列、删除 cache；
--   · calibration_take 的整数自增 id 按 takes_payload 数组顺序重新分配
--     （数组顺序即迁移时的记录 id 升序）；
--   · 回滚判定：任一校验项失败即停止，走文件级恢复（迁移前备份的 app.db 快照）。
-- ============================================================
PRAGMA foreign_keys = ON;
BEGIN;

-- ------------------------------------------------------------
-- R-M1：重建 pronunciation_advice，清除 recording 内联列
-- 2026-12-13 更新：基线升至 main @ 9b68828，pronunciation_advice 含
-- script_status / script 两列（四步话术），一并恢复。
-- ------------------------------------------------------------
CREATE TABLE pronunciation_advice (
    recording_id  TEXT PRIMARY KEY REFERENCES recording(id) ON DELETE CASCADE,
    status        TEXT NOT NULL,
    items         TEXT,
    script_status TEXT NOT NULL,
    script        TEXT
);

INSERT INTO pronunciation_advice (recording_id, status, items, script_status, script)
SELECT id, advice_status, advice_items, COALESCE(script_status, 'unavailable'), script
FROM recording
WHERE advice_status IS NOT NULL;

ALTER TABLE recording DROP COLUMN advice_status;
ALTER TABLE recording DROP COLUMN advice_items;
ALTER TABLE recording DROP COLUMN script_status;
ALTER TABLE recording DROP COLUMN script;

-- ------------------------------------------------------------
-- R-M2：重建 calibration_take，清除 calibration_session 内联列
-- ------------------------------------------------------------
CREATE TABLE calibration_take (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES calibration_session(id) ON DELETE CASCADE,
    audio_id   TEXT NOT NULL REFERENCES audio(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,
    vowel      TEXT,
    ordinal    INTEGER NOT NULL,
    status     TEXT NOT NULL DEFAULT 'accepted',
    result     TEXT NOT NULL,
    created_at TEXT NOT NULL
);

INSERT INTO calibration_take (session_id, audio_id, kind, vowel, ordinal, status,
                              result, created_at)
SELECT cs.id,
       json_extract(j.value, '$.audio_id'),
       json_extract(j.value, '$.kind'),
       json_extract(j.value, '$.vowel'),
       json_extract(j.value, '$.ordinal'),
       json_extract(j.value, '$.status'),
       json_extract(j.value, '$.result'),
       replace(json_extract(j.value, '$.created_at'), 'T', ' ')
FROM calibration_session cs, json_each(cs.takes_payload) j
WHERE cs.takes_payload IS NOT NULL;

ALTER TABLE calibration_session DROP COLUMN takes_payload;

-- ------------------------------------------------------------
-- R-M3：重建 feature_cache / score_cache，删除 cache
-- ------------------------------------------------------------
CREATE TABLE feature_cache (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    audio_id          TEXT NOT NULL REFERENCES audio(id) ON DELETE CASCADE,
    kind              TEXT NOT NULL,
    algorithm_version TEXT NOT NULL,
    payload           TEXT NOT NULL,
    created_at        TEXT NOT NULL,
    UNIQUE (audio_id, kind, algorithm_version)
);

CREATE TABLE score_cache (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id          TEXT NOT NULL REFERENCES user(id) ON DELETE CASCADE,
    audio_id         TEXT NOT NULL REFERENCES audio(id) ON DELETE CASCADE,
    pcm_sha256       TEXT NOT NULL,
    level_id         TEXT NOT NULL REFERENCES level(id) ON DELETE CASCADE,
    provider_version TEXT NOT NULL,
    payload          TEXT NOT NULL,
    created_at       TEXT NOT NULL,
    UNIQUE (user_id, pcm_sha256, level_id, provider_version)
);

INSERT INTO feature_cache (id, audio_id, kind, algorithm_version, payload, created_at)
SELECT id, audio_id, subkind, algorithm_version, payload, created_at
FROM cache WHERE kind = 'feature';

INSERT INTO score_cache (id, user_id, audio_id, pcm_sha256, level_id,
                         provider_version, payload, created_at)
SELECT id, user_id, audio_id, pcm_sha256, level_id,
       provider_version, payload, created_at
FROM cache WHERE kind = 'score';

DROP TABLE cache;

COMMIT;

-- ------------------------------------------------------------
-- 回滚后校验
-- ------------------------------------------------------------
-- 1) 表数量应回到 18：
--    SELECT COUNT(*) FROM sqlite_master
--    WHERE type='table' AND name NOT LIKE 'sqlite_%';
-- 2) 外键总数应回到 25（逐表 PRAGMA foreign_key_list 累加核对）；
-- 3) 四张表行数与迁移前一致：
--    SELECT COUNT(*) FROM pronunciation_advice;
--    SELECT COUNT(*) FROM calibration_take;
--    SELECT COUNT(*) FROM feature_cache;
--    SELECT COUNT(*) FROM score_cache;
