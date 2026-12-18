"""把统一时间轴上的声学测量绘制为六类复合图。"""
from __future__ import annotations

from io import BytesIO
from threading import RLock

import numpy as np
from matplotlib.patches import Ellipse

from app.acoustics.imagery.common import setup_matplotlib, vowel_nucleus_type
from app.acoustics.f0_pipeline import hz_to_degree
from app.acoustics.vowel_stats import hz_to_bark
from .measure import Analysis, SR

_LOCK = RLock()
FORMANT_COLORS = ("#0066cc", "#cc0000", "#008844")
CREAKY_COLOR = "#c58c9d"
# 显示层缺口桥接（嘎裂断线）：与分析侧救援窗/能量门限同口径——
# f0_pipeline Step 2 的 RESCUE_INTERNAL_MAX_FRAMES × HOP_SEC（0.12s）与 RESCUE_PEAK_DROP_DB（22dB），
# 绑定断言见 test_pronunciation_figures.py，改一处须同步另一处
BRIDGE_WINDOW_SEC = 0.12
BRIDGE_PEAK_DROP_DB = 22.0
NAMES = {
    "overview": "P01_overview_prosody.png",
    "tone_vowel": "P02_tone_vowel_norm.png",
    "plosive": "P03_plosive_affricate.png",
    "sibilant": "P04_sibilant_spectrum.png",
    "nasal": "P05_nasal_dynamics.png",
    "approximant": "P06_approximant_transition.png",
}


def available_kinds(a: Analysis) -> list[str]:
    classes = {s["initial_class"] for s in a.syllables}
    kinds = ["overview", "tone_vowel"]
    if classes & {"stop", "affricate"}:
        kinds.append("plosive")
    if classes & {"fricative", "affricate"}:
        kinds.append("sibilant")
    if "nasal" in classes or any(s["nasal_coda"] for s in a.syllables):
        kinds.append("nasal")
    if classes & {"lateral", "approximant"}:
        kinds.append("approximant")
    return kinds


def select_kinds(a: Analysis, goal: str = "general", limit: int = 4) -> list[str]:
    available = available_kinds(a)
    priorities = {
        "general": ["overview", "tone_vowel", "plosive", "sibilant", "nasal", "approximant"],
        "tone": ["overview", "tone_vowel"],
        "vowel": ["overview", "tone_vowel", "nasal"],
        "initial": ["overview", "plosive", "sibilant", "nasal", "approximant"],
        "nasal": ["overview", "nasal", "tone_vowel"],
    }
    return [k for k in priorities.get(goal, priorities["general"]) if k in available][:limit]


def target_kinds(a: Analysis, target_sound: str | None, layer: str = "general") -> list[str]:
    """按关卡目标声音类型选择图像类别（产品管线用，无 4 张上限）。

    总览常驻；目标声母按发音方式映射类别图（塞擦音同时出 P03 与 P04），
    鼻音声母或鼻韵尾目标出鼻音图，韵母/声调/元音目标出声调元音归一图；
    整音（syllable）练习覆盖全部声音类型，发全部适用图。
    命令行 --goal 仍走 select_kinds。
    """
    from app.acoustics.imagery.common import initial_class, nasal_coda

    available = available_kinds(a)
    picked = ["overview"]
    cls = initial_class(target_sound) if target_sound else "zero"

    def take(kind: str) -> None:
        if kind in available and kind not in picked:
            picked.append(kind)

    if layer in ("tone", "vowel", "final") or cls in ("zero", "unknown"):
        take("tone_vowel")
    if layer == "nasal" or cls == "nasal" or nasal_coda(target_sound or ""):
        take("nasal")
    if cls == "stop":
        take("plosive")
    if cls == "affricate":
        take("plosive")
        take("sibilant")
    if cls == "fricative":
        take("sibilant")
    if cls in ("lateral", "approximant"):
        take("approximant")
    if layer == "syllable":
        return available
    return picked


def _spec(ax, a, origin, end, top=5000, *, kind="broad", start=None, scale=1):
    start = origin if start is None else start
    t, f, db = a.spectrogram if kind == "broad" else a.narrow_spectrogram
    frequency = f <= min(top, a.bandwidth_hz)
    time = (t >= start) & (t <= end)
    ax.pcolormesh((t[time]-origin)*scale, f[frequency]/1000, db[np.ix_(frequency, time)],
                  cmap="Greys", vmin=-50, vmax=0, shading="nearest", rasterized=True)
    ax.set(xlim=((start-origin)*scale, (end-origin)*scale),
           ylim=(0, min(top, a.bandwidth_hz)/1000),
           ylabel=("宽带" if kind == "broad" else "窄带") + "频率 (kHz)")


def _formants(ax, a, t0, t1, origin, count=3):
    mask = (a.formant_t >= t0) & (a.formant_t <= t1)
    for k in range(count):
        x = a.formant_t[mask]-origin
        y = a.formants[k, mask]/1000
        ax.plot(x, y, color=FORMANT_COLORS[k], lw=2.2)
        valid = np.flatnonzero(np.isfinite(y))
        if len(valid):
            ax.annotate(f"F{k+1}", (x[valid[-1]], y[valid[-1]]), xytext=(4, 0),
                        textcoords="offset points", color=FORMANT_COLORS[k], weight="bold")


def _hz_text(values) -> str:
    """一组 Hz 数值的显示文本；缺失值显示为破折号。"""
    return "  ".join("—" if v is None else f"{v:.0f}" for v in values)


def _bridge_runs(frames, value_key):
    """嘎裂断线的显示层桥接（分析数据不动，只影响绘图）。

    绘图帧里被清洗为 None 的缺口，若时长 ≤ BRIDGE_WINDOW_SEC 且缺口帧强度
    均未跌出有效帧峰值 − BRIDGE_PEAK_DROP_DB（「有声测不出周期」，而非
    静音/清音），按两侧锚点连线补点。返回 (桥接段, 未桥接缺口)：
    桥接段为 [(t, v), …]（含两端锚点、以点线叠加）；未桥接缺口为 (t0, t1)
    （两侧锚点时间，供画「声音粗糙/偏弱」标注带）。
    """
    peak = max((fr["intensityDb"] for fr in frames
                if fr.get(value_key) is not None and fr.get("intensityDb") is not None),
               default=None)
    bridged, bands = [], []
    n = len(frames)
    i = 0
    while i < n:
        if frames[i].get(value_key) is not None:
            i += 1
            continue
        j = i
        while j < n and frames[j].get(value_key) is None:
            j += 1
        left, right = (frames[i - 1] if i > 0 else None), (frames[j] if j < n else None)
        if left is not None and right is not None:
            voiced = peak is not None and all(
                fr.get("intensityDb") is not None
                and peak - fr["intensityDb"] <= BRIDGE_PEAK_DROP_DB
                for fr in frames[i:j])
            if voiced and right["t"] - left["t"] <= BRIDGE_WINDOW_SEC:
                pts = [(left["t"], left[value_key])]
                steps = j - i + 1
                for k in range(1, steps):
                    w = k / steps
                    pts.append((left["t"] + (right["t"] - left["t"]) * w,
                                left[value_key] + (right[value_key] - left[value_key]) * w))
                pts.append((right["t"], right[value_key]))
                bridged.append(pts)
            else:
                bands.append((left["t"], right["t"]))
        i = j
    return bridged, bands


def _event_lines(ax, s, origin):
    c = s["consonant"] or {}
    nasal = s["nasal_coda"] or {}
    events = ((c.get("release_s"), "除阻", "#a35b00"),
              (c.get("frication_end_s"), "摩擦结束", "#865f9c"),
              (c.get("voicing_onset_s"), "浊音起点", "#12805a"),
              (nasal.get("murmur_t0"), "鼻音起点", "#7856a9"))
    for time, label, color in events:
        if time is not None:
            ax.axvline(time-origin, color=color, lw=1.4, ls="--")
    return [(time-origin, label, color) for time, label, color in events if time is not None]


def _phases(ax, s, origin, end):
    timeline = s["timeline"]
    c = s["consonant"] or {}
    start = timeline["syllable_start_s"]
    release = c.get("release_s")
    friction = c.get("frication_end_s")
    voice = c.get("voicing_onset_s") or timeline["vowel_start_s"]
    nasal = timeline["nasal_start_s"]
    spans = []
    if release and release > start:
        spans.append((start, release, "闭塞", "#8b9aa4"))
    if release and friction and friction > release:
        spans.append((release, friction, "摩擦", "#dfbb74"))
    if friction and voice > friction:
        spans.append((friction, voice, "送气", "#d7b8dc"))
    elif release and voice > release and not friction:
        spans.append((release, voice, "起声间隔", "#f0c789"))
    if nasal:
        spans.extend(((voice, nasal, "元音", "#b7d8d0"), (nasal, end, "鼻尾", "#c6b3d8")))
    elif voice < end:
        spans.append((voice, end, "元音", "#b7d8d0"))
    for left, right, label, color in spans:
        if right <= left:
            continue
        ax.axvspan(left-origin, right-origin, ymin=.94, ymax=1, color=color, alpha=.75)
        if right-left >= .045:
            ax.text((left+right)/2-origin, .97, label, ha="center", va="center",
                    transform=ax.get_xaxis_transform(), fontsize=10)


def _overview(fig, a):
    axes = fig.subplots(4, 1, sharex=True, gridspec_kw={"height_ratios": [1, 1.7, 1.4, 1.1]})
    ax_wave, ax_spec, ax_narrow, ax_tone = axes
    origin, end = a.speech_t0, a.speech_t1
    t = np.arange(len(a.rec.x))/SR
    mask = (t >= origin) & (t <= end)
    ax_wave.plot(t[mask]-origin, a.rec.x[mask], color="#303940", lw=.7)
    ax_wave.set_ylabel("振幅")
    level_ax = ax_wave.twinx()
    level_ax.plot(a.level_t-origin, a.level_db, color="#cc6743", lw=1.5, alpha=.8)
    level_ax.set(ylabel="相对强度 (dB)", ylim=(-60, 12), xlim=(0, end-origin))
    _spec(ax_spec, a, origin, end)
    _spec(ax_narrow, a, origin, end, kind="narrow")
    for s in a.syllables:
        syl = a.aln.syllables[s["index"]]
        for phone in (s["initial"], s["final"]):
            if phone:
                ax_wave.text((phone["t0"]+phone["t1"])/2-origin, 1.09,
                             f'{phone["label"]} [{phone["ipa"]}] {phone["duration_ms"]:.0f} ms',
                             ha="center", transform=ax_wave.get_xaxis_transform(), fontsize=10)
                ax_spec.axvline(phone["t0"]-origin, color="#ac5b82", ls=":", lw=1.2)
                ax_narrow.axvline(phone["t0"]-origin, color="#ac5b82", ls=":", lw=1.2)
        ax_spec.axvline(s["final"]["t1"]-origin, color="#ac5b82", ls=":", lw=1.2)
        ax_narrow.axvline(s["final"]["t1"]-origin, color="#ac5b82", ls=":", lw=1.2)
        ax_wave.text((syl.t0+syl.t1)/2-origin, 1.24, f'{s["text"]} {s["symbol"]}',
                     ha="center", transform=ax_wave.get_xaxis_transform(), fontsize=11, weight="bold")
        _phases(ax_spec, s, origin, s["voicing_end_s"])
        _phases(ax_narrow, s, origin, s["voicing_end_s"])
        _event_lines(ax_spec, s, origin)
        _event_lines(ax_narrow, s, origin)
        v = s["vowel"]
        _formants(ax_spec, a, v["t0"], v["t1"], origin)
        frames = s["_tone_frames"]
        x = np.asarray([fr["t"]-origin for fr in frames])
        y = np.asarray([fr["degree"] if fr["degree"] is not None else np.nan for fr in frames])
        ax_tone.plot(x, y, color="#bb2026", lw=2)
        bridged, gap_bands = _bridge_runs(frames, "degree")
        for pts in bridged:
            bx = [p[0]-origin for p in pts]
            by = [p[1] for p in pts]
            ax_tone.plot(bx, by, color="#bb2026", lw=2, ls=":", alpha=.8)
        for left, right in gap_bands:
            ax_tone.axvspan(left-origin, right-origin, color=CREAKY_COLOR, alpha=.13)
        for left, right in s["timeline"]["creaky_intervals_s"]:
            ax_spec.axvspan(left-origin, right-origin, color=CREAKY_COLOR, alpha=.13)
            ax_narrow.axvspan(left-origin, right-origin, color=CREAKY_COLOR, alpha=.13)
    ax_tone.set(ylabel="五度值", xlabel="相对语音起点 (s)", ylim=(.5, 5.5), yticks=[1, 2, 3, 4, 5])
    lo, hi = a.f0_range
    other = ax_tone.secondary_yaxis("right", functions=(lambda degree: np.exp(np.log(lo)+(np.asarray(degree)-1)/4*np.log(hi/lo)),
                                                       lambda hz: hz_to_degree(hz, lo, hi)))
    other.set_ylabel("基频 (Hz)")
    ax_tone.set_xlim(0, end-origin)


def _tone_vowel(fig, a, reference=None):
    axes = fig.subplots(len(a.syllables), 2, squeeze=False)
    space = a.rec.vowel_norm or {}
    anchors = [(key, space.get(key)) for key in ("i", "a", "u")]
    for row, s in enumerate(a.syllables):
        tone_ax, vowel_ax = axes[row]
        tone = s["tone"]
        positions = np.linspace(0, 100, 21)
        tone_ax.plot(positions, np.asarray(tone["contour_degree"], float), color="#bb2026", lw=2.4)
        # 比较序列的内部缺口（嘎裂/弱周期）：≤2 个连续 None 的短缺口按锚点连线，点线补全
        contour = list(tone["contour_degree"])
        k = 0
        while k < len(contour):
            if contour[k] is not None:
                k += 1
                continue
            m = k
            while m < len(contour) and contour[m] is None:
                m += 1
            if 0 < k and m < len(contour) and m - k <= 2:
                steps = m - k + 1
                seg_x = [positions[k - 1] + (positions[m] - positions[k - 1]) * q / steps
                         for q in range(1, steps)]
                seg_y = [contour[k - 1] + (contour[m] - contour[k - 1]) * q / steps
                         for q in range(1, steps)]
                tone_ax.plot(seg_x, seg_y, color="#bb2026", lw=2.4, ls=":", alpha=.8)
            k = m
        if reference:
            rs = reference.syllables[row]["tone"]
            tone_ax.plot(positions, np.asarray(rs["contour_degree"], float), color="#718095", ls="--", lw=2)
        tone_ax.set(xlim=(0, 100), ylim=(.5, 5.5), yticks=[1, 2, 3, 4, 5],
                    xlabel="音节区间 (%)", ylabel="五度值",
                    title=f'{s["symbol"]} · 调值 {tone["chao"] or ""}')
        tone_ax.text(.03, .04, f'音域 {a.f0_range[0]:.0f}–{a.f0_range[1]:.0f} Hz',
                     transform=tone_ax.transAxes, fontsize=11)
        xy = [(float(hz_to_bark(p["f2Median"]) - hz_to_bark(p["f1Median"])),
               float(hz_to_bark(p["f1Median"])))
              for _, p in anchors if p and "f2Median" in p and "f1Median" in p]
        if len(xy) == 3:
            polygon = np.asarray(xy + [xy[0]])
            vowel_ax.plot(polygon[:, 0], polygon[:, 1], color="#9299a0", ls="--", lw=1.5)
            for (name, _), (x, y) in zip(anchors, xy):
                vowel_ax.annotate(name, (x, y), xytext=(4, 4), textcoords="offset points", color="#59636b")
        vowel = s["vowel"]
        nucleus_type = vowel_nucleus_type(s["final"]["label"])
        if nucleus_type == "monophthong":
            x, y = vowel["steady_bark"]
            if x is not None and y is not None:
                spread_x, spread_y = vowel["steady_iqr_bark"]
                if spread_x is not None and spread_y is not None:
                    vowel_ax.add_patch(Ellipse((x, y), width=spread_x, height=spread_y,
                                               facecolor="#bb2026", edgecolor="none", alpha=.18))
                vowel_ax.plot(x, y, "o", color="#bb2026", ms=9)
        else:
            x = np.asarray(vowel["F2_minus_F1_bark"], float)
            y = np.asarray(vowel["F1_bark"], float)
            x[[0, -1]] = np.nan; y[[0, -1]] = np.nan
            vowel_ax.plot(x, y, color="#bb2026", lw=2.4)
            valid = np.flatnonzero(np.isfinite(x) & np.isfinite(y))
            if len(valid):
                vowel_ax.plot(x[valid[0]], y[valid[0]], "o", color="#bb2026", ms=7)
            if nucleus_type == "triphthong" and len(valid) > 2:
                middle = valid[np.argmin(np.abs(valid - 5))]
                if middle not in (valid[0], valid[-1]):
                    vowel_ax.plot(x[middle], y[middle], "o", mfc="white", mec="#bb2026", ms=6)
            if len(valid) > 1:
                tail, tip = valid[max(0, len(valid)-3)], valid[-1]
                if tip - tail <= 2 and np.hypot(x[tip]-x[tail], y[tip]-y[tail]) >= .35:
                    vowel_ax.annotate("", xy=(x[tip], y[tip]), xytext=(x[tail], y[tail]),
                                      arrowprops={"arrowstyle": "->", "color": "#bb2026", "lw": 2.2})
                else:
                    vowel_ax.plot(x[tip], y[tip], "o", mfc="white", mec="#bb2026", ms=7)
        vowel_ax.set(xlim=(15, 0), ylim=(11, 1.5), xlabel="F2−F1 (Bark)",
                     ylabel="F1 (Bark)", title="个人元音空间")
        # 稳态区（韵母 30%–70%）共振峰与带宽的中位数；图像与数值表取同一份测量
        vowel_ax.text(.03, .05,
                      f"F1–F4 {_hz_text(vowel['steady_hz'])} Hz\nB1–B4 {_hz_text(vowel['steady_bandwidth_hz'])} Hz",
                      transform=vowel_ax.transAxes, fontsize=10, va="bottom", linespacing=1.5,
                      bbox={"facecolor": "white", "edgecolor": "none", "alpha": .7})


def _plosive(fig, a):
    indices = [i for i, s in enumerate(a.syllables) if s["initial_class"] in {"stop", "affricate"}]
    axes = fig.subplots(4*len(indices), 1, squeeze=False)[:, 0]
    for row, i in enumerate(indices):
        s = a.syllables[i]
        c = s["consonant"] or {}
        origin = c.get("release_s") or a.aln.syllables[i].t0
        end = min(a.speech_t1, max(c.get("voicing_onset_s") or origin+.10, origin+.10) + .05)
        left = max(a.speech_t0, origin-.03)
        ax_wave, ax_spec, ax_narrow, ax_band = axes[row*4:row*4+4]
        t = np.arange(len(a.rec.x))/SR
        mask = (t >= left) & (t <= end)
        ax_wave.plot((t[mask]-origin)*1000, a.rec.x[mask], color="#303940", lw=.8)
        details = [s["symbol"]]
        for key, label in (("vot_ms", "VOT"), ("closure_ms", "闭塞"),
                           ("frication_ms", "摩擦"), ("aspiration_ms", "送气"),
                           ("noise_rise_ms", "上升")):
            if c.get(key) is not None:
                details.append(f'{label} {c[key]:.0f} ms')
        ax_wave.set(ylabel="振幅", title=" · ".join(details))
        _spec(ax_spec, a, origin, end, top=12000, start=left, scale=1000)
        _spec(ax_narrow, a, origin, end, top=5000, kind="narrow", start=left, scale=1000)
        from .measure import _band_level, _grid
        bt = _grid(left, end, .002)
        high = _band_level(a.rec.x, bt, .010, (2500, min(10000, a.bandwidth_hz)))
        mid = _band_level(a.rec.x, bt, .010, (800, 2500))
        peak = max(high.max(), mid.max())
        ax_band.plot((bt-origin)*1000, high-peak, color="#bf6b1e", lw=2, label="高频摩擦")
        ax_band.plot((bt-origin)*1000, mid-peak, color="#3e708f", ls="--", lw=2, label="中频气流")
        ax_band.set(ylabel="相对电平 (dB)", ylim=(-65, 5),
                    xlabel="相对除阻时间 (ms)" if c.get("release_s") is not None else "相对音节起点 (ms)")
        ax_band.legend(loc="lower right")
        phases = []
        release = c.get("release_s")
        friction = c.get("frication_end_s")
        voice = c.get("voicing_onset_s")
        if release is not None and release > left:
            phases.append((left, release, "闭塞", "#8b9aa4"))
        if release is not None and friction is not None:
            phases.append((release, friction, "摩擦", "#dfbb74"))
            if voice is not None:
                phases.append((friction, voice, "送气", "#d7b8dc"))
        elif release is not None and voice is not None:
            phases.append((release, voice, "起声间隔", "#f0c789"))
        if voice is not None:
            phases.append((voice, end, "元音", "#b7d8d0"))
        for start, stop, label, color in phases:
            if stop <= start:
                continue
            x0, x1 = (start-origin)*1000, (stop-origin)*1000
            for ax in (ax_spec, ax_narrow):
                ax.axvspan(x0, x1, ymin=.94, ymax=1, color=color, alpha=.75)
            if x1-x0 >= 25:
                ax_spec.text((x0+x1)/2, .97, label, ha="center", va="center",
                             transform=ax_spec.get_xaxis_transform(), fontsize=10)
        for ax in (ax_wave, ax_spec, ax_narrow, ax_band):
            for key, color in (("release_s", "#a35b00"), ("frication_end_s", "#865f9c"), ("voicing_onset_s", "#12805a")):
                if c.get(key) is not None:
                    ax.axvline((c[key]-origin)*1000, color=color, ls="--", lw=1.4)
            ax.set_xlim((left-origin)*1000, (end-origin)*1000)


def _sibilant(fig, a):
    indices = [i for i, s in enumerate(a.syllables) if s["initial_class"] in {"fricative", "affricate"}]
    axes = fig.subplots(len(indices), 1, squeeze=False)[:, 0]
    for ax, i in zip(axes, indices):
        s = a.syllables[i]
        spec = (s["consonant"] or {}).get("spectrum")
        if spec:
            freqs, db = a.spectra[i]
            band = (freqs >= spec["band_hz"][0]) & (freqs <= spec["band_hz"][1])
            ax.plot(freqs[band]/1000, db[band], color="#bb2026", lw=2.3)
            ax.axvline(spec["cog_hz"]/1000, color="#0066cc", lw=1.8)
            ax.axvline(spec["peak_hz"]/1000, color="#008844", ls="--", lw=1.8)
            ax.axvspan((spec["cog_hz"]-spec["sd_hz"])/1000,
                       (spec["cog_hz"]+spec["sd_hz"])/1000, color="#0066cc", alpha=.08)
            ax.text(.02, .06, f'重心 {spec["cog_hz"]:.0f} Hz · 标准差 {spec["sd_hz"]:.0f} Hz\n'
                                f'偏度 {spec["skewness"]:.2f} · 峰度 {spec["kurtosis"]:.2f}\n'
                                f'谱峰 {spec["peak_hz"]:.0f} Hz · 相对元音 {spec["level_rel_vowel_db"]} dB',
                    transform=ax.transAxes, va="bottom", fontsize=11)
        ax.set(xlim=(1.5, a.bandwidth_hz/1000), ylim=(-63, 3), xlabel="频率 (kHz)",
               ylabel="相对峰值 (dB)", title=s["symbol"])


def _nasal(fig, a):
    indices = [i for i, s in enumerate(a.syllables) if s["initial_class"] == "nasal" or s["nasal_coda"]]
    axes = fig.subplots(3*len(indices), 1, squeeze=False)[:, 0]
    for row, i in enumerate(indices):
        s = a.syllables[i]
        syll = a.aln.syllables[i]
        origin, end = syll.t0, min(a.speech_t1, s["voicing_end_s"])
        upper, narrow, lower = axes[row*3:row*3+3]
        _spec(upper, a, origin, end, top=4000)
        _spec(narrow, a, origin, end, top=4000, kind="narrow")
        _formants(upper, a, s["vowel"]["t0"], s["vowel"]["t1"], origin)
        nasal = s["nasal_coda"] or {}
        if s["initial_class"] == "nasal":
            for ax in (upper, narrow):
                ax.axvspan(0, syll.initial.t1-origin, color="#9973ae", alpha=.15)
                ax.axvspan(0, syll.initial.t1-origin, ymin=.94, ymax=1, color="#9973ae", alpha=.65)
            upper.text((syll.initial.t1-origin)/2, .97, "鼻声母", ha="center", va="center",
                       transform=upper.get_xaxis_transform(), fontsize=10)
        if nasal.get("murmur_t0") is not None:
            for ax in (upper, narrow):
                ax.axvspan(nasal["murmur_t0"]-origin, end-origin, color="#9973ae", alpha=.15)
                ax.axvspan(nasal["murmur_t0"]-origin, end-origin, ymin=.94, ymax=1,
                           color="#9973ae", alpha=.65)
            upper.text((nasal["murmur_t0"]+end)/2-origin, .97,
                       f'鼻尾 {nasal["murmur_ms"]:.0f} ms', ha="center", va="center",
                       transform=upper.get_xaxis_transform(), fontsize=10)
        _event_lines(upper, s, origin)
        _event_lines(narrow, s, origin)
        upper.set_title(s["symbol"])
        series = s.get("nasal_dynamics")
        if series:
            x = np.asarray(series["time_s"])-origin
            lower.plot(x, np.asarray([v if v is not None else np.nan for v in series["A1_minus_P0_db"]]),
                       color="#0066cc", lw=2, label="A1−P0")
            lower.plot(x, series["mid_minus_low_db"], color="#cc0000", lw=2, label="中频−低频")
            lower.legend(loc="lower left")
        if nasal.get("F2_change_hz") is not None:
            upper.text(.02, .04, f'ΔF2 {nasal["F2_change_hz"]:+.0f} Hz · '
                                   f'斜率 {nasal["F2_slope_hz_per_ms"]:+.2f} Hz/ms',
                       transform=upper.transAxes, fontsize=11)
            vowel = s["vowel"]
            midpoint = .5*(vowel["t0"] + vowel["t1"]) - origin
            before_nasal = vowel["t1"] - origin - .010
            upper.annotate("", xy=(before_nasal, nasal["F2_before_murmur_hz"]/1000),
                           xytext=(midpoint, nasal["F2_vowel_mid_hz"]/1000),
                           arrowprops={"arrowstyle": "-|>", "color": FORMANT_COLORS[1], "lw": 2.5})
        lower.set(xlim=(0, end-origin), ylabel="频带差 (dB)", xlabel="相对音节起点 (s)")


def _approximant(fig, a):
    indices = [i for i, s in enumerate(a.syllables) if s["initial_class"] in {"lateral", "approximant"}]
    axes = fig.subplots(3*len(indices), 1, squeeze=False)[:, 0]
    for row, i in enumerate(indices):
        s = a.syllables[i]
        syll = a.aln.syllables[i]
        c = s["consonant"]
        origin = syll.t0
        end = min(a.speech_t1, s["vowel"]["t0"] + .5*s["vowel"]["duration_ms"]/1000 + .05)
        upper, narrow, lower = axes[row*3:row*3+3]
        _spec(upper, a, origin, end)
        _spec(narrow, a, origin, end, kind="narrow")
        _formants(upper, a, origin, end, origin)
        upper.axvline(syll.initial.t1-origin, color="#8e5e7c", ls="--", lw=1.4)
        narrow.axvline(syll.initial.t1-origin, color="#8e5e7c", ls="--", lw=1.4)
        upper.set_title(s["symbol"])
        key = "F3_min_hz" if syll.initial.label == "r" else "F1_boundary_change_hz"
        label = "F3 谷值" if syll.initial.label == "r" else "ΔF1"
        if c.get(key) is not None:
            upper.text(.02, .04, f'{label} {c[key]:.0f} Hz', transform=upper.transAxes)
        data = c["transition"]
        x = np.asarray(data["time_s"])-origin
        hnr = np.asarray([v if v is not None else np.nan for v in data["hnr_db"]])
        lower.plot(x, hnr, color="#0066cc", lw=2, label="谐噪比")
        lower.plot(x, data["high_frequency_db"], color="#cc0000", lw=2, label="高频电平")
        lower.legend(loc="lower left")
        lower.set(xlim=(0, end-origin), ylabel="电平 (dB)", xlabel="相对音节起点 (s)")


def render_advice(a: Analysis, targets: dict[int, set[str]],
                  region: dict | None = None) -> bytes | None:
    """Draw recorded signal separately from the requested automatic estimates.

    region 为参考元音区（personal_z 空间的 center/points）时，在归一化面板
    按每个共振峰的椭圆范围画参考带与中心线（时间轴面板画不下椭圆本身）。
    """
    selected = [(a.aln.syllables[i], a.syllables[i], parts) for i, parts in targets.items()]
    if not selected:
        return None
    start = max(0.0, min(seg.t0 for seg, _, _ in selected) - .12)
    end = min(a.duration, max(max(seg.t1, s["voicing_end_s"])
                              for seg, s, _ in selected) + .12)
    if end <= start:
        return None
    initial = any("initial" in parts for _, _, parts in selected)
    final = any("final" in parts for _, _, parts in selected)
    tone = any("tone" in parts for _, _, parts in selected)
    vowels = [s for _, s, parts in selected if "final" in parts
              and any(v is not None for v in s["vowel"]["F1_hz"])]
    tones = [s for _, s, parts in selected if "tone" in parts
             and any(f["hz"] is not None for f in s["_tone_frames"])]
    norm_global = (a.rec.vowel_norm or {}).get("global")
    if norm_global:
        norm = {"f1Mean": norm_global["mean1"], "f2Mean": norm_global["mean2"],
                "f1Std": norm_global["std1"], "f2Std": norm_global["std2"]}
    else:
        norm = (a.rec.vowel_norm or {}).get("overall") or {}
    norm_vowel = (any(s["reliability"]["vowel"] for s in vowels)
                  and all(norm.get(f"f{k}Std", 0) > 0 and f"f{k}Mean" in norm for k in (1, 2)))
    norm_tone = (a.f0_range_source == "personal_calibration"
                 and any(s["reliability"]["absolute_pitch"] for s in tones))
    rows = sum(map(bool, (initial, initial or final, tone, vowels, norm_vowel, tones, norm_tone)))
    with _LOCK:
        plt = setup_matplotlib()
        fig, axes = plt.subplots(rows, 1, figsize=(10, 1.65 * rows), sharex=True,
                                 squeeze=False, layout="constrained")
        try:
            panels = iter(axes[:, 0])
            if initial:
                ax = next(panels)
                sample = np.arange(int(start * SR), min(a.rec.x.size, int(end * SR) + 1))
                ax.plot(sample / SR, a.rec.x[sample], color="#303940", lw=.7)
                ax.set_ylabel("Waveform")
            if initial or final:
                ax = next(panels)
                _spec(ax, a, 0, end, top=10000 if initial else 5500, start=start)
                ax.set_ylabel("Wideband (kHz)")
            if tone:
                ax = next(panels)
                _spec(ax, a, 0, end, top=3500, kind="narrow", start=start)
                ax.set_ylabel("Narrowband (kHz)")
            if vowels:
                ax = next(panels)
                normalized = next(panels) if norm_vowel else None
                for s in vowels:
                    vowel = s["vowel"]
                    for k, color in enumerate(FORMANT_COLORS[:2], 1):
                        values = np.asarray(vowel[f"F{k}_hz"], dtype=float)
                        ts = np.linspace(vowel["t0"], vowel["t1"], len(values))
                        ax.plot(ts, values, ".-", color=color, lw=1)
                        if normalized is not None and s["reliability"]["vowel"]:
                            z = (values - norm[f"f{k}Mean"]) / norm[f"f{k}Std"]
                            normalized.plot(ts, z, ".-", color=color, lw=1)
                ax.set_ylabel("Estimated F1/F2 (Hz)")
                ax.set_title("F1 blue, F2 red", loc="left", fontsize=9)
                if normalized is not None:
                    normalized.set_ylabel("Personal F1/F2 (z)")
                    if region is not None and region.get("center") and region.get("points"):
                        vertices = np.asarray(region["points"], dtype=float)
                        for k, color in enumerate(FORMANT_COLORS[:2]):
                            normalized.axhspan(vertices[:, k].min(), vertices[:, k].max(),
                                               color=color, alpha=.12, lw=0)
                            normalized.axhline(region["center"][k], color=color, lw=1,
                                               ls="--", alpha=.8)
                        normalized.set_title("虚线=参考区中心，色带=参考区范围", loc="left",
                                             fontsize=9)
            if tones:
                ax = next(panels)
                normalized = next(panels) if norm_tone else None
                for s in tones:
                    frames = s["_tone_frames"]
                    ts = [f["t"] for f in frames]
                    ax.plot(ts, [f["hz"] for f in frames], ".-", color="#bb2026", lw=1)
                    for pts in _bridge_runs(frames, "hz")[0]:
                        ax.plot([p[0] for p in pts], [p[1] for p in pts],
                                color="#bb2026", lw=1, ls=":", alpha=.8)
                    if normalized is not None and s["reliability"]["absolute_pitch"]:
                        normalized.plot(ts, [f["degree"] for f in frames], ".-",
                                        color="#bb2026", lw=1)
                        for pts in _bridge_runs(frames, "degree")[0]:
                            normalized.plot([p[0] for p in pts], [p[1] for p in pts],
                                            color="#bb2026", lw=1, ls=":", alpha=.8)
                ax.set_ylabel("Estimated F0 (Hz)")
                if normalized is not None:
                    normalized.set_ylabel("Personal pitch degree")
            labels = " / ".join(f's{s["index"]}: {s["symbol"]} ~ {seg.t0:.2f}-{seg.t1:.2f} s'
                                for seg, s, _ in selected)
            fig.suptitle(f"Estimated syllable locations: {labels}", fontsize=10, wrap=True)
            axes[-1, 0].set(xlim=(start, end), xlabel="Time in recording (s)")
            buf = BytesIO()
            fig.savefig(buf, format="png", dpi=115)
            return buf.getvalue()
        finally:
            plt.close(fig)


def render(learner: Analysis, reference: Analysis | None = None, *, kinds=None) -> dict[str, bytes]:
    kinds = available_kinds(learner) if kinds is None else kinds
    output = {}
    with _LOCK:
        plt = setup_matplotlib()
        with plt.rc_context({"font.size": 12, "axes.titlesize": 13, "axes.labelsize": 12}):
            for kind in kinds:
                rows = max(1, len(learner.syllables))
                size = (12, {"overview": 9, "tone_vowel": 4.5*rows,
                             "plosive": 9*rows, "sibilant": 5*rows,
                             "nasal": 8*rows, "approximant": 8*rows}[kind])
                fig = plt.figure(figsize=size, layout="constrained")
                try:
                    if kind == "overview": _overview(fig, learner)
                    elif kind == "tone_vowel": _tone_vowel(fig, learner, reference)
                    elif kind == "plosive": _plosive(fig, learner)
                    elif kind == "sibilant": _sibilant(fig, learner)
                    elif kind == "nasal": _nasal(fig, learner)
                    else: _approximant(fig, learner)
                    fig.suptitle({"overview": "语谱与韵律", "tone_vowel": "声调与元音空间",
                                  "plosive": "塞音与塞擦音", "sibilant": "摩擦频谱",
                                  "nasal": "鼻音动态", "approximant": "边音与 r 过渡"}[kind])
                    buf = BytesIO()
                    fig.savefig(buf, dpi=110, format="png")
                    output[NAMES[kind]] = buf.getvalue()
                finally:
                    plt.close(fig)
    return output
