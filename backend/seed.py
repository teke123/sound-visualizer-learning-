"""种子脚本：全部关卡内容 + 标定文本 + 真人语料库示范媒体（FV1~3、MV1~3）+ 参考发音人 + 文章。

用法（backend/ 目录下，须先在 .env 或环境变量配置 CORPUS_DIR）：
    python seed.py            # 幂等补种（已存在的不重做；关卡开放口径见
                              # content_seed_data.OPEN_LEVEL_IDS——课程表提及的关卡开放，
                              # 其余建档但不开放，地图呈未开放骨架）
    python seed.py --reset    # 清库重建（删除 data/app.db 与媒体目录）
"""
from __future__ import annotations

import hashlib
import re
import shutil
import sys
from pathlib import Path

import numpy as np
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from app import config
from app.acoustics import analysis, f0_pipeline, formants, transcode, vowel_stats
from app.content import review, usecases as content_uc
from app.content.models import (
    ArticleRow, CalibrationTextRow, CategoryRow, LevelAudienceRow, LevelConfusableRow,
    LevelRow, MediaAssetRow, ReferenceSpeakerRow,
)
from app.db import JSONText, create_all, get_session, now
from app.ids import new_id

SEED_ACTOR = "seed"

# 备考和职场通过关卡 ID 共享这六关的核心内容。
_NASAL_FINAL_LEVEL_IDS = ("L34", "L35", "L36", "L37", "L38", "L39", "L51", "L52", "L53")

# 六位真人发音人：(语料库子目录/编号, 展示名称, 性别, 示范 voice 标签)
CORPUS_SPEAKERS: list[tuple[str, str, str, str]] = [
    ("FV1", "女声 1（FV1）", "female", "FV1"),
    ("FV2", "女声 2（FV2）", "female", "FV2"),
    ("FV3", "女声 3（FV3）", "female", "FV3"),
    ("MV1", "男声 1（MV1）", "male", "MV1"),
    ("MV2", "男声 2（MV2）", "male", "MV2"),
    ("MV3", "男声 3（MV3）", "male", "MV3"),
]

# 每位发音人用于计算真实五度音域 [f_lo, f_hi] 的代表音节池（覆盖四声与主要元音）
_PITCH_POOL_STEMS = (
    "a1", "a2", "a3", "a4",
    "yi1", "yi2", "yi3", "yi4",
    "wu1", "wu2", "wu3", "wu4",
    "ma1", "ma2", "ma3", "ma4",
    "po1", "che1", "mi3", "bu4", "nv3",
)

# 六个单韵母 + 特殊韵母 er → 语料库纯单韵母词干（用于提取不受声母干扰的标准
# 元音空间靶区）；i/u/ü/er 语料库无裸音节，用零声母代表字词干
_VOWEL_ANCHOR_STEMS: dict[str, tuple[str, ...]] = {
    "a": ("a1", "a2", "a4"),
    "o": ("o1", "o2", "o4"),
    "e": ("e1", "e2", "e4"),
    "i": ("yi1", "yi2", "yi4"),
    "u": ("wu1", "wu2", "wu4"),
    "ü": ("yu1", "yu2", "yu4"),
    "er": ("er1", "er2", "er4"),
}

# 复合韵母 → 语料库纯复合韵母词干。基线按滑动轨迹统计（韵母区间 11 点
# 等时 F1/F2，参考 overall z 空间逐点均值/标准差），稳态单点语义对复合韵母
# 不成立；第三声低音区易带挤喉嗓音干扰共振峰，与单韵母锚点同样只取 1/2/4 声。
# ui/iu/ie/üe 语料库无裸音节，用零声母代表字词干（威/忧/耶/月）。
_COMPOUND_VOWEL_STEMS: dict[str, tuple[str, ...]] = {
    "ai": ("ai1", "ai2", "ai4"),
    "ei": ("ei1", "ei2", "ei4"),
    "ao": ("ao1", "ao2", "ao4"),
    "ou": ("ou1", "ou2", "ou4"),
    "ui": ("wei1", "wei2", "wei4"),
    "iu": ("you1", "you2", "you4"),
    "ie": ("ye1", "ye2", "ye4"),
    "üe": ("yue1", "yue2", "yue4"),
}

TRAJECTORY_POINTS = 11   # 韵母区间等时采样点数，与用户侧 measure.VOWEL_POSITIONS 同口径


def _require_corpus_dir() -> Path:
    corpus = config.CORPUS_DIR
    if corpus is None or not corpus.is_dir():
        raise SystemExit(
            "[seed][ERROR] 未找到真人语音语料库目录。\n"
            "请在仓库根目录 `.env` 或环境变量中设置 CORPUS_DIR（指向包含 FV1~3、MV1~3 的目录），\n"
            "参见 README.md 与 `.env.example`。"
        )
    missing = [code for code, *_ in CORPUS_SPEAKERS if not (corpus / code).is_dir()]
    if missing:
        raise SystemExit(
            f"[seed][ERROR] 语料库目录 {corpus} 下缺少发音人子目录：{', '.join(missing)}"
        )
    return corpus


def _reset() -> None:
    if config.DB_PATH.exists():
        config.DB_PATH.unlink()
    for suffix in ("-wal", "-shm"):
        p = Path(str(config.DB_PATH) + suffix)
        if p.exists():
            p.unlink()
    for d in (config.PRIVATE_DIR, config.MEDIA_DIR):
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
    if config.DELETION_LOG_PATH.exists():
        config.DELETION_LOG_PATH.unlink()
    print("[seed] 已重置数据库与文件存储")


def _corpus_wav(corpus: Path, speaker_code: str, stem: str) -> Path:
    path = corpus / speaker_code / f"{stem}_{speaker_code}.wav"
    if not path.is_file():
        raise FileNotFoundError(f"语料库文件不存在：{path}")
    return path


# 规范化缓存：(speaker_code, stem) → (dest_wav_path, duration_sec, sha256)
_norm_cache: dict[tuple[str, str], tuple[Path, float, str]] = {}


def _ensure_normalized_media_file(corpus: Path, speaker_code: str, stem: str) -> tuple[Path, float, str]:
    key = (speaker_code, stem)
    cached = _norm_cache.get(key)
    if cached is not None and cached[0].exists():
        return cached
    src = _corpus_wav(corpus, speaker_code, stem)
    dest = config.MEDIA_DIR / f"corpus_{speaker_code}_{stem}.wav"
    norm = transcode.normalize_to_wav(src, dest)
    digest = hashlib.sha256(dest.read_bytes()).hexdigest()
    res = (dest, norm.duration_sec, digest)
    _norm_cache[key] = res
    return res


def _import_corpus_media(db, corpus: Path, *, stem: str, text: str, speaker_code: str,
                         purpose: str, license_note: str) -> str:
    """按词干直接导入真人语料库录音（词干由种子数据显式携带，不从文本推断）。"""
    wav_path, duration, digest = _ensure_normalized_media_file(corpus, speaker_code, stem)
    media_id = new_id("md_")
    db.add(MediaAssetRow(
        id=media_id, kind="audio", filename=f"{stem}_{speaker_code}.wav",
        storage_path=str(wav_path.relative_to(config.DATA_DIR)),
        mime="audio/wav", size_bytes=wav_path.stat().st_size, purpose=purpose,
        license_note=license_note, author=speaker_code,
        sha256=digest, duration_sec=duration, text=text,
        uploaded_by=SEED_ACTOR, created_at=now(),
    ))
    return media_id


def _import_concatenated_media(db, corpus: Path, speaker_code: str, stems: list[str],
                               text: str, purpose: str, license_note: str) -> str:
    """按词干序列顺序拼接同一发音人的语料录音（多音节评测关的示范音频）。

    每段均为真实语料录音，仅按评测顺序拼接并插入 250 ms 静音间隔，不合成语音；
    标准曲线的分段口径（按评测拼音标注的音节数等分有声段）与该拼接节奏一致。
    """
    import wave

    pieces: list[bytes] = []
    for stem in stems:
        wav_path, _, _ = _ensure_normalized_media_file(corpus, speaker_code, stem)
        with wave.open(str(wav_path), "rb") as w:
            if (w.getsampwidth() != 2 or w.getnchannels() != 1
                    or w.getframerate() != transcode.SAMPLE_RATE):
                raise ValueError(f"规范化 WAV 口径异常：{wav_path}")
            pieces.append(w.readframes(w.getnframes()))
    gap = b"\x00\x00" * int(0.25 * transcode.SAMPLE_RATE)
    dest = config.MEDIA_DIR / f"corpus_{speaker_code}_{'_'.join(stems)}.wav"
    with wave.open(str(dest), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(transcode.SAMPLE_RATE)
        w.writeframes(gap.join(pieces))
    digest = hashlib.sha256(dest.read_bytes()).hexdigest()
    media_id = new_id("md_")
    db.add(MediaAssetRow(
        id=media_id, kind="audio", filename=f"{'_'.join(stems)}_{speaker_code}.wav",
        storage_path=str(dest.relative_to(config.DATA_DIR)),
        mime="audio/wav", size_bytes=dest.stat().st_size, purpose=purpose,
        license_note=license_note, author=speaker_code,
        sha256=digest, duration_sec=transcode.probe_duration(dest), text=text,
        uploaded_by=SEED_ACTOR, created_at=now(),
    ))
    return media_id


def _import_demo_media(db, corpus: Path, speaker_code: str, stems: list[str], text: str,
                       purpose: str, license_note: str) -> str:
    """关卡示范媒体导入：单词干直接导入，多词干按评测顺序拼接。"""
    if len(stems) == 1:
        return _import_corpus_media(db, corpus, stem=stems[0], text=text,
                                    speaker_code=speaker_code, purpose=purpose,
                                    license_note=license_note)
    return _import_concatenated_media(db, corpus, speaker_code, stems, text,
                                      purpose, license_note)


def seed_calibration_text(db) -> None:
    from app.content_seed_data import CALIBRATION_TEXT

    row = content_uc.get_active_calibration_text(db)
    if row is not None:
        print(f"[seed] 标定文本已存在（{row.text_version}），跳过")
        return
    for r in db.query(CalibrationTextRow).all():
        r.active = False
    db.add(CalibrationTextRow(
        text_version=CALIBRATION_TEXT["textVersion"], text=CALIBRATION_TEXT["text"],
        syllables=JSONText.dump(CALIBRATION_TEXT["syllables"]), active=True,
        note="覆盖六个单韵母并含四声起伏", updated_at=now(),
    ))
    db.commit()
    print(f"[seed] 标定文本：{CALIBRATION_TEXT['text']}")


# ---------------- 构形媒体（ma 三维资产 + 全部关卡 VTL 发音媒体） ----------------

# (引用键, backend/assets/ma 下文件名, 资产 kind, mime)
MA_ARTICULATION_ASSETS: list[tuple[str, str, str, str]] = [
    ("ma_articulation_model", "ma-articulation.glb", "model", "model/gltf-binary"),
]


def _register_articulation_assets(db) -> dict[str, str]:
    """导入 backend/assets/ma 的 ma 发音动作媒体并登记资产（按文件名幂等），
    返回引用键 → mediaId。"""
    assets_dir = Path(__file__).parent / "assets" / "ma"
    refs: dict[str, str] = {}
    for ref, filename, kind, mime in MA_ARTICULATION_ASSETS:
        src = assets_dir / filename
        if not src.is_file():
            raise SystemExit(f"[seed][ERROR] ma 构形媒体缺失：{src}")
        dest = config.MEDIA_DIR / f"ma_{filename}"
        if not dest.exists() or dest.read_bytes() != src.read_bytes():
            shutil.copyfile(src, dest)
        digest = hashlib.sha256(dest.read_bytes()).hexdigest()
        row = (db.query(MediaAssetRow)
               .filter(MediaAssetRow.filename == f"ma_{filename}",
                       MediaAssetRow.purpose == "articulation",
                       MediaAssetRow.deleted_at.is_(None))
               .first())
        if row is None:
            row = MediaAssetRow(
                id=new_id("md_"), kind=kind, filename=f"ma_{filename}",
                storage_path=str(dest.relative_to(config.DATA_DIR)), mime=mime,
                size_bytes=dest.stat().st_size, purpose="articulation",
                license_note="内部教学示意授权（脚本建模，参考轮廓教学模型，非实测数据）",
                author="内容组（发音动作示意）", sha256=digest,
                uploaded_by=SEED_ACTOR, created_at=now(),
            )
            db.add(row)
            db.commit()
            print(f"[seed] ma 构形媒体登记：ma_{filename} → {row.id}")
        refs[ref] = row.id
    return refs


def seed_articulation_media(db) -> None:
    """按内容种子的 articulation 模板写回全部关卡的构形段（新建与老库同一条路径，
    已存在的关卡也覆盖）。

    - 媒体条目的 mediaId 为 vtl-pose:/vtl-syllable: 前缀载荷键（不指向媒体资产），原样透传；
    - model3dRef 解析成登记资产（ma 三维模型）的 mediaId。
    """
    from app.content_seed_data import LEVELS

    refs = _register_articulation_assets(db)

    for item in LEVELS:
        level_id = item["id"]
        level = db.get(LevelRow, level_id)
        if level is None:
            continue
        template = item.get("articulation") or {}
        media = [dict(m) for m in template.get("media", [])]
        art: dict = {"media": media}
        model_ref = template.get("model3dRef")
        if model_ref:
            art["model3dMediaId"] = refs[model_ref]
        content = JSONText.load(level.content, {})
        content["articulation"] = art
        level.content = JSONText.dump(content)
        level.updated_at = now()
        db.commit()
        print(f"[seed] {level_id} 构形媒体就绪"
              f"（{', '.join(m.get('component', m.get('kind', 'media')) for m in media)}）")


def _select_vowel_ceiling(wav_path: Path, gender_key: str, vowel: str) -> float:
    """单条元音录音的共振峰上限：有声 F0 中位数分档的性别默认为基础上限，
    ±500 Hz 候选里按该单韵母的期望范围门控 + 轨迹平滑度寻优
    （formants.select_ceiling，与用户侧测量/个人标定同一实现）。"""
    import parselmouth

    snd = parselmouth.Sound(str(wav_path))
    track = f0_pipeline.extract_track_from_sound(snd)
    voiced_f0 = track.f0[np.isfinite(track.f0)]
    base = (formants.default_ceiling(float(np.median(voiced_f0)))
            if voiced_f0.size else formants.CEILING_FEMALE_HZ)
    fm = formants.to_formant_burg(snd, base)
    times = np.asarray(fm.xs(), dtype=float)
    frames = np.isfinite(formants.f0_nearest(track.times, track.f0, times))
    ceiling, _, _, _ = formants.select_ceiling(
        formants.burg_cache(snd), times, frames, base, vowel,
        vowel_window=formants.vowel_expected_window(gender_key, vowel))
    return ceiling


def _sample_final_trajectory(fm: analysis.FormantResult, n: int = TRAJECTORY_POINTS,
                             half_win: float = 0.010) -> list[tuple[float | None, float | None]]:
    """最长有声段内 n 点等时 F1/F2（Hz）：每点取 ±half_win 内有效帧的中位数
    （与用户侧测量层 formants_at 同窗口口径），缺测记 None。"""
    if not fm.vowel_segments:
        return []
    t0, t1 = max(fm.vowel_segments, key=lambda seg: seg[1] - seg[0])
    frames = [(fr["t"], fr["f1"], fr["f2"]) for fr in fm.frames if "f1" in fr and "f2" in fr]
    samples: list[tuple[float | None, float | None]] = []
    for i in range(n):
        t = float(t0) + (i / (n - 1)) * (float(t1) - float(t0))
        near = [(f1, f2) for ft, f1, f2 in frames if abs(ft - t) <= half_win]
        if near:
            samples.append((float(np.median([f1 for f1, _ in near])),
                            float(np.median([f2 for _, f2 in near]))))
        else:
            samples.append((None, None))
    return samples


def _compound_vowel_baseline(corpus: Path, speaker_code: str, gender_key: str,
                             vowel: str, stems: tuple[str, ...],
                             overall: dict) -> dict | None:
    """复合韵母基线轨迹：各 token 韵母区间 11 点等时 F1/F2 → 参考 overall z
    空间逐点均值/标准差（content._reference_trajectory 与复合韵母关参考轨迹
    的取数源）。共振峰上限走 select_ceiling 的复合韵母路径（无单韵母期望
    范围门控，按 F2 带宽可信性 + 轨迹平滑度寻优）。某等时点全部 token 缺测
    视为轨迹不完整，返回 None 不下发。"""
    z_rows: list[list[tuple[float | None, float | None]]] = []
    for stem in stems:
        wav_path, _, _ = _ensure_normalized_media_file(corpus, speaker_code, stem)
        ceiling = _select_vowel_ceiling(wav_path, gender_key, vowel)
        fm = analysis.extract_formants(wav_path, max_formant=ceiling)
        samples = _sample_final_trajectory(fm)
        if not any(f1 is not None and f2 is not None for f1, f2 in samples):
            continue
        z_rows.append([
            (None if f1 is None or f2 is None else
             tuple(vowel_stats.z_score([f1, f2],
                                       [overall["f1Mean"], overall["f2Mean"]],
                                       [overall["f1Std"], overall["f2Std"]])))
            for f1, f2 in samples])
    if not z_rows:
        return None
    f1_z: list[float] = []
    f2_z: list[float] = []
    f1_std: list[float] = []
    f2_std: list[float] = []
    for i in range(TRAJECTORY_POINTS):
        col = np.asarray([row[i] for row in z_rows
                          if row[i] is not None], dtype=float)
        if col.shape[0] == 0:
            return None
        f1_z.append(round(float(col[:, 0].mean()), 3))
        f2_z.append(round(float(col[:, 1].mean()), 3))
        f1_std.append(round(float(col[:, 0].std()), 3))
        f2_std.append(round(float(col[:, 1].std()), 3))
    return {"kind": "trajectory",
            "t": [round(i / (TRAJECTORY_POINTS - 1), 3) for i in range(TRAJECTORY_POINTS)],
            "f1Z": f1_z, "f2Z": f2_z, "f1StdZ": f1_std, "f2StdZ": f2_std,
            "nSamples": len(z_rows)}


def _compute_speaker_baseline(corpus: Path, speaker_code: str, gender: str) -> tuple[float, float, dict]:
    """用发音人真实语料计算稳健五度音域 (f_lo, f_hi) 与元音空间 vowel_space：
    六单韵母 v2 逐元音统计（F1/F2 均值与标准差 + 样本数，overall 统计），
    外加四复合韵母的滑动轨迹统计（kind=trajectory，逐点 z 均值/标准差）。

    元音共振峰上限与参考语料 speakers.json 同一口径（public/data/speakers.json，
    由 references/vowel-space-prototype/dataprep/build_speakers_json.py 生成，
    EXPECTED_F 与 formants.EXPECTED_FORMANT_HZ 同表）：每条 token 在性别基础
    上限 ±500 Hz 内按「单韵母期望范围门控 + 轨迹平滑度」寻优（女声 [i] 在
    固定上限 5500 Hz 及以下 F2 塌缩至 1900–2300 Hz，6000 Hz 才锁定真实 F2）。
    DB 参考发音人基线与 speakers.json 两套数据面同源，改动口径必须两边同时
    重算（speakers.json 用 build_speakers_json.py，DB 基线重跑本脚本）。"""
    hz_all: list[float] = []
    for stem in _PITCH_POOL_STEMS:
        wav_path, _, _ = _ensure_normalized_media_file(corpus, speaker_code, stem)
        track = f0_pipeline.extract_track(wav_path)
        hz_all.extend(f0_pipeline.calibration_frequencies(track, [(0.0, track.duration)]))
    rng = analysis.robust_pitch_range(np.array(hz_all, dtype=float))
    if rng is None:
        raise RuntimeError(f"发音人 {speaker_code} 音域统计失败")
    f_lo, f_hi = rng

    gender_key = "M" if gender == "male" else "F"
    vowel_space: dict = {}
    f1_all: list[float] = []
    f2_all: list[float] = []
    for vowel, stems in _VOWEL_ANCHOR_STEMS.items():
        v_f1s: list[float] = []
        v_f2s: list[float] = []
        for stem in stems:
            wav_path, _, _ = _ensure_normalized_media_file(corpus, speaker_code, stem)
            ceiling = _select_vowel_ceiling(wav_path, gender_key, vowel)
            fm = analysis.extract_formants(wav_path, max_formant=ceiling)
            stats = analysis.formant_stats_in_segments(
                fm, fm.vowel_segments, transcode.read_pcm_samples(wav_path))
            if stats:
                v_f1s.append(stats["f1Mean"])
                v_f2s.append(stats["f2Mean"])
        if v_f1s:
            vowel_space[vowel] = {
                "f1Mean": round(float(np.mean(v_f1s)), 1),
                "f2Mean": round(float(np.mean(v_f2s)), 1),
                "f1Std": round(float(np.std(v_f1s)), 1),
                "f2Std": round(float(np.std(v_f2s)), 1),
                "nSamples": len(v_f1s),
            }
            f1_all.append(vowel_space[vowel]["f1Mean"])
            f2_all.append(vowel_space[vowel]["f2Mean"])

    vowel_space["overall"] = {
        "f1Mean": round(float(np.mean(f1_all)), 1),
        "f2Mean": round(float(np.mean(f2_all)), 1),
        "f1Std": round(float(np.std(f1_all)), 1) or 1.0,
        "f2Std": round(float(np.std(f2_all)), 1) or 1.0,
    }
    # 复合韵母轨迹统计放在 overall 之后：z 归一化用六单韵母锚点的 overall 统计，
    # 复合韵母不进入 overall（锚点口径保持纯单韵母）
    for vowel, stems in _COMPOUND_VOWEL_STEMS.items():
        baseline = _compound_vowel_baseline(corpus, speaker_code, gender_key,
                                            vowel, stems, vowel_space["overall"])
        if baseline is not None:
            vowel_space[vowel] = baseline
    vowel_space["algorithmVersion"] = config.ALGORITHM_VERSION
    return f_lo, f_hi, vowel_space


def seed_reference_speakers(db, corpus: Path) -> dict[str, str]:
    """登记 FV1~3、MV1~3 六位真实参考发音人，返回 speaker_code/gender → id 映射。"""
    existing_rows = db.query(ReferenceSpeakerRow).all()
    if len(existing_rows) >= len(CORPUS_SPEAKERS):
        mapping: dict[str, str] = {}
        for r in existing_rows:
            for code, *_ in CORPUS_SPEAKERS:
                if code in r.name:
                    mapping[code] = r.id
            mapping.setdefault(r.gender, r.id)
        print(f"[seed] 参考发音人已存在：{list(mapping.keys())}")
        return mapping

    # 清理残缺旧行重建
    for r in existing_rows:
        db.delete(r)
    db.flush()

    speakers: dict[str, str] = {}
    for code, display_name, gender, _ in CORPUS_SPEAKERS:
        f_lo, f_hi, vowel_space = _compute_speaker_baseline(corpus, code, gender)
        row = ReferenceSpeakerRow(
            id=new_id("spk_"), name=display_name, gender=gender,
            f_lo=f_lo, f_hi=f_hi,
            vowel_space=JSONText.dump(vowel_space),
            algorithm_version=config.ALGORITHM_VERSION,
            registered_at=now(), note=f"真人标准音节语料库（{code}）标定登记",
        )
        db.add(row)
        speakers[code] = row.id
        # male 默认指向 MV1，female 默认指向 FV1
        speakers.setdefault(gender, row.id)
        print(f"[seed] 参考发音人 {code} ({gender}): {f_lo}–{f_hi} Hz")
    db.commit()
    return speakers


def seed_levels(db, corpus: Path, speakers: dict[str, str]) -> None:
    from app.content_seed_data import LEVELS, OPEN_LEVEL_IDS

    pending_confusables: list[tuple[str, str]] = []
    for item in LEVELS:
        level_id = item["id"]
        if db.get(LevelRow, level_id) is not None:
            print(f"[seed] {level_id} 已存在，跳过")
            continue
        content = dict(item)
        license_note = item.get("license", "真人标准音节语料库授权")

        # 示范词干：优先 item 级 demoStems（多音节评测关按评测顺序拼接）/ demoStem
        # （听辨型关卡无 detection），回退评测语料词干
        det_raw = item.get("detection") or {}
        demo_stems: list[str] = list(item.get("demoStems") or [])
        if not demo_stems:
            demo_stems = [item.get("demoStem") or det_raw.get("evaluationStem") or ""]
        demo_text = item.get("demoText") or det_raw.get("evaluationText") or \
            item.get("representativeChar", item["targetSound"])

        # 示范音频：将 FV1~3、MV1~3 全部放入关卡 demos 供学习者切换试听
        demos = []
        for code, _, _, voice_tag in CORPUS_SPEAKERS:
            media_id = _import_demo_media(
                db, corpus, code, demo_stems, demo_text,
                purpose="demo", license_note=license_note,
            )
            demos.append({
                "ref": f"{level_id}_demo_normal_{code}",
                "speed": "normal",
                "voice": voice_tag,
                "mediaId": media_id,
            })
        content["demos"] = demos

        # 听辨题刺激音频（交替使用 FV2 / MV2 真人发音，避免与默认参考音完全重合同一个文件）
        quizzes = []
        for idx, q in enumerate(content.get("quizzes", [])):
            q_spk = "FV2" if idx % 2 == 0 else "MV2"
            stim_text = q.get("stimulusText", demo_text)
            media_id = _import_corpus_media(
                db, corpus, stem=q["stimulusStem"], text=stim_text, speaker_code=q_spk,
                purpose="quiz", license_note=license_note,
            )
            quizzes.append({**q, "stimulusMediaId": media_id})
        content["quizzes"] = quizzes

        # 检测任务（听辨型关卡不配检测）：参考示范 + 对应真实参考发音人
        if det_raw:
            det = dict(det_raw)
            sample_voice = det.get("sampleVoice", "male")
            sample_spk = sample_voice if sample_voice in speakers and sample_voice not in ("male", "female") \
                else ("MV1" if sample_voice == "male" else "FV1")
            eval_text = det.get("evaluationText", demo_text)
            det["sampleMediaId"] = _import_demo_media(
                db, corpus, sample_spk, demo_stems, eval_text,
                purpose="demo", license_note=license_note,
            )
            det["referenceSpeakerId"] = speakers[sample_spk]
            content["detection"] = det

        # 标准曲线（基于真实参考示范与真实发音人基线计算）
        content = content_uc.prepare_level_content(db, content)
        curve_segments = len((content.get("standardCurve") or {}).get("segments") or [])
        cols = content_uc.split_level_content(content)

        published = level_id in OPEN_LEVEL_IDS
        db.add(LevelRow(id=level_id, order=item["order"], layer=item["layer"],
                        zone=item["zone"], published=published,
                        skeleton_public=bool(item.get("skeletonPublic", True)),
                        content=JSONText.dump(content),
                        review_status=review.PUBLISHED if published else review.DRAFT,
                        creator="seed", version=1,
                        created_at=now(), updated_at=now(), **cols))
        # 混淆项可能引用尚未插入的关卡（前向引用），全部关卡就绪后统一建关联
        pending_confusables.extend(
            (level_id, other_id) for other_id in sorted(set(item.get("confusables") or [])))
        db.commit()
        state = "已开放" if published else "未开放（骨架）"
        print(f"[seed] {level_id} {state}（{item['targetSound']}，6 发音人示范，标准曲线 {curve_segments} 段）")

    for level_id, other_id in pending_confusables:
        db.add(LevelConfusableRow(level_id=level_id, confusable_level_id=other_id))
    db.commit()
    if pending_confusables:
        print(f"[seed] 关卡混淆项关联：{len(pending_confusables)} 条")


def seed_level_audiences(db) -> None:
    level_ids = db.scalars(
        select(LevelRow.id).where(LevelRow.id.in_(_NASAL_FINAL_LEVEL_IDS))
    ).all()
    if not level_ids:
        return

    rows = [
        {"level_id": level_id, "audience": audience}
        for level_id in level_ids
        for audience in ("exam", "workplace")
    ]
    db.execute(insert(LevelAudienceRow).values(rows).on_conflict_do_nothing())
    db.commit()


def seed_articles(db) -> None:
    """文章种子：分类 + 文章按 slug 幂等 upsert（内容以种子为准覆盖）。

    markdown 与 demo 里的 {aud:词干_发音人} 占位在播种时解析成关卡示范媒体
    （seed_levels 已导入的同名语料资产），解析不到直接报错，不做静默兜底。
    """
    from app.articles_seed_data import ARTICLES_SEED, CATEGORY_NAMES

    def _resolve_audio(ref: str) -> str:
        # 语料媒体文件名带发音人后缀（ma1_FV1.wav）；不带后缀的词干统一取女声 1
        filename = ref if "_" in ref else f"{ref}_FV1"
        row = (db.query(MediaAssetRow)
               .filter(MediaAssetRow.filename == f"{filename}.wav",
                       MediaAssetRow.purpose == "demo",
                       MediaAssetRow.deleted_at.is_(None))
               .first())
        if row is None:
            raise SystemExit(f"[seed][ERROR] 文章示范音频缺失：{filename}.wav（请先播种关卡媒体）")
        return row.id

    for name in CATEGORY_NAMES:
        if db.query(CategoryRow).filter(CategoryRow.name == name).first() is None:
            db.add(CategoryRow(name=name, created_at=now()))
    db.commit()
    categories = {c.name: c.id for c in db.query(CategoryRow).all()}

    for seed in ARTICLES_SEED:
        markdown = re.sub(r"\{aud:([A-Za-z0-9_]+)\}",
                          lambda m: _resolve_audio(m.group(1)), seed["markdown"])
        content = {
            "title": seed["title"],
            "summary": seed["summary"],
            "markdown": markdown,
            "demoMediaId": _resolve_audio(seed["demoStem"]),
            "demoText": seed.get("demoText", ""),
            "practice": seed.get("practice") or [],
            "references": seed.get("references") or [],
            "relatedLevelIds": seed.get("relatedLevelIds") or [],
        }
        row = db.get(ArticleRow, seed["slug"])
        if row is None:
            row = ArticleRow(slug=seed["slug"], created_at=now())
            db.add(row)
        row.published = True
        row.category_id = categories[seed["category"]]
        row.content = JSONText.dump(content)
        row.updated_at = now()
        db.commit()
        print(f"[seed] 文章：{seed['slug']}《{seed['title']}》（{seed['category']}）")


def main() -> None:
    args = sys.argv[1:]
    if "--reset" in args:
        _reset()

    corpus = _require_corpus_dir()
    config.ensure_dirs()
    create_all()
    db = get_session()
    try:
        seed_calibration_text(db)
        speakers = seed_reference_speakers(db, corpus)
        if not speakers:
            print("[seed][ERROR] 参考发音人登记失败，标准曲线无法生成，终止")
            return
        seed_levels(db, corpus, speakers)
        seed_level_audiences(db)
        seed_articulation_media(db)
        seed_articles(db)
        print("[seed] 完成。默认管理员：admin / admin12345（可用环境变量覆盖）")
    finally:
        db.close()


if __name__ == "__main__":
    main()
