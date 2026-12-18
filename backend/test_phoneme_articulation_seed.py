"""内容种子全音素发音媒体与烘焙数据的一致性回归（任务 05）。

关卡 articulation.media 与 PHONEME_ARTICULATION_MEDIA 的 VTL 条目
（mediaId 为 vtl-pose:/vtl-syllable: 载荷键）必须指向真实存在的
任务 02 静态构型与任务 03 音节动画（public/articulation/ 下的烘焙索引），
防止种子数据与烘焙索引漂移。

运行：backend/ 目录下 `py -3 -m pytest test_phoneme_articulation_seed.py -q`。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.content_seed_data import (
    LEVELS,
    MA_ARTICULATION,
    PHONEME_ARTICULATION_MEDIA,
    _VTL_LEVEL_DEMO,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
ARTICULATION_DIR = REPO_ROOT / "public" / "articulation"

STATIC_INDEX = json.loads((ARTICULATION_DIR / "mandarin-vtl-jd2-index.json").read_text(encoding="utf-8"))
ANIMATION_INDEX = json.loads((ARTICULATION_DIR / "animations" / "index.json").read_text(encoding="utf-8"))

_REGISTERED_POSES = {pose
                     for group in (STATIC_INDEX["initials"], STATIC_INDEX["finals"])
                     for entry in group.values()
                     for pose in entry["poses"]}
_ANIMATION_SYLLABLES = ANIMATION_INDEX["syllables"]


def _pose_registered(pose_key: str) -> bool:
    return pose_key in _REGISTERED_POSES


def _syllable_exists(syllable: str) -> bool:
    entry = _ANIMATION_SYLLABLES.get(syllable)
    return entry is not None and (ARTICULATION_DIR / "animations" / entry["file"]).is_file()


def _collect_media(entry: dict) -> list[dict]:
    return entry.get("articulation", {}).get("media", [])


# 配构音动画的关卡：ma 拼读四关（经 MA_ARTICULATION）+ 注入表里配了音节的关
# （鼻韵母/复韵母/韵母补全关与常用音节拼读关；er 等无零声母音节的韵母只配剖面）
_LEVELS_WITH_SEQUENCE = frozenset({"L30", "L31", "L32", "L33"} | {
    level_id for level_id, (_pose, syllable) in _VTL_LEVEL_DEMO.items() if syllable})

# 单关多构型条目（L92 舌尖元音的舌尖前/舌尖后两变体）；其余关卡恰一条剖面。
_EXPECTED_PROFILES = {"L92": 2}
_EXPECTED_SEQUENCES = {"L92": 2}


@pytest.mark.parametrize("level", LEVELS, ids=lambda lv: lv["id"])
def test_level_vtl_media(level: dict) -> None:
    """每个关卡都具备声道剖面（vtl-profile）条目，载荷构型键登记在静态索引；
    拼读关与鼻韵母关另配构音动画（vtl-sequence），载荷音节在动画索引且有文件；
    单韵母/声母关只保留音素本体的静态剖面，不配构音动画。"""
    media = _collect_media(level)
    profiles = [m for m in media if m.get("component") == "vtl-profile"]
    sequences = [m for m in media if m.get("component") == "vtl-sequence"]
    assert len(profiles) == _EXPECTED_PROFILES.get(level["id"], 1),         f"{level['id']} 声道剖面条目数不符"
    if level["id"] in _LEVELS_WITH_SEQUENCE:
        assert len(sequences) == _EXPECTED_SEQUENCES.get(level["id"], 1),             f"{level['id']} 构音动画条目数不符"
    else:
        assert len(sequences) == 0, f"{level['id']} 不应配构音动画"
    for m in media:
        assert m["kind"] == "animation"
        assert m.get("altText"), f"{level['id']} 媒体条目缺少替代文本"
    for profile in profiles:
        pose_key = profile["mediaId"].removeprefix("vtl-pose:")
        assert _pose_registered(pose_key), f"{level['id']} 构型键 {pose_key} 未登记在静态索引"
    for sequence in sequences:
        syllable = sequence["mediaId"].removeprefix("vtl-syllable:")
        assert _syllable_exists(syllable), f"{level['id']} 音节 {syllable} 不在动画索引"


def test_ma_levels_keep_model3d() -> None:
    """ma 四关保留三维模型引用，媒体恰为 VTL 剖面 + 构音动画（不再有 ma-sagittal 旧动画）。"""
    for level in LEVELS:
        if level.get("articulation") is not None and level["articulation"].get("model3dRef"):
            media = _collect_media(level)
            assert level["articulation"]["model3dRef"] == "ma_articulation_model"
            assert [m["component"] for m in media] == ["vtl-profile", "vtl-sequence"]


def test_phoneme_coverage_matches_bake_index() -> None:
    """全音素库键覆盖与静态烘焙索引完全一致：25 声母键 + 39 韵母键。"""
    assert set(PHONEME_ARTICULATION_MEDIA["initials"]) == set(STATIC_INDEX["initials"])
    assert set(PHONEME_ARTICULATION_MEDIA["finals"]) == set(STATIC_INDEX["finals"])


@pytest.mark.parametrize("group", ["initials", "finals"])
def test_phoneme_media_payloads_valid(group: str) -> None:
    """全音素库每键恰一条剖面 + 至多一条动画，载荷全部指向真实烘焙数据。"""
    for sound_key, media in PHONEME_ARTICULATION_MEDIA[group].items():
        profiles = [m for m in media if m.get("component") == "vtl-profile"]
        sequences = [m for m in media if m.get("component") == "vtl-sequence"]
        assert len(profiles) == 1, f"{group}/{sound_key} 应恰有一条声道剖面条目"
        assert len(sequences) <= 1, f"{group}/{sound_key} 至多一条构音动画条目"
        for m in media:
            assert m["kind"] == "animation"
            assert m["mediaId"].startswith(("vtl-pose:", "vtl-syllable:"))
            assert m.get("altText"), f"{group}/{sound_key} 媒体条目缺少替代文本"
        pose_key = profiles[0]["mediaId"].removeprefix("vtl-pose:")
        assert _pose_registered(pose_key), f"{group}/{sound_key} 构型键 {pose_key} 未登记在静态索引"
        if sequences:
            syllable = sequences[0]["mediaId"].removeprefix("vtl-syllable:")
            assert _syllable_exists(syllable), f"{group}/{sound_key} 音节 {syllable} 不在动画索引"


def test_phoneme_entries_without_syllable_sequence() -> None:
    """不成音节起始的 ŋ 与无零声母音节的 ê/er 只配剖面不配动画。"""
    for group, key in (("initials", "ŋ"), ("finals", "ê"), ("finals", "er")):
        media = PHONEME_ARTICULATION_MEDIA[group][key]
        assert [m["component"] for m in media] == ["vtl-profile"], f"{group}/{key} 不应配构音动画"


def test_ma_articulation_uses_payload_media_for_vtl() -> None:
    """MA_ARTICULATION 的 VTL 条目载荷键与全音素库 m/ma 条目同口径。"""
    vtl = [m for m in MA_ARTICULATION["media"] if m.get("mediaId", "").startswith("vtl-")]
    phoneme_m = PHONEME_ARTICULATION_MEDIA["initials"]["m"]
    assert [m["mediaId"] for m in vtl] == [m["mediaId"] for m in phoneme_m]
