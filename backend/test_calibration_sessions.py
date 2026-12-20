"""个人标定会话：中位数比对判定、pending 人工决断、稳态段测量与统计构建。

运行：backend/ 目录下 pytest。会话流程用内存 SQLite + takes_payload 内联条目；
测量用合成持续元音（声门脉冲串过四组二阶谐振器），不依赖外部语料目录。
"""
from __future__ import annotations

import datetime as dt
import sys
import wave
from pathlib import Path

import numpy as np
import pytest
from scipy.signal import lfilter

sys.path.insert(0, str(Path(__file__).parent))
from app.db import JSONText  # noqa: E402
from app.acoustics.pronunciation_figures.vowel_space import (  # noqa: E402
    ANCHORS, calibrate_personal_vowel_space, measure_vowel_take,
    reference_speaker_v2,
)
from app.scoring import calibration_sessions as cs  # noqa: E402

SR = 48000

# 合成元音的四个锚点靶点（Hz），估计允许误差见各断言；u 的 F1 取 400 Hz
# （脉冲串谐波过稀时 350 Hz 的窄共振会被 Praat Burg 漏检）
SYNTH_VOWELS = {
    "i": (300.0, 2300.0, 3000.0, 3800.0),
    "u": (400.0, 1000.0, 2400.0, 3400.0),
    "a": (800.0, 1300.0, 2600.0, 3600.0),
    "ü": (300.0, 1700.0, 2400.0, 3400.0),
}


def synth_vowel(x: np.ndarray | None = None, formants: tuple[float, float, float, float] = (300, 2300, 3000, 3800),
                f0: float = 130.0, seconds: float = 2.5, sr: int = SR) -> np.ndarray:
    """合成持续元音：声门脉冲串（基频 f0）过四组二阶谐振器（Klatt 源-滤波）。"""
    n = int(seconds * sr)
    src = np.zeros(n)
    src[::int(round(sr / f0))] = 1.0
    out = np.zeros(n)
    for freq, bw in zip(formants, (70.0, 90.0, 120.0, 150.0)):
        r = np.exp(-np.pi * bw / sr)
        theta = 2 * np.pi * freq / sr
        out += lfilter([1 - r], [1, -2 * r * np.cos(theta), r * r], src)
    out = 0.3 * out / np.max(np.abs(out))
    return out if x is None else x + out


def write_wav(path: Path, x: np.ndarray, sr: int = SR) -> Path:
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, sr, 0, "NONE", "not compressed"))
        w.writeframes(np.clip(np.rint(x * 32767), -32768, 32767).astype("<i2").tobytes())
    return path


# ---------------- 会话任务推进 ----------------

def measurement(f1: float, f2: float, stability: float = 0.8) -> dict:
    """会话条目存储的成功测量（measure_vowel_take 输出形状）。"""
    return {"ok": True, "f1": f1, "f2": f2, "f3": 3000.0, "f4": 3800.0,
            "nFrames": 50, "voicedSec": 2.0, "stability": stability,
            "ceiling": 5000.0, "windowStartT": 0.2, "windowEndT": 1.2}


def take_row(vowel: str, ordinal: int, f1: float, f2: float,
             status: str = "accepted", stability: float = 0.8):
    """构造 takes_payload 的单条条目（_next_task/_vowel_progress 只读这些键）。"""
    return {
        "kind": "vowel", "vowel": vowel, "status": status, "ordinal": ordinal,
        "audio_id": f"au_{vowel}{ordinal}",
        "result": measurement(f1, f2, stability),
    }


def _done_vowel(vowel: str):
    return (take_row(vowel, 1, 300.0, 2300.0), take_row(vowel, 2, 310.0, 2330.0))


def test_next_task_order():
    takes = [*_done_vowel("i"), *_done_vowel("u"), *_done_vowel("a"),
             take_row("ü", 1, 300.0, 1700.0)]
    assert cs._next_task(takes) == {"kind": "vowel", "vowel": "ü", "ordinal": 2}

    takes = [*_done_vowel("i"), *_done_vowel("u"), *_done_vowel("a"), *_done_vowel("ü")]
    assert cs._next_task(takes) == {"kind": "pitch"}
    pitch = {"kind": "pitch", "vowel": None, "status": "accepted",
             "ordinal": 1, "audio_id": "au_p",
             "result": {"fLo": 100.0, "fHi": 300.0}}
    assert cs._next_task(takes + [pitch]) is None


def test_next_task_pending_decision_blocks():
    """有待决断条目时返回 pendingDecision 任务，且序号为待决断条的序号。"""
    takes = [*_done_vowel("i"), *_done_vowel("u"), *_done_vowel("a"),
             *_done_vowel("ü"), take_row("ü", 3, 800.0, 1300.0, status="pending")]
    assert cs._next_task(takes) == {"kind": "vowel", "vowel": "ü", "ordinal": 3,
                                    "pendingDecision": True}


def test_vowel_progress_medians_and_dispersion():
    takes = [*_done_vowel("i"),
             take_row("i", 3, 800.0, 1200.0, status="replaced"),
             *_done_vowel("u")]
    progress = {v["key"]: v for v in cs._vowel_progress(None, takes)}
    entry = progress["i"]
    assert entry["done"] is True
    assert entry["acceptedTakes"] == 2
    assert entry["f1Median"] == pytest.approx(305.0)
    assert entry["f2Median"] == pytest.approx(2315.0)
    assert entry["dispersion"]["nEffective"] == 2
    assert entry["dispersion"]["f1P50"] == pytest.approx(round(10.0 / 310.0, 4))
    assert [t["ordinal"] for t in entry["takes"]] == [1, 2]
    assert progress["a"]["done"] is False
    assert "f1Median" not in progress["a"]
    assert "dispersion" not in progress["a"]


# ---------------- 中位数判定与补录预算（需要 db） ----------------

@pytest.fixture()
def db(tmp_path):
    from app.db import Base, engine_for
    from app import models_registry  # noqa: F401
    from sqlalchemy.orm import sessionmaker

    eng = engine_for(tmp_path / "calib.db")
    Base.metadata.create_all(eng)
    maker = sessionmaker(bind=eng, expire_on_commit=False)
    session = maker()
    from app.identity.models import UserRow

    session.add(UserRow(id="u1", username="u1", password_hash="unused",
                        created_at=dt.datetime.now()))
    session.commit()
    yield session
    session.close()


def _new_session(db, session_id: str):
    from app.db import now as db_now
    from app.scoring.models import CalibrationSessionRow

    session = CalibrationSessionRow(id=session_id, user_id="u1", text_version="v1",
                                    passage_text="t", passage_pinyin="[]",
                                    status="active", calc_state="idle",
                                    created_at=db_now(), updated_at=db_now())
    db.add(session)
    db.commit()
    return session


def _store(db, session, stub) -> dict:
    """按内联存储流程写入一条 takes_payload 条目，返回重载后的条目。"""
    from app.db import now as db_now
    from app.acoustics.models import AudioRow

    db.add(AudioRow(id=stub["audio_id"], user_id="u1", purpose="calibration",
                    storage_path="unused", duration_sec=1.0,
                    pcm_sha256=stub["audio_id"], created_at=db_now()))
    takes = cs._session_takes(session)
    stub["created_at"] = db_now().isoformat()
    takes.append(stub)
    cs._persist_takes(session, takes)
    db.commit()
    return cs._session_takes(session)[-1]


def _submit(db, session, vowel: str, ordinal: int, f1: float, f2: float,
            stability: float = 0.8):
    """按真实流程逐条入库并做一致性判定，返回重载后的该条条目。"""
    stub = take_row(vowel, ordinal, f1, f2, stability=stability)
    row = _store(db, session, stub)
    cs._vowel_outcome(db, session, row)
    db.commit()
    takes = cs._session_takes(session)
    return next(t for t in takes if t["audio_id"] == stub["audio_id"])


def _reload(db, session, audio_id: str) -> dict:
    """从 takes_payload 重载指定条目（内联存储每次读写为全新字典）。"""
    return next(t for t in cs._session_takes(session) if t["audio_id"] == audio_id)


def test_vowel_outcome_median_flow(db):
    """第 1 条基准直接采纳；第 2 条过中位数比对；未过且预算未用 → 本条作废并
    要求补录；预算已用 → 本条转 pending 决断。"""
    session = _new_session(db, "cal_flow")
    row1 = _submit(db, session, "i", 1, 300.0, 2300.0)
    assert row1["status"] == "accepted"
    row2 = _submit(db, session, "i", 2, 310.0, 2320.0)
    assert row2["status"] == "accepted"
    # 第 3 条：偏离中位数，预算未用 → 作废本条、记入预算、要求补录
    row3 = _submit(db, session, "i", 3, 800.0, 1200.0)
    assert row3["status"] == "replaced"
    assert cs._auto_supplement_used(session).get("i") is True
    # 第 4 条：仍偏离，预算已用 → pending 决断（不占已采纳）
    row4 = _submit(db, session, "i", 4, 850.0, 1150.0)
    assert row4["status"] == "pending"
    accepted = [t for t in cs._takes_by_vowel(cs._session_takes(session), "i")
                if t["status"] == "accepted"]
    assert len(accepted) == 2


def test_decide_pending_take(db):
    """决断 adopt 计入采纳；reject 退场引导重录；discard_vowel 清空该元音全部
    条目并清补录预算。"""
    session = _new_session(db, "cal_decide")
    # 前序元音已各自采纳两条（本测试只推进元音 a）
    for v in ("i", "u", "ü"):
        for r in _done_vowel(v):
            _store(db, session, r)
    db.commit()
    _submit(db, session, "a", 1, 800.0, 1300.0)
    _submit(db, session, "a", 2, 810.0, 1310.0)
    _submit(db, session, "a", 3, 300.0, 2300.0)   # 未过 → 作废并记预算
    pending = _submit(db, session, "a", 4, 320.0, 2280.0)   # 仍偏离 → pending
    assert pending["status"] == "pending"

    # adopt：计入已采纳，决断后无 pending（视图不下发 pendingTake 键）
    view = cs.decide_pending_take(db, user_id="u1", session_id=session.id, action="adopt")
    assert _reload(db, session, pending["audio_id"])["status"] == "accepted"
    assert view.get("pendingTake") is None
    entry = next(v for v in view["vowels"] if v["key"] == "a")
    assert entry["acceptedTakes"] == 3 and entry["done"] is True

    # reject：本条退场
    pending2 = _submit(db, session, "a", 5, 3000.0, 300.0)
    assert pending2["status"] == "pending"
    cs.decide_pending_take(db, user_id="u1", session_id=session.id, action="reject")
    assert _reload(db, session, pending2["audio_id"])["status"] == "replaced"

    # 再补一条仍偏离 → pending；discard_vowel 该元音全部退场，补录预算清空，
    # 任务回到第 1 条
    pending3 = _submit(db, session, "a", 6, 310.0, 1290.0)
    assert pending3["status"] == "pending"
    view = cs.decide_pending_take(db, user_id="u1", session_id=session.id,
                                  action="discard_vowel")
    statuses = {t["audio_id"]: t["status"] for t in cs._session_takes(session)}
    assert all(statuses[f"au_a{n}"] == "replaced" for n in (1, 2, 4))
    assert cs._auto_supplement_used(session).get("a") is None
    assert view["nextTask"] == {"kind": "vowel", "vowel": "a", "ordinal": 1}


def test_decide_pending_take_requires_pending(db):
    session = _new_session(db, "cal_none")
    from app.platform.envelope import ApiError

    with pytest.raises(ApiError):
        cs.decide_pending_take(db, user_id="u1", session_id=session.id, action="adopt")
    with pytest.raises(ApiError):
        cs.decide_pending_take(db, user_id="u1", session_id=session.id, action="nope")


def test_session_view_pending_take(db):
    """会话视图在有待决断条目时附 pendingTake 与比对数值。"""
    session = _new_session(db, "cal_view")
    # 前序元音已完成，使当前待办停留在元音 u
    for r in _done_vowel("i"):
        _store(db, session, r)
    db.commit()
    _submit(db, session, "u", 1, 350.0, 900.0)
    _submit(db, session, "u", 2, 360.0, 920.0)
    _submit(db, session, "u", 3, 700.0, 1500.0)   # 未过 → 作废并记预算
    pending = _submit(db, session, "u", 4, 700.0, 1500.0)   # 仍偏离 → pending
    assert pending["status"] == "pending"
    view = cs.session_view(db, session)
    take_info = view["pendingTake"]
    assert take_info is not None
    assert take_info["vowel"] == "u"
    assert take_info["take"]["status"] == "pending"
    assert take_info["medianF1"] == pytest.approx(355.0)
    assert take_info["medianF2"] == pytest.approx(910.0)
    assert view["nextTask"]["pendingDecision"] is True


# ---------------- 稳态段测量（合成元音） ----------------

def test_measure_vowel_take_on_synthetic_vowel(tmp_path):
    path = write_wav(tmp_path / "synth_i.wav", synth_vowel(formants=SYNTH_VOWELS["i"]))
    result = measure_vowel_take(path)
    assert result["ok"], result
    assert result["f1"] == pytest.approx(SYNTH_VOWELS["i"][0], rel=0.15)
    assert result["f2"] == pytest.approx(SYNTH_VOWELS["i"][1], rel=0.10)
    assert result["f3"] > result["f2"]
    assert 0 < result["stability"] <= 1
    assert 4500 <= result["ceiling"] <= 5500   # 合成基频 130 Hz → 男声基础上限 ±500 寻优
    assert 0 <= result["windowStartT"] < result["windowEndT"] <= 2.5
    # 锚点元音已知时按期望范围门控（/i/ 的男声 F2 窗 1700–2800 Hz）
    gated = measure_vowel_take(path, vowel="i")
    assert gated["ok"], gated
    assert gated["f1"] == pytest.approx(SYNTH_VOWELS["i"][0], rel=0.15)
    assert gated["f2"] == pytest.approx(SYNTH_VOWELS["i"][1], rel=0.10)
    assert 4500 <= gated["ceiling"] <= 5500


def test_measure_vowel_take_rejects_too_short_and_silence(tmp_path):
    # 最短有声跨度（0.25 s）以下的录音判"发音太短"
    short = write_wav(tmp_path / "short.wav",
                      synth_vowel(seconds=0.15, formants=SYNTH_VOWELS["i"]))
    result = measure_vowel_take(short)
    assert not result["ok"]
    assert result["reason"] == "没有检测到足够的持续发音，请自然、平稳地延长元音后重录"

    # 跨度足够选窗但不大于稳态窗下限（1 s）的录音判"共振峰不可测"
    medium = write_wav(tmp_path / "medium.wav",
                       synth_vowel(seconds=0.4, formants=SYNTH_VOWELS["i"]))
    result = measure_vowel_take(medium)
    assert not result["ok"]
    assert result["reason"] == "元音共振峰不可测，请用正常说话的音量重录"

    silent = write_wav(tmp_path / "sil.wav", np.zeros(SR * 2))
    result = measure_vowel_take(silent)
    assert not result["ok"]
    assert result["voicedSec"] == 0.0


# ---------------- 个人统计构建 ----------------

def _personal_takes(scale: float = 1.0) -> dict[str, list[dict]]:
    """四个锚点各两条带小差异的手工测量。"""
    base = {"i": (300.0, 2300.0, 3000.0, 3800.0), "u": (350.0, 900.0, 2400.0, 3400.0),
            "a": (800.0, 1300.0, 2600.0, 3600.0), "ü": (300.0, 1700.0, 2400.0, 3400.0)}
    takes: dict[str, list[dict]] = {}
    for vowel, values in base.items():
        entries = []
        for n, offset in enumerate((0.0, 10.0)):
            f1, f2, f3, f4 = (v * scale + offset for v in values)
            entries.append({**measurement(f1, f2), "f3": f3, "f4": f4})
        takes[vowel] = entries
    return takes


def test_personal_vowel_space_build():
    space = calibrate_personal_vowel_space(_personal_takes())
    assert space["algorithmVersion"] == "personal-anchors-v4"
    anchors = space["anchors"]
    assert set(anchors) == set(ANCHORS)
    entry = anchors["i"]
    assert entry["f1Median"] == pytest.approx(305.0)      # [300, 310] 的中位数
    assert entry["f1Std"] == pytest.approx(5.0)           # 总体标准差 ddof=0
    assert entry["nSamples"] == 2
    assert len(entry["takes"]) == 2
    assert entry["dispersion"]["nEffective"] == 2
    assert entry["dispersion"]["f1P50"] == pytest.approx(round(10.0 / 310.0, 4))
    # 全局：四锚点中位数等权的 μ/σ
    f1_medians = [anchors[v]["f1Median"] for v in ANCHORS]
    assert space["global"]["mean1"] == pytest.approx(round(float(np.mean(f1_medians)), 1))
    assert space["global"]["std1"] == pytest.approx(round(float(np.std(f1_medians)), 1))
    # 上限取各条 ceiling 的中位数取整
    assert space["speaker_max_formant"] == 5000


def test_personal_vowel_space_low_stability_excluded_from_median():
    takes = _personal_takes()
    takes["i"] = [measurement(300.0, 2300.0, stability=0.9),
                  measurement(800.0, 1200.0, stability=0.2)]   # 低稳定分条目不参与
    space = calibrate_personal_vowel_space(takes)
    assert space["anchors"]["i"]["f1Median"] == pytest.approx(300.0)


def test_personal_vowel_space_missing_anchor_raises():
    with pytest.raises(ValueError):
        calibrate_personal_vowel_space({})
    takes = _personal_takes()
    takes["u"] = takes["u"][:1]
    with pytest.raises(ValueError):
        calibrate_personal_vowel_space(takes)


def test_personal_vowel_space_zero_std_raises():
    takes = _personal_takes()
    for vowel in ANCHORS:   # 四锚点共振峰全部相同 → 全局标准差为零
        for entry in takes[vowel]:
            entry.update({"f1": 500.0, "f2": 1500.0, "f3": 2500.0, "f4": 3500.0})
    with pytest.raises(ValueError):
        calibrate_personal_vowel_space(takes)


# ---------------- 登记边界换算（参考发音人 v2） ----------------

def test_reference_speaker_v2_from_takes():
    takes = {
        "a": [{"f1": 800.0, "f2": 1300.0}, {"f1": 820.0, "f2": 1320.0},
              {"f1": 790.0, "f2": 1290.0}],
        "i": [{"f1": 300.0, "f2": 2300.0}],
        "o": [{"f1": 500.0, "f2": 900.0}],
        "e": [{"f1": 600.0, "f2": 1100.0}],
        "u": [{"f1": 350.0, "f2": 900.0}],
        "ü": [{"f1": 300.0, "f2": 1700.0}],
    }
    space = reference_speaker_v2(takes)
    assert space["a"]["f1Mean"] == pytest.approx(800.0)   # 跨条中位数
    assert space["a"]["f1Std"] == pytest.approx(round(float(np.std([800, 820, 790])), 1))
    assert space["a"]["nSamples"] == 3
    assert space["i"]["f1Std"] == 0.0
    assert space["i"]["nSamples"] == 1
    medians = [space[v]["f1Mean"] for v in ("a", "i", "o", "e", "u", "ü")]
    assert space["overall"]["f1Mean"] == pytest.approx(round(float(np.mean(medians)), 1))
    assert space["overall"]["f1Std"] > 0
    assert space["algorithmVersion"]


def test_reference_speaker_v2_overall_zero_std_falls_back_to_one():
    takes = {v: [{"f1": 500.0, "f2": 1500.0}] for v in ("a", "o", "e", "i", "u", "ü")}
    space = reference_speaker_v2(takes)
    assert space["overall"]["f1Std"] == 1.0   # seed 语义：标准差为 0 记 1.0
    assert space["overall"]["f2Std"] == 1.0


def test_reference_speaker_v2_from_personal_structure():
    personal = calibrate_personal_vowel_space(_personal_takes())
    space = reference_speaker_v2(personal)
    for vowel in ANCHORS:
        entry = personal["anchors"][vowel]
        assert space[vowel] == {"f1Mean": entry["f1Median"], "f2Mean": entry["f2Median"],
                                "f1Std": entry["f1Std"], "f2Std": entry["f2Std"],
                                "nSamples": entry["nSamples"]}
    assert space["overall"]["f1Mean"] == personal["global"]["mean1"]
    assert space["overall"]["f1Std"] == personal["global"]["std1"]
    assert space["overall"]["f2Mean"] == personal["global"]["mean2"]
    assert space["overall"]["f2Std"] == personal["global"]["std2"]


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
