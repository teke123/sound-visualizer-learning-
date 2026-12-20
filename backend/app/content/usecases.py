"""content 模块用例：公开读模型、搜索、保存（即生效）、开放切换、
内容完整性检查、标准曲线计算、媒体读取。"""
from __future__ import annotations

import logging

import numpy as np
from sqlalchemy.orm import Session

from app import config
from app.content.models import (
    ArticleRow, CalibrationTextRow, CategoryRow, LevelAudienceRow, LevelConfusableRow, LevelRow,
    MediaAssetRow, ReferenceSpeakerRow,
)
from app.db import JSONText, now
from app.platform.envelope import ApiError
from app.pinyin_utils import annotated_syllables, main_vowel, split_pinyin

logger = logging.getLogger("svs.content")

LAYER_LABEL = {"vowel": "单韵母", "final": "韵母", "initial": "声母", "syllable": "拼读"}

# VTL 发音媒体的 mediaId 载荷前缀（与 src/renderers/vocalTractData.ts 同口径）：
# 交互组件按 mediaId 载荷取烘焙数据，不经媒体解析器取流，
# 因此这类 mediaId 不是媒体资产引用，媒体存在性检查应跳过。
VTL_POSE_MEDIA_PREFIX = "vtl-pose:"
VTL_SYLLABLE_MEDIA_PREFIX = "vtl-syllable:"
_PAYLOAD_MEDIA_PREFIXES = (VTL_POSE_MEDIA_PREFIX, VTL_SYLLABLE_MEDIA_PREFIX)


# ---------------- 内容文档与列的拆分/拼装 ----------------

# 保存时从内容文档抽到列上的键：搜索列（title/targetSound/pinyin）、
# 外键列（detection.sampleMediaId/detection.referenceSpeakerId）、
# 关联表（confusables），以及与 level 表列双写的冗余键
_LEVEL_COLUMN_KEYS = ("title", "targetSound", "pinyin")
_LEVEL_DOUBLED_KEYS = ("id", "order", "layer", "zone", "skeletonPublic")


def split_level_content(content: dict) -> dict:
    """从完整内容文档抽取列值（返回给 LevelRow 用的字段字典）；content 被就地瘦身。"""
    det = content.get("detection") or {}
    prof = content.get("professional") or {}
    cols = {
        "title": content.pop("title", None),
        "target_sound": content.pop("targetSound", None),
        "pinyin": content.pop("pinyin", None),
        "sample_media_id": det.pop("sampleMediaId", None),
        "reference_speaker_id": det.pop("referenceSpeakerId", None),
        # 第二批拆列（v1.3 口径：representativeChar 保留在 JSON，不拆）
        "type": content.pop("type", None),
        "author": content.pop("author", None),
        "license": content.pop("license", None),
        "change_note": content.pop("changeNote", None),
        "professional_description": prof.pop("description", None),
        "evaluation_text": det.pop("evaluationText", None),
        "evaluation_pinyin": det.pop("evaluationPinyin", None),
        "prompt_text": det.pop("promptText", None),
    }
    if prof:
        content["professional"] = prof
    else:
        content.pop("professional", None)
    if det:
        content["detection"] = det
    else:
        content.pop("detection", None)
    content.pop("confusables", None)
    for key in _LEVEL_DOUBLED_KEYS:
        content.pop(key, None)
    return cols


def level_full_content(db: Session, level: LevelRow) -> dict:
    """列与混淆项关联拼回完整内容文档（保存回显、预检、管理端编辑的统一视图）。

    列值优先：仅当列为非空时回填对应键（拆列前的 JSON 若仍带旧键、列为空时
    保持 JSON 原值，两种存储形状均可正确读回）。"""
    content = JSONText.load(level.content, {})
    if level.title is not None:
        content["title"] = level.title
    if level.target_sound is not None:
        content["targetSound"] = level.target_sound
    if level.pinyin is not None:
        content["pinyin"] = level.pinyin
    if level.type is not None:
        content["type"] = level.type
    if level.author is not None:
        content["author"] = level.author
    if level.license is not None:
        content["license"] = level.license
    if level.change_note is not None:
        content["changeNote"] = level.change_note
    if level.professional_description is not None:
        content["professional"] = {**content.get("professional", {}),
                                   "description": level.professional_description}
    det = dict(content.get("detection") or {})
    if level.sample_media_id is not None:
        det["sampleMediaId"] = level.sample_media_id
    if level.reference_speaker_id is not None:
        det["referenceSpeakerId"] = level.reference_speaker_id
    if level.evaluation_text is not None:
        det["evaluationText"] = level.evaluation_text
    if level.evaluation_pinyin is not None:
        det["evaluationPinyin"] = level.evaluation_pinyin
    if level.prompt_text is not None:
        det["promptText"] = level.prompt_text
    content["detection"] = det
    content["confusables"] = confusable_ids_of(db, level.id)
    return content


def confusable_ids_of(db: Session, level_id: str) -> list[str]:
    rows = (db.query(LevelConfusableRow)
            .filter(LevelConfusableRow.level_id == level_id)
            .order_by(LevelConfusableRow.confusable_level_id).all())
    return [r.confusable_level_id for r in rows]


def _sync_confusables(db: Session, level_id: str, other_ids: list[str] | None) -> None:
    """以提交的混淆项列表为准重建该关卡的关联行（保存即生效）。"""
    (db.query(LevelConfusableRow)
     .filter(LevelConfusableRow.level_id == level_id)
     .delete(synchronize_session=False))
    for other_id in sorted(set(other_ids or [])):
        db.add(LevelConfusableRow(level_id=level_id, confusable_level_id=other_id))


# ---------------- 读模型 ----------------

PHONOLOGY_FIELDS = ("ipa", "kind", "initial", "final", "tones", "place", "manner",
                    "aspiration", "voicing", "hu", "finalStructure")


def _phonology_of(content: dict) -> dict | None:
    """关卡内容 phonology 段透传（可选；未填写返回 None，前端按 targetSound/pinyin 兜底）。"""
    raw = content.get("phonology")
    if not isinstance(raw, dict):
        return None
    out = {k: raw.get(k) for k in PHONOLOGY_FIELDS if raw.get(k) is not None}
    return out or None


def availability_of(level: LevelRow) -> str:
    return "open" if level.published else "closed"


def open_levels(db: Session, audience: str | None = None) -> list[LevelRow]:
    query = db.query(LevelRow).filter(LevelRow.published.is_(True))
    if audience is not None:
        query = query.join(LevelAudienceRow).filter(LevelAudienceRow.audience == audience)
    return query.order_by(LevelRow.order).all()


def level_summary(db: Session, level: LevelRow) -> dict:
    content = JSONText.load(level.content, {})
    demos = content.get("demos") or []
    demo_media = next((d["mediaId"] for d in demos
                       if d.get("speed") == "normal" and d.get("mediaId")), None)
    return {
        "id": level.id,
        "order": level.order,
        "layer": level.layer,
        "zone": level.zone,
        "type": level.type or content.get("type") or LAYER_LABEL.get(level.layer, level.layer),
        "targetSound": level.target_sound or "",
        "pinyin": level.pinyin or "",
        "representativeChar": content.get("representativeChar") or "",
        "title": level.title or "",
        "phonology": _phonology_of(content),
        "demoMediaId": demo_media,
        "availability": availability_of(level),
    }


def levels_response(db: Session, audience: str | None = None) -> dict:
    levels = open_levels(db, audience)
    summaries = [level_summary(db, lv) for lv in levels]
    open_ids = {lv.id for lv in levels}
    candidates = db.query(LevelRow).order_by(LevelRow.order).all() if audience is None else []
    skeleton = [
        {"id": lv.id, "order": lv.order, "layer": lv.layer, "zone": lv.zone,
         "targetSound": lv.target_sound or "",
         "availability": "closed"}
        for lv in candidates
        if not lv.published and lv.skeleton_public
    ]
    pairs = [
        {"a": row.level_id, "b": row.confusable_level_id}
        for row in db.query(LevelConfusableRow).all()
        if row.confusable_level_id > row.level_id
        and row.level_id in open_ids and row.confusable_level_id in open_ids
    ]
    return {"levels": summaries, "skeleton": skeleton, "confusablePairs": pairs}


def phoneme_articulation_entries() -> list[dict]:
    """全音素发音媒体库条目（内容种子 → 发音库详情侧栏）。

    声母键含 y/w/ɥ 零声母拼写与仅作韵尾的 ŋ，韵母键含舌尖 -i 前后两变体，
    与 src/phonology/mandarin.ts 及静态烘焙索引同口径；mediaId 为
    vtl-pose:/vtl-syllable: 载荷键，不指向媒体资产。
    """
    from app.content_seed_data import PHONEME_ARTICULATION_MEDIA

    entries: list[dict] = []
    for sound_type, group in (("initial", PHONEME_ARTICULATION_MEDIA["initials"]),
                              ("final", PHONEME_ARTICULATION_MEDIA["finals"])):
        for sound_key, media in group.items():
            entries.append({"soundType": sound_type, "soundKey": sound_key,
                            "media": [dict(m) for m in media]})
    return entries


def _nav(db: Session, level: LevelRow, content: dict) -> dict:
    levels = open_levels(db)
    ids = [lv.id for lv in levels]
    idx = ids.index(level.id) if level.id in ids else -1
    prev_id = ids[idx - 1] if idx > 0 else None
    next_id = ids[idx + 1] if 0 <= idx < len(ids) - 1 else None
    opened = set(ids)
    confusables = [c for c in confusable_ids_of(db, level.id) if c in opened]
    return {"prev": prev_id, "next": next_id, "confusables": confusables}


def level_sections(content: dict) -> dict:
    """关卡内容 JSON → demos/quizzes/practice/articulation/detection 负载段。"""
    demos = [
        {"mediaId": d["mediaId"], "speed": d.get("speed", "normal"),
         "voice": d.get("voice")}
        for d in (content.get("demos") or []) if d.get("mediaId")
    ]
    quizzes = [
        {
            "id": q["id"], "stimulusMediaId": q.get("stimulusMediaId"),
            "prompt": q.get("prompt", "听一听，这是哪个音？"),
            "options": [{"text": o.get("text", ""), "mediaId": o.get("mediaId")}
                        for o in (q.get("options") or [])],
            "answerIndex": q.get("answerIndex", 0),
            "explanation": q.get("explanation"),
        }
        for q in (content.get("quizzes") or [])
    ]
    practice = [p for p in (content.get("practice") or []) if isinstance(p, str)]
    articulation_raw = content.get("articulation") or {}
    articulation = {
        "media": [
            {"mediaId": m.get("mediaId"), "kind": m.get("kind", "image"),
             "altText": m.get("altText", ""), "component": m.get("component")}
            for m in (articulation_raw.get("media") or []) if m.get("mediaId")
        ],
    }
    detection_raw = content.get("detection") or {}
    # 听辨型关卡（mode=listening）不配录音检测，detection 不下发
    detection = {
        "promptText": detection_raw.get("promptText", ""),
        "sampleMediaId": detection_raw.get("sampleMediaId"),
        "allowedMetrics": detection_raw.get("allowedMetrics", []),
    } if detection_raw else None
    reference_band = (content.get("standardCurve") or {}).get("referenceBand")
    return {
        "articulation": articulation,
        "demos": demos,
        "quizzes": quizzes,
        "practice": practice,
        "detection": detection,
        "referenceBand": reference_band,
    }


def level_detail(db: Session, level_id: str) -> dict:
    """已开放关卡详情；规则阈值与四步模板不下发。"""
    level = db.get(LevelRow, level_id)
    if level is None or not level.published:
        raise ApiError(404, "NOT_FOUND", "关卡不存在或未开放")
    # 拆列后以「列 + 关联拼回」的完整内容文档为准，响应与拆列前完全一致
    content = level_full_content(db, level)
    return {
        "id": level.id,
        "order": level.order,
        "layer": level.layer,
        "zone": level.zone,
        "mode": content.get("mode") or "standard",
        "type": content.get("type") or LAYER_LABEL.get(level.layer, level.layer),
        "targetSound": level.target_sound,
        "pinyin": level.pinyin,
        "representativeChar": content.get("representativeChar"),
        "title": level.title,
        "tags": content.get("tags") or [],
        "phonology": _phonology_of(content),
        "nav": _nav(db, level, content),
        "professional": content.get("professional") or {},
        **level_sections(content),
    }


# ---------------- 搜索（pypinyin 汉字拆声母/韵母映射） ----------------

def _plain_pinyin(s: str) -> str:
    """小写并去拼音声调符号（má → ma）：带调目标音与无声调查询词可互相命中。"""
    import unicodedata
    decomposed = unicodedata.normalize("NFD", (s or "").lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def search_levels(db: Session, query: str) -> dict:
    query = (query or "").strip()
    if not query:
        return {"results": [], "near": [], "query": query}
    levels = open_levels(db)
    contents: dict[str, dict] = {lv.id: JSONText.load(lv.content, {}) for lv in levels}

    def text_of(lv: LevelRow) -> str:
        c = contents[lv.id]
        return " ".join(filter(None, [
            lv.target_sound, lv.pinyin, lv.title,
            c.get("representativeChar"), " ".join(c.get("tags") or []),
        ]))

    low = _plain_pinyin(query)
    results = []
    for lv in levels:
        c = contents[lv.id]
        hay = _plain_pinyin(text_of(lv))
        target_sound = lv.target_sound or ""
        score = 0
        if _plain_pinyin(target_sound) == low:
            score = 100
        elif _plain_pinyin(lv.pinyin or "") == low:
            score = 95
        elif c.get("representativeChar") == query:
            score = 90
        elif low in _plain_pinyin(lv.pinyin or "") or _plain_pinyin(lv.pinyin or "") in low:
            score = 70
        elif any(t.lower() == low for t in (c.get("tags") or [])):
            score = 65
        elif low in hay:
            score = 50
        else:
            score = _pinyin_match(low, target_sound)
        if score > 0:
            results.append((score, lv))
    results.sort(key=lambda x: (-x[0], x[1].order))
    matched = [level_summary(db, lv) for _, lv in results[:10]]
    near = []
    if not matched:
        seen: set[str] = set()
        for lv in levels:
            ts = (lv.target_sound or "")
            if ts and _plain_pinyin(ts) in low and lv.id not in seen:
                near.append(level_summary(db, lv))
                seen.add(lv.id)
            if len(near) >= 3:
                break
        if not near:   # 同层已开放前几关兜底
            for lv in levels[:3]:
                near.append(level_summary(db, lv))
    return {"results": matched, "near": near, "query": query}


def _pinyin_match(query: str, target_sound: str) -> int:
    """汉字查询 → 拼音声母/韵母映射到关卡（pypinyin）。"""
    from pypinyin import Style, pinyin

    target = _plain_pinyin(target_sound)
    if not target:
        return 0
    for ch in query:
        if not ("\u4e00" <= ch <= "\u9fff"):
            continue
        for py in pinyin(ch, style=Style.NORMAL, heteronym=False):
            s = py[0]
            initial, final = split_pinyin(s)
            if target == initial or target == final:
                return 60
            if len(target) == 1 and target in s:
                return 40
    return 0


# ---------------- 文章 ----------------

def article_categories(db: Session) -> list[dict]:
    rows = db.query(CategoryRow).order_by(CategoryRow.sort).all()
    return [{"id": r.id, "name": r.name} for r in rows]


def create_category(db: Session, *, name: str, sort: int = 0) -> dict:
    if db.query(CategoryRow).filter(CategoryRow.name == name).count():
        raise ApiError(409, "INVALID_STATE", "分类已存在")
    db.add(CategoryRow(name=name, sort=sort, created_at=now()))
    db.commit()
    return {"created": True}


def rename_category(db: Session, category_id: int, *, name: str,
                    sort: int = 0) -> dict:
    row = db.get(CategoryRow, category_id)
    if row is None:
        raise ApiError(404, "NOT_FOUND", "分类不存在")
    row.name = name
    row.sort = sort
    db.commit()
    return {"id": row.id, "name": row.name}


def delete_category(db: Session, category_id: int) -> dict:
    row = db.get(CategoryRow, category_id)
    if row is None:
        raise ApiError(404, "NOT_FOUND", "分类不存在")
    used = db.query(ArticleRow).filter(ArticleRow.category_id == category_id).count()
    if used:
        raise ApiError(409, "INVALID_STATE", f"仍有 {used} 篇文章使用该分类，请先改分类")
    db.delete(row)
    db.commit()
    return {"deleted": True}


def _category_names(db: Session, category_ids: set[int | None]) -> dict[int | None, str]:
    if not category_ids:
        return {}
    rows = db.query(CategoryRow).filter(CategoryRow.id.in_(category_ids)).all()
    names = {r.id: r.name for r in rows}
    return {cid: names.get(cid, "") for cid in category_ids}


def split_article_content(content: dict) -> dict:
    """从文章内容文档抽取列值（返回给 ArticleRow 用的字段字典）；content 被就地瘦身。"""
    return {
        "title": content.pop("title", None),
        "summary": content.pop("summary", None),
        "markdown": content.pop("markdown", None),
        "demo_media_id": content.pop("demoMediaId", None),
        "demo_text": content.pop("demoText", None),
    }


def article_full_content(a: ArticleRow) -> dict:
    """列拼回文章完整内容文档（列表/详情读回与响应一致）。"""
    content = JSONText.load(a.content, {})
    content["title"] = a.title
    content["summary"] = a.summary
    content["markdown"] = a.markdown
    content["demoMediaId"] = a.demo_media_id
    content["demoText"] = a.demo_text
    return content


def articles_list(db: Session, category: str | None = None) -> dict:
    rows = (db.query(ArticleRow).filter(ArticleRow.published.is_(True))
            .order_by(ArticleRow.updated_at.desc()).all())
    names = _category_names(db, {a.category_id for a in rows})
    out = []
    for a in rows:
        if category and names[a.category_id] != category:
            continue
        c = article_full_content(a)
        open_ids_now = {lv.id for lv in open_levels(db)}
        out.append({
            "slug": a.slug, "title": c.get("title", ""),
            "category": names[a.category_id],
            "summary": c.get("summary", ""),
            "demoMediaId": c.get("demoMediaId"),
            "relatedLevelIds": [lid for lid in (c.get("relatedLevelIds") or [])
                                if lid in open_ids_now],
        })
    return {"articles": out}


def article_detail(db: Session, slug: str) -> dict:
    a = db.get(ArticleRow, slug)
    if a is None or not a.published:
        raise ApiError(404, "NOT_FOUND", "文章不存在")
    c = article_full_content(a)
    cat = db.get(CategoryRow, a.category_id) if a.category_id else None
    open_ids_now = {lv.id for lv in open_levels(db)}
    related = [lid for lid in (c.get("relatedLevelIds") or []) if lid in open_ids_now]
    unavailable = [lid for lid in (c.get("relatedLevelIds") or []) if lid not in open_ids_now]
    return {
        "slug": a.slug,
        "title": c.get("title", ""),
        "category": cat.name if cat else "",
        "summary": c.get("summary", ""),
        "markdown": c.get("markdown", ""),
        "demo": {"mediaId": c.get("demoMediaId"), "text": c.get("demoText", "")},
        "practice": c.get("practice") or [],
        "references": c.get("references") or [],
        "relatedLevels": [{"levelId": lid, "available": True} for lid in related] + [
            {"levelId": lid, "available": False} for lid in unavailable],
    }


# ---------------- 媒体读取 ----------------

def media_publicly_readable(db: Session, media_id: str) -> MediaAssetRow | None:
    asset = db.get(MediaAssetRow, media_id)
    if asset is None or asset.deleted_at is not None:
        return None
    return asset


# ---------------- 内容完整性检查（FR-1203/1204） ----------------

def precheck_level(db: Session, content: dict) -> list[str]:
    """开放关卡的基本内容完整性检查：逐项返回缺失/非法。"""
    missing: list[str] = []
    listening = content.get("mode") == "listening"   # 听辨型关卡：不配录音检测
    if not content.get("targetSound"):
        missing.append("缺少目标音")
    practice = content.get("practice") or []
    if not practice or not all(isinstance(p, str) and p for p in practice):
        missing.append("缺少练习文案")
    art = content.get("articulation") or {}
    for m in art.get("media") or []:
        if m.get("mediaId") and not m.get("altText"):
            missing.append("构形媒体缺少替代文本")
    demos = content.get("demos") or []
    if not any(d.get("speed") == "normal" and d.get("mediaId") for d in demos):
        missing.append("缺少正常语速示范音频")
    det = content.get("detection") or {}
    if listening:
        if not content.get("quizzes"):
            missing.append("听辨型关卡缺少听辨题")
    else:
        if not det.get("promptText"):
            missing.append("缺少朗读提示词")
        if not det.get("evaluationText"):
            missing.append("缺少评测文本")
        if not det.get("evaluationPinyin"):
            missing.append("缺少评测拼音标注")
        elif det.get("evaluationText"):
            try:
                annotated_syllables(det["evaluationText"], det["evaluationPinyin"])
            except ValueError as e:
                missing.append(f"评测拼音标注无效：{e}")
        if not det.get("sampleMediaId"):
            missing.append("缺少参考示范音频")
        if not det.get("fourStepTemplates"):
            missing.append("缺少四步反馈模板")
    prof = content.get("professional") or {}
    if not prof.get("description"):
        missing.append("缺少专业与声学说明")
    # 引用的媒体必须存在且未删除（vtl-pose:/vtl-syllable: 载荷键不是媒体引用，跳过）
    all_media = _collect_media_ids(content)
    for mid in all_media:
        if mid and not mid.startswith(_PAYLOAD_MEDIA_PREFIXES):
            asset = db.get(MediaAssetRow, mid)
            if asset is None or asset.deleted_at is not None:
                missing.append(f"媒体不存在：{mid}")
    return missing


def _collect_media_ids(content: dict) -> set[str | None]:
    ids: set[str | None] = set()
    for d in content.get("demos") or []:
        ids.add(d.get("mediaId"))
    for q in content.get("quizzes") or []:
        ids.add(q.get("stimulusMediaId"))
        for o in q.get("options") or []:
            ids.add(o.get("mediaId"))
    art = content.get("articulation") or {}
    for m in art.get("media") or []:
        ids.add(m.get("mediaId"))
    det = content.get("detection") or {}
    ids.add(det.get("sampleMediaId"))
    return ids


# ---------------- 标准曲线（检测对比参考） ----------------

def _split_voiced_equal(voiced: list[list[float]], n: int) -> list[tuple[float, float]]:
    """按累计有声时长等分，音节内保留缺口并消费全部有声段。"""
    total = sum(b - a for a, b in voiced)
    if total <= 0 or n <= 0:
        return []
    per = total / n
    segments: list[tuple[float, float]] = []
    start = float(voiced[0][0])
    consumed = 0.0
    cut = 1
    for a, b in voiced:
        while cut < n and cut * per <= consumed + b - a + 1e-9:
            end = min(float(b), float(a + cut * per - consumed))
            segments.append((start, end))
            start = end
            cut += 1
        consumed += b - a
    segments.append((start, float(voiced[-1][1])))
    return segments


def _reference_region(vowel_space: dict, vowel: str) -> dict | None:
    """参考元音在参考发音人 overall 统计下的 z 空间置信区（67% 覆盖率椭圆顶点）。

    参考值须含每元音标准差与样本数（v2，见 seed._compute_speaker_baseline）；
    否则返回 None，不下发替代参考区。
    """
    from app.acoustics import vowel_stats

    overall = vowel_space.get("overall") or {}
    ref_v = vowel_space.get(vowel) or {}
    o1, o2 = overall.get("f1Std"), overall.get("f2Std")
    f1_std, f2_std = ref_v.get("f1Std"), ref_v.get("f2Std")
    n = ref_v.get("nSamples") or 0
    if not (overall.get("f1Mean") is not None and overall.get("f2Mean") is not None
            and o1 and o2 and f1_std and f2_std
            and n >= vowel_stats.MIN_ELLIPSE_SAMPLES):
        return None
    center = [
        round((ref_v["f1Mean"] - overall["f1Mean"]) / o1, 3),
        round((ref_v["f2Mean"] - overall["f2Mean"]) / o2, 3),
    ]
    # 每元音标准差换到 z 空间（除以 overall 同名标准差），协方差为对角阵
    covariance = [[(f1_std / o1) ** 2, 0.0], [0.0, (f2_std / o2) ** 2]]
    vertices = vowel_stats.confidence_ellipse(center, covariance, n)
    return {"vowel": vowel, "center": center,
            "points": [[round(float(x), 3), round(float(y), 3)] for x, y in vertices]}


def _reference_trajectory(vowel_space: dict, vowel: str) -> dict | None:
    """参考发音人复合韵母基线轨迹（seed._compute_speaker_baseline 的逐点统计）：
    参考 overall 统计 z 空间的等时均值点列。基线无该韵母轨迹统计时返回 None，
    不伪造替代参考。"""
    traj = vowel_space.get(vowel) or {}
    t, f1_z, f2_z = traj.get("t"), traj.get("f1Z"), traj.get("f2Z")
    if not (traj.get("kind") == "trajectory" and t and f1_z and f2_z
            and len(t) == len(f1_z) == len(f2_z)):
        return None
    return {"vowel": vowel,
            "points": [{"t": round(float(ti), 3), "f1": round(float(z1), 3),
                        "f2": round(float(z2), 3)}
                       for ti, z1, z2 in zip(t, f1_z, f2_z)]}


# ---------------- 六人参考范围带（tone-prototype 离散带口径） ----------------

# 逐点最少有效人数：不足则该点不下发（嘎裂断口保持断开，原型 minCount 同款）
REFERENCE_BAND_MIN_COUNT = 2


def _speaker_by_voice_code(speakers: list[ReferenceSpeakerRow],
                           voice: str) -> ReferenceSpeakerRow | None:
    """demo 声音代号（FV1…MV3）→ 参考发音人：与 seed 同口径，代号包含于登记名。"""
    for row in speakers:
        if voice in row.name:
            return row
    return None


def _aggregate_reference_band(curves: list[list[list[float | None]]],
                              n_segments: int, n_points: int) -> dict | None:
    """多发音人五度曲线（各自音域锚定）→ 逐点均值 ±1 总体标准差带。

    curves：发音人 → 音节 → 比较序列点五度值（None＝该点无效）。
    count < REFERENCE_BAND_MIN_COUNT 的点 mean/sd 置 None；全部点无效返回 None。
    """
    segments = []
    for si in range(n_segments):
        mean: list[float | None] = []
        sd: list[float | None] = []
        count: list[int] = []
        for pi in range(n_points):
            vals = [curve[si][pi] for curve in curves
                    if si < len(curve) and pi < len(curve[si])
                    and curve[si][pi] is not None]
            count.append(len(vals))
            if len(vals) < REFERENCE_BAND_MIN_COUNT:
                mean.append(None)
                sd.append(None)
            else:
                arr = np.asarray(vals, dtype=float)
                mean.append(round(float(np.mean(arr)), 3))
                sd.append(round(float(np.std(arr)), 3))   # 总体标准差（原型 groupStats 同式）
        segments.append({"mean": mean, "sd": sd, "count": count})
    if not any(v is not None for seg in segments for v in seg["mean"]):
        return None
    return {"kind": "degree_mean_sd", "points": n_points, "segments": segments}


def _compute_reference_band(db: Session, content: dict, n_segments: int) -> dict | None:
    """六位参考发音人同文朗读 → 五度离散带（各自音域锚定，tone-prototype 口径）。

    逐发音人提取 demos 音频（不调评分 Provider、不耗评测配额，音节界按有声段
    等分回退），用其本人音域折算五度，21 点比较序列逐点汇成均值 ±1 总体标准差。
    单发音人失败跳过；有效发音人不足或全部点无效返回 None，不阻断内容保存。
    """
    if n_segments <= 0:
        return None
    demos = [d for d in (content.get("demos") or []) if d.get("voice")]
    if not demos:
        return None
    from app.acoustics import f0_pipeline

    speakers = list(db.query(ReferenceSpeakerRow).all())
    curves: list[list[list[float | None]]] = []
    for demo in demos:
        speaker = _speaker_by_voice_code(speakers, demo["voice"])
        asset = db.get(MediaAssetRow, demo["mediaId"]) if demo.get("mediaId") else None
        if speaker is None or asset is None:
            continue
        path = config.DATA_DIR / asset.storage_path
        if not path.exists():
            continue
        try:
            track = f0_pipeline.extract_track(path)
            voiced = [[float(track.times[a]), float(track.times[b])]
                      for a, b in f0_pipeline._runs(np.isfinite(track.f0)) if b > a]
            bounds = _split_voiced_equal(voiced, n_segments)
            if not bounds:
                continue
            segments = f0_pipeline.process_syllables(track, bounds, speaker.f_lo, speaker.f_hi)
            points: list[list[float | None]] = []
            for seg in segments:
                pts: list[float | None] = []
                for cp in seg.get("comparisonPoints") or []:
                    degree = cp.get("degree")
                    pts.append(float(degree) if degree is not None
                               and float(cp.get("confidence") or 0.0)
                               >= f0_pipeline.ANCHOR_MIN_STRENGTH else None)
                points.append(pts)
            curves.append(points)
        except Exception:   # noqa: BLE001 单发音人失败跳过，剩余人数仍可成带
            logger.warning("参考范围带跳过发音人 %s（%s）",
                           demo["voice"], asset.id, exc_info=True)
    if len(curves) < REFERENCE_BAND_MIN_COUNT:
        return None
    return _aggregate_reference_band(curves, n_segments, f0_pipeline.COMPARISON_POINTS)


def compute_standard_curve(db: Session, content: dict) -> dict | None:
    """标准示范曲线：与用户录音同一条 F0 管线（filtered AC + 四步清洗 +
    degree 1-5 五度坐标），音域用参考
    发音人自身固定音域。音节边界优先复用同一媒体的登记时间戳，缺省按累计有声时长等分，全程
    不调评分 Provider——seed 关卡与后台保存关卡都不消耗评测配额。
    同时按 demos 的六位参考发音人计算五度离散带 referenceBand（各自音域锚定、
    逐点均值 ±1 总体标准差，tone-prototype 口径）。
    提取失败（如清辅音为主）时返回 None，该关结果页曲线对比降级为不可用，
    不阻断内容保存。"""
    det = content.get("detection") or {}
    media_id = det.get("sampleMediaId")
    speaker_id = det.get("referenceSpeakerId")
    asset = db.get(MediaAssetRow, media_id) if media_id else None
    speaker = db.get(ReferenceSpeakerRow, speaker_id) if speaker_id else None
    if asset is None or speaker is None:
        return None
    from app.acoustics import analysis as acx
    from app.acoustics import f0_pipeline

    path = config.DATA_DIR / asset.storage_path
    if not path.exists():
        return None
    try:
        track = f0_pipeline.extract_track(path)
        voiced = [[float(track.times[a]), float(track.times[b])]
                  for a, b in f0_pipeline._runs(np.isfinite(track.f0)) if b > a]
    except Exception:
        logger.warning("标准曲线计算失败：media=%s speaker=%s", media_id, speaker_id,
                       exc_info=True)
        return None
    try:   # 音节数以评测拼音标注为准（读音与声调同源，不做文本侧推断）
        n = len(annotated_syllables(det.get("evaluationText", ""),
                                    det.get("evaluationPinyin", "")))
    except ValueError:
        logger.warning("标准曲线计算跳过：评测拼音缺失或无效：media=%s", media_id)
        return None
    # 保留已登记/历史示范的音节时间戳；无时间戳时使用本地累计时长回退。
    previous_curve = content.get("standardCurve") or {}
    previous = previous_curve.get("segments", []) if previous_curve.get("sampleMediaId") == media_id else []
    bounds = [(seg["t0"], seg["t1"]) for seg in previous
              if seg.get("t0") is not None and seg.get("t1") is not None
              and 0 <= seg["t0"] < seg["t1"] <= track.duration]
    if len(bounds) != n:
        bounds = _split_voiced_equal(voiced, n) or [(0.0, track.duration)]
    segments = f0_pipeline.process_syllables(track, bounds, speaker.f_lo, speaker.f_hi)
    if not any((seg.get("quality") or {}).get("validFrames", 0) >= f0_pipeline.MIN_DRAW_RUN
               for seg in segments):
        return None
    # 参考侧（共振峰）：单韵母关与鼻韵母关下发参考元音区——参考值一律 v2（含每元音
    # 标准差），67% 覆盖率的 z 空间置信椭圆顶点，缺标准差或样本不足时不下发参考区
    # （结果侧按不可用处理，不用固定圆替代）；targetSound 不在元音空间（如鼻韵母
    # an/ang/en/eng/in/ing）时按评测拼音回退解析主元音取区；复韵母关（二合/三合，
    # 如 ai/ao/ui/iu）稳态参考区语义不成立，改下发参考发音人的基线滑动轨迹
    # （参考 z 空间等时均值点列），无统计时不下发。
    from app.acoustics.imagery.common import final_type

    reference_region = None
    reference_trajectory = None
    vowel_space = JSONText.load(speaker.vowel_space) if speaker.vowel_space else None
    target_vowel = (content.get("targetSound") or "")
    if vowel_space:
        if final_type(target_vowel) in ("diphthong", "triphthong"):
            reference_trajectory = _reference_trajectory(vowel_space, target_vowel)
        else:
            if target_vowel not in vowel_space:
                det = content.get("detection") or {}
                try:
                    entries = annotated_syllables(det.get("evaluationText") or "",
                                                  det.get("evaluationPinyin") or "")
                except ValueError:
                    entries = []
                target_vowel = main_vowel(entries[0]["plain"]) if entries else ""
            reference_region = _reference_region(vowel_space, target_vowel)
    curve = {
        "scale": "degree",
        "algorithmVersion": acx.ALGORITHM_VERSION,
        "referenceSpeakerId": speaker.id,
        "referenceRange": {"fLo": round(float(speaker.f_lo), 1),
                           "fHi": round(float(speaker.f_hi), 1)},
        "sampleMediaId": asset.id,
        "segments": segments,
    }
    if reference_region:
        curve["referenceRegion"] = reference_region
    if reference_trajectory:
        curve["referenceTrajectory"] = reference_trajectory
    band = _compute_reference_band(db, content, len(segments))
    if band:
        curve["referenceBand"] = band
    return curve


def prepare_level_content(db: Session, content: dict) -> dict:
    """保存关卡内容前补齐派生字段（标准曲线）。"""
    curve = compute_standard_curve(db, content)
    if curve is not None:
        content["standardCurve"] = curve
    else:
        content.pop("standardCurve", None)
    return content


# ---------------- 保存与开放切换（保存即生效） ----------------

def save_level(db: Session, level_id: str, content: dict, operator: str | None = None) -> dict:
    level = db.get(LevelRow, level_id)
    if level is None:
        raise ApiError(404, "NOT_FOUND", "关卡不存在")
    from app.content import review as review_uc

    review_uc.ensure_editable(level)          # 待审 / 已发布不允许改内容
    confusables = content.get("confusables")
    content = prepare_level_content(db, content)   # 标准曲线计算需要完整文档
    cols = split_level_content(content)
    for key, value in cols.items():
        setattr(level, key, value)
    _sync_confusables(db, level_id, confusables)
    level.content = JSONText.dump(content)
    level.version = (level.version or 1) + 1  # 每次内容编辑 +1，可追溯
    if operator and not level.creator:
        level.creator = operator
    level.updated_at = now()
    db.commit()
    return {"levelId": level_id, "version": level.version}


def set_level_published(db: Session, level_id: str, published: bool) -> dict:
    level = db.get(LevelRow, level_id)
    if level is None:
        raise ApiError(404, "NOT_FOUND", "关卡不存在")
    if published:
        # content JSON 已拆列存储，预检查必须用列 + 关联拼回的完整内容文档
        missing = precheck_level(db, level_full_content(db, level))
        if missing:
            raise ApiError(422, "VALIDATION_ERROR",
                           "关卡内容不完整：" + "；".join(missing),
                           data={"missing": missing})
    level.published = bool(published)
    from app.content import review as review_uc

    review_uc.sync_for_publish(level, bool(published))   # 与 review_status 保持同口径
    level.updated_at = now()
    db.commit()
    return {"levelId": level_id, "published": level.published}


def save_article(db: Session, slug: str, content: dict, *, create: bool = False) -> dict:
    # 分类按名字解析为外键；填写了不存在的分类名一律拒绝（草稿同标准）
    category_name = content.pop("category", None)
    cat = None
    if category_name:
        cat = db.query(CategoryRow).filter(CategoryRow.name == category_name).one_or_none()
        if cat is None:
            raise ApiError(422, "VALIDATION_ERROR", f"分类不存在：{category_name}")
    cols = split_article_content(content)   # 拆列存储，JSON 与列不再双写
    if create:
        slug = (slug or "").strip()
        if not slug or db.get(ArticleRow, slug) is not None:
            raise ApiError(409, "INVALID_STATE", "slug 缺失或已存在")
        db.add(ArticleRow(slug=slug, published=False, category_id=cat.id if cat else None,
                          content=JSONText.dump(content),
                          created_at=now(), updated_at=now(), **cols))
    else:
        article = db.get(ArticleRow, slug)
        if article is None:
            raise ApiError(404, "NOT_FOUND", "文章不存在")
        article.category_id = cat.id if cat else None
        for key, value in cols.items():
            setattr(article, key, value)
        article.content = JSONText.dump(content)
        article.updated_at = now()
    db.commit()
    return {"slug": slug}


def set_article_published(db: Session, slug: str, published: bool) -> dict:
    article = db.get(ArticleRow, slug)
    if article is None:
        raise ApiError(404, "NOT_FOUND", "文章不存在")
    article.published = bool(published)
    article.updated_at = now()
    db.commit()
    return {"slug": slug, "published": article.published}


def delete_article(db: Session, slug: str) -> dict:
    article = db.get(ArticleRow, slug)
    if article is None:
        raise ApiError(404, "NOT_FOUND", "文章不存在")
    db.delete(article)
    db.commit()
    return {"slug": slug}


# ---------------- 标定文本 ----------------

def get_active_calibration_text(db: Session) -> CalibrationTextRow | None:
    return (db.query(CalibrationTextRow)
            .filter(CalibrationTextRow.active.is_(True))
            .order_by(CalibrationTextRow.id.desc()).first())


def set_calibration_text(db: Session, *, text_version: str, text: str,
                         syllables: list[dict]) -> dict:
    """标定文本配置：须覆盖六个单韵母（FR-1403）；每字带拼音标注。"""
    try:
        entries = annotated_syllables("".join(s["text"] for s in syllables),
                                      "|".join(s["pinyin"] for s in syllables))
    except ValueError as e:
        raise ApiError(422, "VALIDATION_ERROR", f"标定文本拼音标注无效：{e}")
    found = {v for v in (main_vowel(e["plain"]) for e in entries) if v}
    missing = {"a", "o", "e", "i", "u", "ü"} - found
    if missing:
        raise ApiError(422, "VALIDATION_ERROR",
                       "标定文本须覆盖六个单韵母（缺 " + "、".join(sorted(missing)) + "）")
    for row in db.query(CalibrationTextRow).all():
        row.active = False
    db.add(CalibrationTextRow(text_version=text_version, text=text,
                              syllables=JSONText.dump(syllables),
                              active=True, updated_at=now()))
    db.commit()
    return {"textVersion": text_version}
