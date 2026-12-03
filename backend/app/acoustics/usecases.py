"""acoustics 用例：上传、按 audioId 的 F0/共振峰/图片读取（本人所有权）。"""
from __future__ import annotations

from pathlib import Path
import hashlib
import json

import numpy as np
from sqlalchemy.orm import Session

from app import config
from app.acoustics import analysis, transcode
from app.acoustics import formants as formant_core
from app.acoustics.models import AudioRow, CacheRow
from app.db import JSONText, now
from app.ids import new_id
from app.platform.deletion_log import deletion_log
from app.platform.envelope import ApiError


def register_upload(db: Session, *, user_id: str, purpose: str,
                    filename: str | None, mime: str | None, raw_bytes: bytes) -> dict:
    """multipart 上传 → 转码规范化 → 落盘 + 登记（不依赖请求事务时长，
    转码完成后再开事务写行）。"""
    if len(raw_bytes) > config.MAX_UPLOAD_BYTES:
        raise ApiError(413, "FILE_TOO_LARGE",
                       f"文件过大（上限 {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB）")
    if purpose not in ("recording", "calibration"):
        raise ApiError(422, "VALIDATION_ERROR", "purpose 必须是 recording 或 calibration")

    audio_id = new_id("au_")
    dest_dir = config.PRIVATE_DIR / audio_id[:4]
    dest_dir.mkdir(parents=True, exist_ok=True)
    src_path = dest_dir / f"{audio_id}.src"
    wav_path = dest_dir / f"{audio_id}.wav"
    src_path.write_bytes(raw_bytes)
    try:
        normalized = transcode.normalize_to_wav(src_path, wav_path)
    finally:
        try:
            src_path.unlink()
        except OSError:
            pass

    if normalized.duration_sec > config.MAX_AUDIO_DURATION_SECONDS:
        wav_path.unlink(missing_ok=True)
        raise ApiError(422, "VALIDATION_ERROR",
                       f"音频时长超过 {int(config.MAX_AUDIO_DURATION_SECONDS)} 秒上限")

    row = AudioRow(
        id=audio_id,
        user_id=user_id,
        purpose=purpose,
        original_filename=filename,
        original_mime=mime,
        storage_path=str(wav_path.relative_to(config.DATA_DIR)),
        duration_sec=normalized.duration_sec,
        pcm_sha256=normalized.pcm_sha256,
        created_at=now(),
        deleted_at=None,
    )
    db.add(row)
    db.commit()
    return {
        "audioId": audio_id,
        "duration": normalized.duration_sec,
        "format": "pcm48k_16mono",
    }


def get_audio_for_read(db: Session, *, audio_id: str, user_id: str,
                       purposes: tuple[str, ...] | None = None) -> AudioRow:
    """统一私有读取守卫：归属 + 未删除（统一 404，防枚举）。"""
    row = db.get(AudioRow, audio_id)
    if row is None or row.deleted_at is not None:
        raise ApiError(404, "NOT_FOUND", "音频不存在或已删除")
    if row.user_id != user_id:
        raise ApiError(404, "NOT_FOUND", "音频不存在或已删除")
    if purposes and row.purpose not in purposes:
        raise ApiError(404, "NOT_FOUND", "音频不存在或已删除")
    return row


def audio_path(row: AudioRow) -> Path:
    return config.DATA_DIR / row.storage_path


def mark_deleted(db: Session, row: AudioRow) -> None:
    """立即逻辑失效；文件/缓存进删除日志，由清理任务物理删除。"""
    if row.deleted_at is not None:
        return
    row.deleted_at = now()
    deletion_log.append(kind="file", key=row.storage_path)
    for fc in db.query(CacheRow).filter(
            CacheRow.audio_id == row.id, CacheRow.kind == "feature").all():
        deletion_log.append(kind="feature_cache",
                            key=f"{fc.audio_id}:{fc.subkind}:{fc.algorithm_version}")
    db.flush()


# ---------------- 特征读取（按需计算 + 缓存） ----------------

def _load_or_compute(db: Session, row: AudioRow, kind: str, compute) -> dict:
    cached = (
        db.query(CacheRow)
        .filter(CacheRow.kind == "feature",
                CacheRow.audio_id == row.id, CacheRow.subkind == kind,
                CacheRow.algorithm_version == analysis.ALGORITHM_VERSION)
        .one_or_none()
    )
    if cached is not None:
        payload = JSONText.load(cached.payload, {})
        # 图片缓存存的是文件路径；文件被清理则重算
        if "path" not in payload \
                or (config.DATA_DIR / payload.get("path", "?")).exists():
            return payload
    payload = compute()
    if cached is not None:
        db.delete(cached)
        db.flush()
    db.add(CacheRow(kind="feature", subkind=kind, audio_id=row.id,
                    algorithm_version=analysis.ALGORITHM_VERSION,
                    payload=JSONText.dump(payload), created_at=now()))
    db.commit()
    return payload


def get_f0(db: Session, row: AudioRow) -> dict:
    def compute() -> dict:
        res = analysis.extract_f0(audio_path(row))
        return {
            "algorithmVersion": analysis.ALGORITHM_VERSION,
            "hopMs": int(analysis.F0_HOP_MS),
            "frames": res.frames,
            "voicedRanges": res.voiced_ranges,
            "voicedRatio": round(res.voiced_ratio, 3),
        }

    return _load_or_compute(db, row, "f0", compute)


def get_f0_swift(db: Session, row: AudioRow) -> dict:
    """SwiftF0 基频轨迹（GET /audio/{id}/f0-swift）：与 Praat 管线并行的
    第二提取器，口径与 VoxFigura 录音分析一致（20 ms 网格、46.875–2093.75 Hz）。"""
    from app.acoustics import swift_f0

    def compute() -> dict:
        track = swift_f0.extract_track(audio_path(row))
        res = analysis.f0_result_from_track(track)
        return {
            "algorithmVersion": analysis.ALGORITHM_VERSION,
            "model": swift_f0.MODEL_NAME,
            "hopMs": int(round(swift_f0.STEP_SEC * 1000)),
            "rangeHz": [swift_f0.FMIN_HZ, swift_f0.FMAX_HZ],
            "frames": res.frames,
            "voicedRanges": res.voiced_ranges,
            "voicedRatio": round(res.voiced_ratio, 3),
            "jumpDensity": round(res.jump_density, 3),
            "reliable": res.reliable,
            "note": res.note,
        }

    return _load_or_compute(db, row, "f0_swift", compute)


def get_formants(db: Session, row: AudioRow) -> dict:
    def compute() -> dict:
        res = analysis.extract_formants(audio_path(row))
        return {
            "algorithmVersion": analysis.ALGORITHM_VERSION,
            "frames": res.frames,
            "vowelSegments": res.vowel_segments,
        }

    return _load_or_compute(db, row, "formants", compute)


def get_formant_trajectory(db: Session, row: AudioRow) -> dict:
    """共振峰轨迹（GET /audio/{id}/formant-trajectory）：整条有声区间逐帧
    F1–F4（Praat Burg 主线，参考原型 trajectory_api.py），无声与离群帧为
    null；保留真实时间戳，时间归一化由前端做。缓存键含轨迹算法版本。"""
    from app.acoustics import trajectory

    def compute() -> dict:
        x = transcode.read_pcm_samples(audio_path(row))
        return {
            "algorithmVersion": trajectory.ALGORITHM_VERSION,
            "frames": trajectory.formant_trajectory(x, transcode.SAMPLE_RATE),
        }

    return _load_or_compute(db, row, f"formant_trajectory_{trajectory.ALGORITHM_VERSION}", compute)


def get_voice_quality(db: Session, row: AudioRow, *,
                      start_sec: float | None = None,
                      end_sec: float | None = None) -> dict:
    """发声质量五指标（POST /audio/{id}/voice-quality）：整段或指定区间测量。

    区间缺省整段；给定区间时缓存 kind 按区间哈希区分。共振峰口径为实测值
    （acoustics.formants 的 Burg F1–F3 与带宽在有声帧上的中位数，source=measured）。
    """
    import hashlib

    from app.acoustics import voice_quality

    interval = (start_sec is not None or end_sec is not None)
    kind = "voice_quality" if not interval else (
        "vq_" + hashlib.sha256(json.dumps(
            [round(start_sec or 0.0, 3), round(end_sec or -1.0, 3)],
            sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:12])

    def compute() -> dict:
        wav_path = audio_path(row)
        samples = transcode.read_pcm_samples(wav_path)

        # F0 轨迹（统一 f0_pipeline；无声帧 hz=NaN）
        f0res = analysis.extract_f0(wav_path)
        f0_times = np.asarray([fr["t"] for fr in f0res.frames], dtype=float)
        f0_hz = np.asarray([fr.get("hz", np.nan) for fr in f0res.frames], dtype=float)

        # 校正用共振峰：Burg F1–F3 与带宽在有声帧上的中位数（带宽须合理）
        fm = analysis.extract_formants(wav_path)
        region: list[dict] = []
        for fr in fm.frames:
            t = fr["t"]
            if start_sec is not None and t < start_sec:
                continue
            if end_sec is not None and t > end_sec:
                continue
            if "f1" in fr and "f2" in fr and "f3" in fr:
                region.append(fr)
        formants = voice_quality.VqFormants()
        if region:
            for key in ("f1", "b1", "f2", "b2", "f3", "b3"):
                values = [fr[key] for fr in region if key in fr]
                if key.startswith("b"):
                    values = [v for v in values if formant_core.bandwidth_plausible(np.asarray([v]))[0]]
                if values:
                    setattr(formants, key, float(np.median(values)))

        res = voice_quality.measure_voice_quality(
            samples.astype(float), transcode.SAMPLE_RATE,
            f0_times, f0_hz, formants, start_sec=start_sec, end_sec=end_sec)
        payload = res.to_dict()
        payload["algorithmVersion"] = analysis.ALGORITHM_VERSION
        payload["formants"]["source"] = "measured"
        payload["durationSec"] = round(samples.shape[0] / transcode.SAMPLE_RATE, 3)
        return payload

    return _load_or_compute(db, row, kind, compute)


def get_formants_png(db: Session, row: AudioRow) -> Path:
    if row.purpose != "recording":
        # 标定音频算完即删，不提供图片
        raise ApiError(404, "NOT_FOUND", "资源不存在")

    def compute() -> dict:
        data = get_formants(db, row)
        return {"path": str(_render_formants_png(row.id, data).relative_to(config.DATA_DIR))}

    payload = _load_or_compute(db, row, "formants_png", compute)
    return config.DATA_DIR / payload["path"]


def get_spectrogram_png(db: Session, row: AudioRow) -> Path:
    if row.purpose != "recording":
        raise ApiError(404, "NOT_FOUND", "资源不存在")

    def compute() -> dict:
        return {"path": str(_render_spectrogram_png(row.id, audio_path(row)).relative_to(config.DATA_DIR))}

    payload = _load_or_compute(db, row, "spectrogram_png", compute)
    return config.DATA_DIR / payload["path"]


# ---------------- 音高哼鸣（Sonification）----------------

def _hum_wav_path(key: str) -> Path:
    d = config.DATA_DIR / "hum"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{key}.wav"


def _curve_frames(curve: dict, side: str | None = None) -> list[dict]:
    """按原始时间拼接绘图帧；相邻音节共享的网格端点只保留一次。"""
    by_time: dict[float, dict] = {}
    for segment in curve.get("segments") or []:
        data = segment.get(side) if side else segment
        if not isinstance(data, dict):
            continue
        for frame in data.get("frames") or []:
            t = float(frame["t"])
            previous = by_time.get(t)
            if previous is None or frame.get("hz") is not None:
                by_time[t] = frame
    return [by_time[t] for t in sorted(by_time)]


def _synthesize_hum(db: Session, row, frames: list[dict], duration: float,
                    remap: tuple[float, float] | None) -> Path:
    from app.acoustics import f0_pipeline

    if not any(frame.get("hz") is not None for frame in frames):
        raise ApiError(422, "VALIDATION_ERROR", "本次曲线没有可试听的音高段")
    fingerprint = json.dumps([frames, duration, remap], sort_keys=True, separators=(",", ":"))
    kind = "hum_" + hashlib.sha256(fingerprint.encode()).hexdigest()[:12]

    def compute() -> dict:
        pcm = f0_pipeline.sonify_frames(frames, remap_range=remap, duration=duration)
        path = _hum_wav_path(f"{row.id}_{kind}")
        path.write_bytes(pcm)
        return {"path": str(path.relative_to(config.DATA_DIR))}

    payload = _load_or_compute(db, row, kind, compute)
    return config.DATA_DIR / payload["path"]


def get_f0_hum(db: Session, row: AudioRow,
               remap: tuple[float, float] | None = None, *,
               recording_id: str | None = None, side: str = "user") -> Path:
    """复用本次评测快照中的绘图帧和五度值，按原始时间合成。"""
    from app.content.models import MediaAssetRow
    from app.detection.models import RecordingRow

    query = (db.query(RecordingRow)
             .filter(RecordingRow.audio_id == row.id, RecordingRow.user_id == row.user_id,
                     RecordingRow.deleted_at.is_(None),
                     RecordingRow.result_payload.is_not(None)))
    if recording_id:
        query = query.filter(RecordingRow.id == recording_id)
    found = query.order_by(RecordingRow.created_at.desc()).first()
    if found is None:
        raise ApiError(404, "NOT_FOUND", "评测曲线不存在")
    curve = JSONText.load(found.result_payload, {}).get("curve") or {}
    duration = row.duration_sec
    if side == "reference":
        asset = db.get(MediaAssetRow, curve.get("sampleMediaId")) if curve.get("sampleMediaId") else None
        frames = _curve_frames(curve, side)
        duration = asset.duration_sec if asset and asset.duration_sec else max(
            (segment.get("reference", {}).get("t1", 0) for segment in curve.get("segments", [])
             if isinstance(segment.get("reference"), dict)), default=0)
    else:
        frames = _curve_frames(curve, side)
    return _synthesize_hum(db, row, frames, duration, remap)


def get_media_f0_hum(db: Session, media_id: str,
                     remap: tuple[float, float] | None = None) -> Path | None:
    """标准示范试听复用内容中按参考发音人固定音域计算的标准曲线。"""
    from app.content.models import LevelRow, MediaAssetRow
    from app.content.usecases import compute_standard_curve

    asset = db.get(MediaAssetRow, media_id)
    if asset is None or asset.deleted_at is not None:
        return None
    for level in db.query(LevelRow).order_by(LevelRow.id).all():
        content = JSONText.load(level.content, {})
        if (content.get("detection") or {}).get("sampleMediaId") != media_id:
            continue
        curve = content.get("standardCurve") or {}
        if curve.get("sampleMediaId") != media_id or not _curve_frames(curve):
            curve = compute_standard_curve(db, content) or {}
        frames = _curve_frames(curve)
        if frames:
            duration = asset.duration_sec or max((s.get("t1", 0) for s in curve.get("segments", [])), default=0)
            return _synthesize_hum(db, asset, frames, duration, remap)
    return None


def _matplotlib_png():
    """Agg 后端 + CJK 字体回退链（默认 DejaVu Sans 无中文字形，标题会变方框）。"""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["font.sans-serif"] = [
        "Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "WenQuanYi Micro Hei", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    return plt


def _render_formants_png(audio_id: str, formants: dict) -> Path:
    """F2(反向 x)–F1(y) 元音散点图。"""
    plt = _matplotlib_png()

    xs, ys = [], []
    for fr in formants.get("frames", []):
        if "f1" in fr and "f2" in fr:
            xs.append(fr["f2"])
            ys.append(fr["f1"])
    fig, ax = plt.subplots(figsize=(5, 4), dpi=110)
    if xs:
        ax.scatter(xs, ys, s=8, alpha=0.35, c="#3b82f6")
    ax.set_xlim(3200, 400)
    ax.set_ylim(1200, 0)
    ax.set_xlabel("F2 (Hz)")
    ax.set_ylabel("F1 (Hz)")
    ax.set_title("共振峰分布")
    out_dir = config.PRIVATE_DIR / "features"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{audio_id}_formants.png"
    fig.savefig(out)
    plt.close(fig)
    return out


def _render_spectrogram_png(audio_id: str, wav_path: Path) -> Path:
    """Praat Spectrogram 热力图（时间 × 频率，Praat 式 50dB 动态范围）。"""
    plt = _matplotlib_png()

    sg = analysis.compute_spectrogram(wav_path)
    vmax = float(sg.values_db.max()) if sg.values_db.size else 0.0
    fig, ax = plt.subplots(figsize=(6, 3), dpi=110)
    im = ax.imshow(sg.values_db, origin="lower", aspect="auto", cmap="inferno",
                   extent=[sg.tmin, sg.tmax, 0.0, sg.fmax],
                   vmin=vmax - analysis.SPECTRO_DYNAMIC_RANGE_DB, vmax=vmax)
    fig.colorbar(im, ax=ax, label="dB")
    ax.set_xlabel("时间 (s)")
    ax.set_ylabel("频率 (Hz)")
    ax.set_title("频谱图")
    out_dir = config.PRIVATE_DIR / "features"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{audio_id}_spectrogram.png"
    fig.savefig(out)
    plt.close(fig)
    return out
