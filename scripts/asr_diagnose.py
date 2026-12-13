"""ASR 声学诊断最小可运行脚本（第 13 周交付，AC05 专属模型侧）。

对一条 WAV 运行 Whisper 中文识别，输出音素级 JSON：
每个汉字的音节分解为声母 / 韵母 / 声调，附带时间戳与识别置信度；
给定期望拼音标注（默认从文件名词干提取，如 a1_FV1.wav → a1）时，
逐音素部位给出 pass / fail 结论。

第 15 周补声学诊断缺口：--f0-tone 开启 F0 定调兜底（Praat "To Pitch
(filtered ac)" 提取基频轨迹，按走势分类四声），修复两类缺口：
  1) 识别侧声调误判（如 zha1 被识别为"炸"二声/四声）；
  2) 多音字定不了调（tone=null → verdict unknown）。
识别无输出的孤立短音节在给定单音节期望时补一条仅 F0 定调的记录
（声母/韵母记 unknown，声调以 F0 为准）。

用法：
    python scripts/asr_diagnose.py <wav路径> [--expected a1] [--model small]
        [--f0-tone] [--out result.json]

示例：
    python scripts/asr_diagnose.py D:/corpus_merged/FV1/a1_FV1.wav
    python scripts/asr_diagnose.py D:/corpus_merged/MV1/ma1_MV1.wav --expected ma1 --f0-tone

依赖：openai-whisper、pypinyin（pip install openai-whisper pypinyin）；
--f0-tone 另需 parselmouth（Praat 6.2+ 开发版，仓库后端同款依赖）。
首次运行会下载 Whisper 模型权重（small 约 490 MB，缓存在 ~/.cache/whisper）。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

_ANNOTATED_PINYIN = re.compile(r"[a-züv:]+[0-9]", re.IGNORECASE)
_HANZI = re.compile(r"[\u4e00-\u9fff]")
_FILENAME_STEM = re.compile(r"^([a-züv:]+[0-9]+)", re.IGNORECASE)

_INITIALS = ("zh", "ch", "sh", "b", "p", "m", "f", "d", "t", "n", "l",
             "g", "k", "h", "j", "q", "x", "r", "z", "c", "s", "y", "w")


def split_pinyin(plain: str) -> tuple[str, str]:
    """无声调拼音 → (声母, 韵母)；无声母时声母为空串。口径同 backend/app/pinyin_utils.py。"""
    p = plain.lower().replace("u:", "ü").replace("v", "ü")
    for ini in _INITIALS:
        if p.startswith(ini) and len(p) > len(ini):
            return ini, p[len(ini):]
    return "", p


def parse_annotated(pinyin: str, allow_no_tone: bool = False) -> dict:
    """带调拼音（如 a1、nü3）→ {pinyin, plain, initial, final, tone}。

    allow_no_tone 为 True 时允许无声调形式（tone 为 None），用于识别侧；
    期望标注必须带调号（与仓库 pinyin_utils 口径一致）。
    """
    if not _ANNOTATED_PINYIN.fullmatch(pinyin):
        if allow_no_tone and re.fullmatch(r"[a-züv:]+", pinyin, re.IGNORECASE):
            plain = pinyin.lower().replace("u:", "ü").replace("v", "ü")
            initial, final = split_pinyin(plain)
            return {"pinyin": pinyin, "plain": plain, "initial": initial,
                    "final": final, "tone": None}
        raise ValueError(f"期望拼音标注格式非法：{pinyin!r}（应为无声调拼音+1位调号，如 a1）")
    p = pinyin.lower()
    tone = int(p[-1])
    plain = p[:-1]
    initial, final = split_pinyin(plain)
    return {"pinyin": p, "plain": plain, "initial": initial, "final": final, "tone": tone}


def _resolve_tone(char: str, plain: str) -> int | None:
    """多音字识别侧定调：异读唯一时取其调号，多调歧义返回 None。"""
    from pypinyin import Style, pinyin

    candidates = pinyin(char, style=Style.TONE3, heteronym=True)[0]
    digits = {int(c[-1]) for c in candidates
              if re.fullmatch(r"[a-züv:]+[0-9]", c, re.IGNORECASE)
              and c[:-1].lower().replace("u:", "ü").replace("v", "ü") == plain}
    return digits.pop() if len(digits) == 1 else None


def expected_from_filename(path: Path) -> str | None:
    match = _FILENAME_STEM.match(path.name)
    return match.group(1) if match else None


def _ensure_ffmpeg() -> None:
    """Whisper 依赖名为 ffmpeg 的可执行文件；PATH 没有时使用 imageio-ffmpeg
    自带二进制（复制为 ffmpeg.exe 缓存到用户目录，仅首次执行时复制）。"""
    import os
    import shutil

    if shutil.which("ffmpeg"):
        return
    try:
        import imageio_ffmpeg
    except ImportError:
        raise RuntimeError(
            "未找到 ffmpeg 可执行文件。请安装 ffmpeg 并加入 PATH，"
            "或 pip install imageio-ffmpeg（脚本会自动使用其自带二进制）。"
        ) from None

    cache_dir = Path.home() / ".cache" / "asr-diagnose"
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    src = Path(imageio_ffmpeg.get_ffmpeg_exe())
    if not target.exists() or target.stat().st_size != src.stat().st_size:
        shutil.copyfile(src, target)
    os.environ["PATH"] = str(cache_dir) + os.pathsep + os.environ.get("PATH", "")


def _hanzi_positions(text: str) -> list[int]:
    return [i for i, ch in enumerate(text) if _HANZI.match(ch)]


def transcribe(model, wav: Path):
    # temperature=0 贪心解码保证结果可复现（AC05 对比口径）；
    # condition_on_previous_text=False 缓解短音频幻觉（whisper 对孤立音节易幻觉）。
    return model.transcribe(str(wav), fp16=False, language="zh", word_timestamps=True,
                            temperature=0.0, condition_on_previous_text=False)


def build_syllables(result: dict, pinyins: dict) -> list[dict]:
    """按词时间戳把拼音分配到音节，词内按字数均分时间区间。"""
    syllables: list[dict] = []
    for seg in result.get("segments", []):
        text = seg["text"]
        py = pinyins[seg["id"]]
        char_pairs = [(ch, py[i]) for i, ch in enumerate(text) if _HANZI.match(ch)]
        words = seg.get("words") or []
        if not words:
            start, end = seg["start"], seg["end"]
            n = len(char_pairs)
            for k, (ch, p) in enumerate(char_pairs):
                syllables.append(_make_syllable(ch, p, start + (end - start) * k / n,
                                                 start + (end - start) * (k + 1) / n))
            continue
        word_char_counts = [len([c for c in w["word"] if _HANZI.match(c)]) for w in words]
        # 校验词内汉字数与拼音数一致，不一致时退化为按段均分
        if sum(word_char_counts) != len(char_pairs):
            start, end = seg["start"], seg["end"]
            n = len(char_pairs)
            for k, (ch, p) in enumerate(char_pairs):
                syllables.append(_make_syllable(ch, p, start + (end - start) * k / n,
                                                 start + (end - start) * (k + 1) / n))
            continue
        offset = 0
        for w, count in zip(words, word_char_counts):
            start, end = w["start"], w["end"]
            prob = w.get("probability")
            for k in range(count):
                ch, p = char_pairs[offset + k]
                syllables.append(_make_syllable(
                    ch, p, start + (end - start) * k / count,
                    start + (end - start) * (k + 1) / count, prob))
            offset += count
    return syllables


def _make_syllable(ch: str, pinyin: str, start: float, end: float,
                   confidence: float | None = None) -> dict:
    parsed = parse_annotated(pinyin, allow_no_tone=True)
    tone = parsed["tone"]
    if tone is None:
        tone = _resolve_tone(ch, parsed["plain"])
    full_pinyin = (parsed["pinyin"] if parsed["tone"] is not None
                   else parsed["plain"] + (str(tone) if tone is not None else ""))
    return {
        "text": ch,
        "pinyin": full_pinyin,
        "initial": parsed["initial"],
        "final": parsed["final"],
        "tone": tone,
        "startSec": round(start, 3),
        "endSec": round(end, 3),
        "confidence": round(confidence, 4) if confidence is not None else None,
    }


def compare(syllable: dict, expected: dict | None) -> dict:
    """与期望标注逐部位对比；无期望或识别侧无调号时记 unknown。"""
    if expected is None:
        return {"initial": "unknown", "final": "unknown", "tone": "unknown"}
    return {
        "initial": "pass" if syllable["initial"] == expected["initial"] else "fail",
        "final": "pass" if syllable["final"] == expected["final"] else "fail",
        "tone": ("pass" if syllable["tone"] == expected["tone"] else "fail")
                if syllable["tone"] is not None else "unknown",
    }


# ---------------- F0 定调兜底（第 15 周补声学诊断缺口） ----------------

_RISE_SLOPE = 0.20    # 相对斜率（斜率/均值，每秒）> 此值判二声
_FALL_SLOPE = -0.20   # 相对斜率 < 此值判四声
_DIP_RATIO = 0.10     # 中部谷底低于两端均值 10% 判三声
_EDGE_TRIM = 0.20     # 拟合前裁掉首尾各 20% 有声帧（声母起始与韵尾的微韵律干扰）


def f0_tone(wav: Path, start_sec: float | None = None,
            end_sec: float | None = None) -> dict | None:
    """Praat "To Pitch (filtered ac)" 提取基频轨迹并分类四声。

    分类口径（单音节孤立录音）：对有声帧做线性拟合，
    相对斜率 > +0.15/s 判二声（升）、< −0.15/s 判四声（降），
    中部谷底明显下凹判三声，其余平直判一声。参数与
    backend/app/acoustics/f0_pipeline.py 的提取口径一致。
    返回 None 表示有声帧不足、无法定调。
    """
    import numpy as np
    import parselmouth
    from parselmouth.praat import call

    try:
        snd = parselmouth.Sound(str(wav))
    except Exception:
        return None
    pitch = call(snd, "To Pitch (filtered ac)",
                 0.010, 50.0, 800.0, 15, False, 0.03, 0.09, 0.50,
                 0.055, 0.35, 0.14)
    times = np.asarray(pitch.xs(), dtype=float)
    freqs = np.asarray(pitch.selected_array["frequency"], dtype=float)
    voiced = freqs > 0.0
    if start_sec is not None:
        voiced &= times >= start_sec
    if end_sec is not None:
        voiced &= times <= end_sec
    if voiced.sum() < 5:
        return None
    t, f = times[voiced], freqs[voiced]
    # 裁掉首尾边缘帧（声母起始抬升与韵尾衰减属微韵律，不参与走势判断）
    n = len(f)
    lo, hi = int(n * _EDGE_TRIM), int(n * (1 - _EDGE_TRIM))
    if hi - lo >= 5:
        t, f = t[lo:hi], f[lo:hi]
    slope, intercept = np.polyfit(t, f, 1)   # Hz/s
    mean = float(np.mean(f))
    rel_slope = slope / mean if mean else 0.0
    if rel_slope > _RISE_SLOPE:
        tone = 2
    elif rel_slope < _FALL_SLOPE:
        tone = 4
    else:
        m = len(f)
        mid = f[max(0, m // 3):max(1, 2 * m // 3)]
        edge_mean = (float(np.mean(f[: m // 3])) + float(np.mean(f[2 * m // 3: m]))) / 2
        tone = 3 if edge_mean > 0 and float(np.min(mid)) < edge_mean * (1 - _DIP_RATIO) else 1
    return {"tone": tone, "method": "f0-filtered-ac", "nFrames": int(voiced.sum()),
            "meanHz": round(mean, 1), "slopeHzPerSec": round(float(slope), 2)}


def _apply_f0_tones(syllables: list[dict], expected: dict | None,
                    wav: Path, duration: float) -> dict | None:
    """F0 定调兜底：逐音节以 F0 走势覆写声调（保留 whisper 原值），
    识别无输出且期望为单音节时补一条仅 F0 定调的记录。返回 F0 测量信息。"""
    info = f0_tone(wav)
    tone = info["tone"] if info else None
    for syl in syllables:
        if tone is None:
            continue
        syl["toneWhisper"] = syl["tone"]
        syl["tone"] = tone
        syl["toneSource"] = "f0"
        plain = syl["pinyin"][:-1] if syl["toneWhisper"] is not None else syl["pinyin"]
        syl["pinyin"] = plain + str(tone)
        syl["verdict"] = compare(syl, expected)
    if not syllables and expected is not None and info is not None:
        syl = {
            "text": None,
            "pinyin": expected["pinyin"],
            "initial": expected["initial"],
            "final": expected["final"],
            "tone": info["tone"],
            "toneWhisper": None,
            "toneSource": "f0",
            "startSec": 0.0,
            "endSec": round(duration, 3),
            "confidence": None,
            "verdict": {"initial": "unknown", "final": "unknown",
                        "tone": "pass" if info["tone"] == expected["tone"] else "fail"},
        }
        syllables.append(syl)
    return info


def diagnose(wav: Path, expected_pinyin: str | None, model_name: str,
             use_f0_tone: bool = False) -> dict:
    _ensure_ffmpeg()
    import whisper
    from pypinyin import Style, lazy_pinyin

    if not wav.is_file():
        raise FileNotFoundError(f"音频文件不存在：{wav}")

    model = whisper.load_model(model_name)
    result = transcribe(model, wav)

    # 逐段取拼音（与汉字逐字符对齐），先于时间戳分配
    pinyins: dict[int, list[str]] = {}
    for seg in result.get("segments", []):
        raw = lazy_pinyin(seg["text"], style=Style.TONE3)
        pinyins[seg["id"]] = [p for p in raw if p]

    expected = parse_annotated(expected_pinyin) if expected_pinyin else None
    syllables = build_syllables(result, pinyins)
    for syl in syllables:
        syl["verdict"] = compare(syl, expected)

    duration = max((s.get("end") or 0.0 for s in result.get("segments", [])),
                   default=0.0)

    f0_info = None
    if use_f0_tone:
        f0_info = _apply_f0_tones(syllables, expected, wav, duration)

    diagnosis = {
        "partPassRates": None,
        "matched": None,
        "mismatched": None,
    }
    if expected is not None:
        mismatched = [s for s in syllables
                      if s["verdict"] != {"initial": "pass", "final": "pass", "tone": "pass"}]
        diagnosis["mismatched"] = [
            {"text": s["text"], "pinyin": s["pinyin"], "verdict": s["verdict"]}
            for s in mismatched
        ]
        diagnosis["matched"] = all(s["verdict"] == {"initial": "pass", "final": "pass", "tone": "pass"}
                                   for s in syllables) and bool(syllables)

    report = {
        "tool": "asr_diagnose",
        "formatVersion": "1.0",
        "model": {"name": f"whisper-{model_name}", "device": "cpu", "fp16": False},
        "audio": {
            "path": str(wav),
            "language": "zh",
            "durationSec": round(duration, 3),
        },
        "expected": expected,
        "recognized": {"text": result.get("text", "").strip(), "syllables": syllables},
        "diagnosis": diagnosis,
    }
    if f0_info is not None:
        report["f0Tone"] = f0_info
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ASR 声学诊断：WAV → 音素级 JSON")
    parser.add_argument("wav", type=Path, help="WAV 文件路径")
    parser.add_argument("--expected", help="期望拼音标注（如 a1、nü3），默认从文件名词干提取")
    parser.add_argument("--model", default="small", help="Whisper 模型名，默认 small")
    parser.add_argument("--out", type=Path, help="输出 JSON 文件路径，默认打印到标准输出")
    parser.add_argument("--f0-tone", action="store_true",
                        help="F0 定调兜底：以基频轨迹走势覆写声调（补识别侧声调误判/定不了调）")
    args = parser.parse_args(argv)

    expected = args.expected or expected_from_filename(args.wav)
    report = diagnose(args.wav, expected, args.model, use_f0_tone=args.f0_tone)
    text = json.dumps(report, ensure_ascii=False, indent=2)

    if args.out:
        args.out.write_text(text, encoding="utf-8")
        print(f"已写入 {args.out}", file=sys.stderr)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
