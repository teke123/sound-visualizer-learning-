# -*- coding: utf-8 -*-
"""“看得见的声音”内容种子数据（示例种子）。

本文件以 Python 字面量表为源，模块级纯函数派生；作者化文案（题目/练习/专业说明/
学习标签）按六区拆在 app/seed_content/ 分区模块，导入时合并覆盖骨架占位字段。

包含：
- LEVELS：全部关卡（L01 起编号，随内容制作逐步追加），学习顺序与六区归属由
  LEARNING_SEQUENCE / ZONE_OF 统一定义（order 与 zone 在装配时统一写入，
  关卡 id 保持稳定）：
  第 1 区 声调：ma 四声 L30–L33、二声/三声专项 L40–L41、轻声 L89（听辨型）、
    四声听辨 L90（听辨型）、单字声调综合 L91（多字 read_syllable）；
  第 2 区 单韵母：L01–L06、舌尖元音 -i L92、单韵母综合 L93（多字）；
  第 3 区 声母（按发音部位组织）：L07–L29（y/w 关的用法教学归第 5 区）、
    送气专项 L94、声母综合 L95（多字）；
  第 4 区 复韵母与鼻韵母：前鼻音 L34–L36 组、前响二合 L42–L45、韵母补全
    L46–L53（ie/üe/ui/iu/er/un/ün/ong）、后响/中响/鼻音复韵母 L96–L107
    （ia/ua/uo/iao/uai/ian/uan/üan/iang/uang/ueng/iong）、复韵母综合 L108（多字）；
  第 5 区 拼读与拼写：口语高频字 L54–L65、每声母代表字 L66–L88、整体认读
    L109（zhi chi shi ri zi ci si）/ L110（yi wu yu ye yue yuan yin yun ying）、
    单音节字词 L111（普通话水平测试第一题型口径，多字）。
  第 6 区 易混专项为易混对聚合导航，不落在新关卡上（见 _CONFUSABLE_PAIRS）。
  听辨型关卡（mode=listening）不配录音检测，以听辨题组承担本关检测环节。
- PHONEME_ARTICULATION_MEDIA：全音素发音媒体库（25 声母键 + 39 韵母键，
  由 routes_platform 经 /api/phoneme-articulation 下发，供发音库详情侧栏取用）
- GLOBAL_FOUR_STEP_FALLBACKS：四步反馈全局兜底模板
- CALIBRATION_TEXT：录音校准文本

数据约定：
- practice：纯文本字符串列表，每个元素为一句“跟着练”步骤文本。
- 多音节评测关（综合/专项/字表）的评测语料为多字组（evaluationText 以「，」分隔、
  evaluationPinyin 以「|」逐字标注）；示范音频由 seed 侧把同一发音人的逐字语料
  录音按评测顺序拼接（只用真实录音，不合成语音），标准曲线按评测拼音标注的
  音节数分段。
- VTL 发音媒体：mediaId 为前端载荷键（vtl-pose:<构型键> / vtl-syllable:<拼写拼音>），
  不指向媒体资产（交互组件不从媒体解析器取流）；构型键与音节键为任务 02/03
  烘焙索引口径（public/articulation/mandarin-vtl-jd2-index.json 与
  public/articulation/animations/index.json），键名与 src/phonology/mandarin.ts 对齐。
"""

# 关卡演示的媒体条目构造：声道剖面（vtl-profile 单帧静态构型），
# 音节拼读关另配构音动画（vtl-sequence 音节序列）。
# 塞音/塞擦音用成阻闭塞帧（pose_key 以 :closure 结尾），其余声母用稳态主构型。
def _vtl_media(pose_key: str, syllable: str | None) -> list[dict]:
    pose_suffix = "（闭塞持阻构型）" if pose_key.endswith(":closure") else ""
    media = [
        {"mediaId": f"vtl-pose:{pose_key}", "kind": "animation", "component": "vtl-profile",
         "altText": f"声道矢状面剖面：{pose_key}{pose_suffix}（VTL 引擎几何）"},
    ]
    if syllable is not None:
        media.append(
            {"mediaId": f"vtl-syllable:{syllable}", "kind": "animation", "component": "vtl-sequence",
             "altText": f"{syllable} 构音动画：VTL 声道逐帧几何，可变速播放与逐帧检视"})
    return media


# ma 拼读关（L30–L33）共用的构形内容：VTL 声道剖面与构音动画 + 三维模型
# （声调不改变构型，四关共用同一构音动作）。
# media/model3dRef 为引用键，由 seed.py 导入资产后解析成 mediaId；
# VTL 条目的 mediaId 为载荷键，直接透传。
MA_ARTICULATION = {
    "media": [
        *_vtl_media("initial:m", "ma"),
    ],
    "model3dRef": "ma_articulation_model",
}


# ---------------- 追加层关卡派生（L46–L88，占位内容） ----------------

# 内容口径与 L42–L45 相同：标题/检测语料/刺激音频为真实数据，
# 题目/练习/专业说明/四步模板沿用占位文案，随内容制作逐批替换。

_PLACEHOLDER_PRACTICE = (
    "占位练习步骤一：……",
    "占位练习步骤二：……",
    "占位练习步骤三：……",
)

# 韵母关四步模板 tag 集（同 L42–L45）；走参考区对比的关（er/un/ün/ong）
# 追加 formant_deviation（同 L34–L39 参考区口径）。
_FINAL_TEMPLATE_TAGS = (
    "low_overall_score", "final_error", "tone_error",
    "missing_syllable", "extra_syllable",
)
# 声母关四步模板 tag 集（同 L07–L29）。
_INITIAL_TEMPLATE_TAGS = (
    "low_overall_score", "initial_error", "final_error", "tone_error",
    "missing_syllable", "extra_syllable",
)
# 拼读关四步模板 tag 集（同 L30–L33，声韵调全量）。
_SYLLABLE_TEMPLATE_TAGS = (
    "low_overall_score", "initial_error", "final_error", "tone_error",
    "missing_syllable", "extra_syllable",
    "tone_shape_flat", "tone_start_high", "tone_start_low",
    "tone_rise_insufficient", "tone_fall_insufficient", "tone_end_unstable",
)


def _placeholder_templates(tags) -> list[dict]:
    return [{"tag": tag, "phenomenon": "占位现象。", "possibleCause": "占位原因。",
             "cue": "占位提示。", "practice": "占位短练习。"} for tag in tags]


def _placeholder_final_level(level_id: str, order: int, type_label: str, target: str,
                             char: str, stem: str, confusables, with_region: bool) -> dict:
    """韵母关骨架：韵母本体不标调（同 L42–L45 口径），评测语料用代表字 + 声调词干。"""
    tags = (*_FINAL_TEMPLATE_TAGS, "formant_deviation") if with_region else _FINAL_TEMPLATE_TAGS
    return {
        "id": level_id,
        "order": order,
        "layer": "final",
        "type": type_label,
        "targetSound": target,
        "pinyin": target,
        "representativeChar": char,
        "title": f"{type_label} {target}",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": list(confusables),
        "articulation": {"media": []},
        "demos": [
            {"ref": f"{level_id}_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": f"{level_id}_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": f"{level_id}-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": f"{level_id}_quiz_Q1",
                "stimulusText": f"{char} {_toned_pinyin(stem)}",
                "stimulusStem": stem,
                "explanation": "占位解析。",
            },
        ],
        "practice": list(_PLACEHOLDER_PRACTICE),
        "professional": {"description": "占位专业与声学说明。"},
        "detection": {
            "promptText": f"请自然朗读：{char}",
            "evaluationText": char,
            "evaluationPinyin": stem,
            "evaluationStem": stem,
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "final", "formants"],
            "fourStepTemplates": _placeholder_templates(tags),
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    }


def _placeholder_syllable_level(level_id: str, order: int, target: str,
                                char: str, stem: str) -> dict:
    """拼读关骨架：targetSound 为带调拼音（同 L30–L33 口径），构形由注入循环补。"""
    return {
        "id": level_id,
        "order": order,
        "layer": "syllable",
        "type": "拼读",
        "targetSound": target,
        "pinyin": target,
        "representativeChar": char,
        "title": f"拼读「{char}」",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": {"media": []},
        "demos": [
            {"ref": f"{level_id}_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": f"{level_id}_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": f"{level_id}-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": f"{level_id}_quiz_Q1",
                "stimulusText": f"{target} {char}",
                "stimulusStem": stem,
                "explanation": "占位解析。",
            },
        ],
        "practice": list(_PLACEHOLDER_PRACTICE),
        "professional": {"description": "占位专业与声学说明。"},
        "detection": {
            "promptText": f"请自然朗读：{char}",
            "evaluationText": char,
            "evaluationPinyin": stem,
            "evaluationStem": stem,
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": _placeholder_templates(_SYLLABLE_TEMPLATE_TAGS),
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    }


_TONE_MARKS = {"a": "āáǎà", "o": "ōóǒò", "e": "ēéěè",
               "i": "īíǐì", "u": "ūúǔù", "ü": "ǖǘǚǜ"}


def _toned_pinyin(stem: str) -> str:
    """语料词干（如 shi4）→ 带调拼音（如 shì），仅覆盖本节用到的音节。

    标调规则：iu/ui 简写标在末尾（jiù/huì），其余按 a/o/e/i/u/ü 优先序。
    """
    plain, tone = stem[:-1], int(stem[-1])
    if tone not in (1, 2, 3, 4):
        return plain
    if plain.endswith(("iu", "ui")):
        target = plain[-1]
    else:
        target = next((v for v in "aoeiuv" if v in plain), None)
    if target is None:
        return plain
    idx = plain.index(target)
    return plain[:idx] + _TONE_MARKS[target][tone - 1] + plain[idx + 1:]


def _placeholder_quiz(level_id: str, n: int, text: str, stem: str) -> dict:
    """骨架听辨题（作者化文案由分区内容模块合并覆盖）。"""
    return {
        "id": f"{level_id}-Q{n}",
        "prompt": "占位题干。",
        "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
        "answerIndex": 0,
        "stimulusRef": f"{level_id}_quiz_Q{n}",
        "stimulusText": text,
        "stimulusStem": stem,
        "explanation": "占位解析。",
    }


def _multi_syllable_level(level_id: str, layer: str, type_label: str, target: str, pinyin: str,
                          char: str, title: str, tags: list[str], stems: list[str],
                          chars: list[str], allowed_metrics: list[str],
                          confusables: list[str] | None = None,
                          template_tags: tuple[str, ...] = _SYLLABLE_TEMPLATE_TAGS) -> dict:
    """多音节评测关骨架（综合/专项/字表关）：评测语料为多字组，demoStems 供 seed
    逐发音人拼接示范音频，标准曲线按评测拼音标注的音节数分段。"""
    eval_text = "，".join(chars)
    return {
        "id": level_id,
        "order": 0,
        "layer": layer,
        "type": type_label,
        "targetSound": target,
        "pinyin": pinyin,
        "representativeChar": char,
        "title": title,
        "tags": tags,
        "skeletonPublic": True,
        "confusables": list(confusables or []),
        "articulation": {"media": []},
        "demos": [
            {"ref": f"{level_id}_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": f"{level_id}_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [_placeholder_quiz(level_id, 1, f"{chars[0]} {_toned_pinyin(stems[0])}", stems[0])],
        "practice": list(_PLACEHOLDER_PRACTICE),
        "professional": {"description": "占位专业与声学说明。"},
        "demoStems": list(stems),
        "demoText": eval_text,
        "detection": {
            "promptText": f"请逐字朗读：{eval_text}",
            "evaluationText": eval_text,
            "evaluationPinyin": "|".join(stems),
            "evaluationStem": stems[0],
            "sampleVoice": "male",
            "allowedMetrics": allowed_metrics,
            "fourStepTemplates": _placeholder_templates(template_tags),
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    }


def _listening_level(level_id: str, type_label: str, target: str, pinyin: str, char: str,
                     title: str, tags: list[str], demo_stem: str, demo_text: str) -> dict:
    """听辨型关卡骨架（mode=listening，只听不说）：不配录音检测，本关检测环节
    由听辨题组承担（文案由分区内容模块合并补全）；示范音频由 demoStem 提供。"""
    return {
        "id": level_id,
        "order": 0,
        "layer": "syllable",
        "type": type_label,
        "targetSound": target,
        "pinyin": pinyin,
        "representativeChar": char,
        "title": title,
        "tags": tags,
        "skeletonPublic": True,
        "mode": "listening",
        "confusables": [],
        "articulation": {"media": []},
        "demos": [
            {"ref": f"{level_id}_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": f"{level_id}_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [],
        "practice": list(_PLACEHOLDER_PRACTICE),
        "professional": {"description": "占位专业与声学说明。"},
        "demoStem": demo_stem,
        "demoText": demo_text,
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    }


# 六区改造新增的复韵母关（L96–L107）VTL 构型键与构音动画（同全音素库
# _PHONEME_FINAL_DEMO 口径：介音韵母取主元音阶段第 2 帧）。
_NEW_ZONE_FINAL_VTL = {
    "ia": ("final:ia:2", "ya"),
    "ua": ("final:ua:2", "wa"),
    "uo": ("final:uo:2", "wo"),
    "iao": ("final:iao:2", "yao"),
    "uai": ("final:uai:2", "wai"),
    "ian": ("final:ian:2", "yan"),
    "uan": ("final:uan:2", "wan"),
    "üan": ("final:van:2", "yuan"),
    "iang": ("final:iang:2", "yang"),
    "uang": ("final:uang:2", "wang"),
    "ueng": ("final:ueng:2", "weng"),
    "iong": ("final:iong:2", "yong"),
}

# 后响/中响复韵母与鼻音复韵母补全（L96–L107）。
# (target, 代表字, 评测词干, type, 易混关, 是否参考区口径)
# 鼻韵尾关（ian/uan/üan/iang/uang/ueng/iong）沿用 L34–L39 参考区口径
# （formant_deviation 模板 + 参考元音区，主元音按评测拼音回退解析）。
_NEW_ZONE_FINALS = [
    ("ia", "丫", "ya1", "复韵母", [], False),
    ("ua", "蛙", "wa1", "复韵母", [], False),
    ("uo", "窝", "wo1", "复韵母", [], False),
    ("iao", "妖", "yao1", "复韵母", [], False),
    ("uai", "歪", "wai1", "复韵母", [], False),
    ("ian", "烟", "yan1", "鼻韵母", [], True),
    ("uan", "弯", "wan1", "鼻韵母", [], True),
    ("üan", "冤", "yuan1", "鼻韵母", [], True),
    ("iang", "央", "yang1", "鼻韵母", [], True),
    ("uang", "汪", "wang1", "鼻韵母", [], True),
    ("ueng", "翁", "weng1", "鼻韵母", [], True),
    ("iong", "拥", "yong1", "鼻韵母", [], True),
]


def _append_zone_finals() -> tuple[list[dict], dict[str, tuple[str, str | None]]]:
    """派生 L96–L107 关卡条目与各自的 VTL 构型条目。"""
    levels: list[dict] = []
    vtl: dict[str, tuple[str, str | None]] = {}
    order = 96
    for target, char, stem, type_label, confusables, with_region in _NEW_ZONE_FINALS:
        level_id = f"L{order}"
        levels.append(_placeholder_final_level(
            level_id, order, type_label, target, char, stem, confusables, with_region))
        vtl[level_id] = _NEW_ZONE_FINAL_VTL[target]
        order += 1
    return levels, vtl


_ZONE_FINAL_LEVELS, _ZONE_FINAL_VTL = _append_zone_finals()

# 六区改造新增的专项与综合关（L89–L95、L109–L111）：听辨型两关（L89/L90） +
# 多字评测关。题目/练习/专业说明由分区内容模块合并补全。
_NEW_ZONE_LEVELS = [
    _listening_level("L89", "声调", "轻声", "mā·ma", "妈",
                     "轻声：又短又轻的第二字", ["声调", "轻声", "听辨"], "ma1", "妈"),
    _listening_level("L90", "声调听辨", "听辨", "mā má mǎ mà", "妈",
                     "四声听辨：只听不说", ["声调", "听辨", "四声"], "ma1", "妈"),
    _multi_syllable_level(
        "L91", "syllable", "声调综合", "四声", "mā má mǎ mà", "妈",
        "单字声调综合：妈麻马骂", ["声调", "综合", "四声"],
        ["ma1", "ma2", "ma3", "ma4"], ["妈", "麻", "马", "骂"],
        ["score", "pitch_curve", "tone"],
        template_tags=_SYLLABLE_TEMPLATE_TAGS),
    _multi_syllable_level(
        "L92", "vowel", "单韵母", "-i", "-i（zhi / zi）", "资",
        "舌尖元音 -i：zhi 和 zi 的韵母", ["单韵母", "舌尖元音", "平翘舌"],
        ["zi1"], ["资"], ["score", "pitch_curve", "final"],
        template_tags=_FINAL_TEMPLATE_TAGS),
    _multi_syllable_level(
        "L93", "vowel", "单韵母综合", "单韵母", "a o e i u ü", "啊",
        "单韵母综合：a o e i u ü", ["单韵母", "综合", "口型"],
        ["a1", "o1", "e2", "yi1", "wu1", "yu1"], ["啊", "噢", "鹅", "一", "乌", "迂"],
        ["score", "pitch_curve", "tone", "final"],
        template_tags=_FINAL_TEMPLATE_TAGS),
    _multi_syllable_level(
        "L94", "initial", "送气专项", "送气", "bà pá", "怕",
        "送气专项：一口气定区别", ["声母", "送气", "专项"],
        ["ba4", "pa4"], ["爸", "怕"], ["score", "pitch_curve", "initial"],
        template_tags=_INITIAL_TEMPLATE_TAGS),
    _multi_syllable_level(
        "L95", "initial", "声母综合", "声母", "bà dì gē jiā zhǐ zì", "爸",
        "声母综合：六个部位一串读", ["声母", "综合", "发音部位"],
        ["ba4", "di4", "ge1", "jia1", "zhi3", "zi4"],
        ["爸", "地", "哥", "家", "纸", "字"],
        ["score", "pitch_curve", "initial", "final"],
        template_tags=_INITIAL_TEMPLATE_TAGS),
    _multi_syllable_level(
        "L108", "final", "复韵母综合", "复韵母", "āi èi ǎo ōu", "爱",
        "复韵母综合：爱妹袄欧耶月", ["复韵母", "综合", "滑动"],
        ["ai1", "ei2", "ao3", "ou1", "ye1", "yue4"],
        ["爱", "妹", "袄", "欧", "耶", "月"],
        ["score", "pitch_curve", "tone", "final"],
        template_tags=_FINAL_TEMPLATE_TAGS),
    _multi_syllable_level(
        "L109", "syllable", "整体认读", "整体认读", "zhī chī shī rì zì cì sì", "知",
        "整体认读（一）：zhi chi shi ri zi ci si", ["整体认读", "平翘舌", "舌尖元音"],
        ["zhi1", "chi1", "shi1", "ri4", "zi4", "ci4", "si4"],
        ["知", "吃", "诗", "日", "字", "次", "四"],
        ["score", "pitch_curve", "initial", "final"],
        template_tags=_SYLLABLE_TEMPLATE_TAGS),
    _multi_syllable_level(
        "L110", "syllable", "整体认读", "整体认读", "yī wǔ yú yē yuè yuán yīn yún yīng", "一",
        "整体认读（二）：yi wu yu ye yue yuan yin yun ying",
        ["整体认读", "零声母", "省写规则"],
        ["yi1", "wu3", "yu2", "ye4", "yue4", "yuan2", "yin1", "yun2", "ying1"],
        ["一", "五", "鱼", "耶", "月", "圆", "因", "云", "鹰"],
        ["score", "pitch_curve", "final"],
        template_tags=_SYLLABLE_TEMPLATE_TAGS),
    _multi_syllable_level(
        "L111", "syllable", "单音节字词", "字词", "", "妈",
        "单音节字词：普通话水平测试第一题型口径", ["字词", "综合", "声韵调"],
        ["ma1", "ma2", "ma3", "ma4", "ba1", "pa4", "ta1", "di4", "ni3", "lu4",
         "ge1", "ke4", "hua1", "jia1", "qi1", "xing1", "shu1", "ri4", "zi4", "si4"],
        ["妈", "麻", "马", "骂", "八", "怕", "他", "地", "你", "路",
         "哥", "课", "花", "家", "七", "星", "书", "日", "字", "四"],
        ["score", "pitch_curve", "tone", "initial", "final"],
        template_tags=_SYLLABLE_TEMPLATE_TAGS),
]

# 韵母补全关（L46–L53）：补齐全韵母表缺口的 8 个韵母。
# (target, 代表字, 评测词干, type, 易混关, 是否参考区口径)
# 语料库无裸音节的韵母用零声母代表字词干（耶/月/威/忧/温/晕），ong 用最小音节"东"，
# er 用裸音节"耳"。ui↔ei、iu↔ou、er↔e、un↔en、ün↔in、ong↔eng 为常听混淆。
_NEW_FINALS = [
    ("ie", "耶", "ye1", "复韵母", ["L47"], False),
    ("üe", "月", "yue4", "复韵母", ["L46"], False),
    ("ui", "威", "wei1", "复韵母", ["L43"], False),
    ("iu", "忧", "you1", "复韵母", ["L45"], False),
    ("er", "耳", "er3", "特殊韵母", ["L03"], True),
    ("un", "温", "wen1", "鼻韵母", ["L36"], True),
    ("ün", "晕", "yun1", "鼻韵母", ["L38"], True),
    ("ong", "东", "dong1", "鼻韵母", ["L37"], True),
]

# 口语高频字拼读关（L54–L65）：四声均衡、覆盖单韵母/鼻韵母/复韵母多种结构。
# (代表字, 带调拼音, 评测词干, VTL 构型键)
_NEW_COMMON_SYLLABLES = [
    ("是", "shì", "shi4", "initial:sh"),
    ("我", "wǒ", "wo3", "initial:w"),
    ("不", "bù", "bu4", "initial:b:closure"),
    ("他", "tā", "ta1", "initial:t:closure"),
    ("人", "rén", "ren2", "initial:r"),
    ("在", "zài", "zai4", "initial:z:closure"),
    ("有", "yǒu", "you3", "initial:y"),
    ("中", "zhōng", "zhong1", "initial:zh:closure"),
    ("到", "dào", "dao4", "initial:d:closure"),
    ("上", "shàng", "shang4", "initial:sh"),
    ("就", "jiù", "jiu4", "initial:j:closure"),
    ("会", "huì", "hui4", "initial:h"),
]

# 声母代表字拼读关（L66–L88）：每声母一个常用字，与声母关（L07–L29）一一对应，
# 构形剖面沿用全音素库的声母构型键（塞音/塞擦音取成阻闭塞帧）。
# (代表字, 带调拼音, 评测词干, VTL 构型键)
_NEW_INITIAL_SYLLABLES = [
    ("爸", "bà", "ba4", "initial:b:closure"),
    ("怕", "pà", "pa4", "initial:p:closure"),
    ("妹", "mèi", "mei4", "initial:m"),
    ("发", "fā", "fa1", "initial:f"),
    ("地", "dì", "di4", "initial:d:closure"),
    ("题", "tí", "ti2", "initial:t:closure"),
    ("你", "nǐ", "ni3", "initial:n"),
    ("路", "lù", "lu4", "initial:l"),
    ("哥", "gē", "ge1", "initial:g:closure"),
    ("课", "kè", "ke4", "initial:k:closure"),
    ("花", "huā", "hua1", "initial:h"),
    ("家", "jiā", "jia1", "initial:j:closure"),
    ("七", "qī", "qi1", "initial:q:closure"),
    ("星", "xīng", "xing1", "initial:x"),
    ("纸", "zhǐ", "zhi3", "initial:zh:closure"),
    ("茶", "chá", "cha2", "initial:ch:closure"),
    ("书", "shū", "shu1", "initial:sh"),
    ("日", "rì", "ri4", "initial:r"),
    ("字", "zì", "zi4", "initial:z:closure"),
    ("菜", "cài", "cai4", "initial:c:closure"),
    ("四", "sì", "si4", "initial:s"),
    ("一", "yī", "yi1", "initial:y"),
    ("蛙", "wā", "wa1", "initial:w"),
]

# 韵母关的 VTL 构型键与构音动画（同全音素库 _PHONEME_FINAL_DEMO 口径：
# 介音韵母取主元音阶段第 2 帧；er 无段间过渡不配动画；ong 用最小音节 hong）。
_NEW_FINAL_VTL = {
    "ie": ("final:ie:2", "ye"),
    "üe": ("final:ve:2", "yue"),
    "ui": ("final:uei:2", "wei"),
    "iu": ("final:iou:2", "you"),
    "er": ("final:er:1", None),
    "un": ("final:uen:2", "wen"),
    "ün": ("final:vn:1", "yun"),
    "ong": ("final:ong:1", "hong"),
}


def _append_level_batch() -> tuple[list[dict], dict[str, tuple[str, str | None]]]:
    """派生 L46–L88 关卡条目与各自的 VTL 构型条目（关卡 id 从 46 起连续编号）。"""
    levels: list[dict] = []
    vtl: dict[str, tuple[str, str | None]] = {}
    order = 46
    for target, char, stem, type_label, confusables, with_region in _NEW_FINALS:
        level_id = f"L{order:02d}"
        levels.append(_placeholder_final_level(
            level_id, order, type_label, target, char, stem, confusables, with_region))
        vtl[level_id] = _NEW_FINAL_VTL[target]
        order += 1
    for char, toned, stem, pose in _NEW_COMMON_SYLLABLES:
        level_id = f"L{order:02d}"
        levels.append(_placeholder_syllable_level(level_id, order, toned, char, stem))
        vtl[level_id] = (pose, stem[:-1])
        order += 1
    for char, toned, stem, pose in _NEW_INITIAL_SYLLABLES:
        level_id = f"L{order:02d}"
        levels.append(_placeholder_syllable_level(level_id, order, toned, char, stem))
        vtl[level_id] = (pose, stem[:-1])
        order += 1
    return levels, vtl


_APPENDED_LEVELS, _APPENDED_VTL = _append_level_batch()

LEVELS = [
    {
        "id": "L01",
        "order": 1,
        "layer": "vowel",
        "type": "单韵母",
        "targetSound": "a",
        "pinyin": "a",
        "representativeChar": "啊",
        "title": "单韵母 a",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L01_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L01_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L01-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L01_quiz_Q1",
                "stimulusText": "a",
                "stimulusStem": "a1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：啊",
            "evaluationText": "啊",
            "evaluationPinyin": "a1",
            "evaluationStem": "a1",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "final", "formants"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "formant_deviation", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L02",
        "order": 2,
        "layer": "vowel",
        "type": "单韵母",
        "targetSound": "o",
        "pinyin": "o",
        "representativeChar": "噢",
        "title": "单韵母 o",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L02_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L02_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L02-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L02_quiz_Q1",
                "stimulusText": "o",
                "stimulusStem": "o1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：噢",
            "evaluationText": "噢",
            "evaluationPinyin": "o1",
            "evaluationStem": "o1",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "final", "formants"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "formant_deviation", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L03",
        "order": 3,
        "layer": "vowel",
        "type": "单韵母",
        "targetSound": "e",
        "pinyin": "e",
        "representativeChar": "鹅",
        "title": "单韵母 e",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": ["L50"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L03_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L03_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L03-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L03_quiz_Q1",
                "stimulusText": "e",
                "stimulusStem": "e1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：鹅",
            "evaluationText": "鹅",
            "evaluationPinyin": "e2",
            "evaluationStem": "e2",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "final", "formants"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "formant_deviation", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L04",
        "order": 4,
        "layer": "vowel",
        "type": "单韵母",
        "targetSound": "i",
        "pinyin": "i",
        "representativeChar": "一",
        "title": "单韵母 i",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L04_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L04_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L04-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L04_quiz_Q1",
                "stimulusText": "i",
                "stimulusStem": "yi1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：一",
            "evaluationText": "一",
            "evaluationPinyin": "yi1",
            "evaluationStem": "yi1",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "final", "formants"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "formant_deviation", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L05",
        "order": 5,
        "layer": "vowel",
        "type": "单韵母",
        "targetSound": "u",
        "pinyin": "u",
        "representativeChar": "乌",
        "title": "单韵母 u",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": ["L06"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L05_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L05_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L05-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L05_quiz_Q1",
                "stimulusText": "u",
                "stimulusStem": "wu1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：乌",
            "evaluationText": "乌",
            "evaluationPinyin": "wu1",
            "evaluationStem": "wu1",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "final", "formants"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "formant_deviation", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L06",
        "order": 6,
        "layer": "vowel",
        "type": "单韵母",
        "targetSound": "ü",
        "pinyin": "ü",
        "representativeChar": "迂",
        "title": "单韵母 ü",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": ["L05"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L06_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L06_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L06-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L06_quiz_Q1",
                "stimulusText": "ü",
                "stimulusStem": "yu1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：迂",
            "evaluationText": "迂",
            "evaluationPinyin": "yu1",
            "evaluationStem": "yu1",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "final", "formants"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "formant_deviation", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L07",
        "order": 7,
        "layer": "initial",
        "type": "声母",
        "targetSound": "b",
        "pinyin": "b",
        "representativeChar": "波",
        "title": "声母 b",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": ["L08"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L07_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L07_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L07-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L07_quiz_Q1",
                "stimulusText": "波 bō",
                "stimulusStem": "bo1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：波",
            "evaluationText": "波",
            "evaluationPinyin": "bo1",
            "evaluationStem": "bo1",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L08",
        "order": 8,
        "layer": "initial",
        "type": "声母",
        "targetSound": "p",
        "pinyin": "p",
        "representativeChar": "坡",
        "title": "声母 p",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": ["L07"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L08_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L08_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L08-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L08_quiz_Q1",
                "stimulusText": "坡 pō",
                "stimulusStem": "po1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：坡",
            "evaluationText": "坡",
            "evaluationPinyin": "po1",
            "evaluationStem": "po1",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L09",
        "order": 9,
        "layer": "initial",
        "type": "声母",
        "targetSound": "m",
        "pinyin": "m",
        "representativeChar": "摸",
        "title": "声母 m",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L09_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L09_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L09-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L09_quiz_Q1",
                "stimulusText": "妈 mā",
                "stimulusStem": "ma1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：摸",
            "evaluationText": "摸",
            "evaluationPinyin": "mo1",
            "evaluationStem": "mo1",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L10",
        "order": 10,
        "layer": "initial",
        "type": "声母",
        "targetSound": "f",
        "pinyin": "f",
        "representativeChar": "佛",
        "title": "声母 f",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L10_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L10_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L10-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L10_quiz_Q1",
                "stimulusText": "发 fā",
                "stimulusStem": "fa1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：佛",
            "evaluationText": "佛",
            "evaluationPinyin": "fo2",
            "evaluationStem": "fo2",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L11",
        "order": 11,
        "layer": "initial",
        "type": "声母",
        "targetSound": "d",
        "pinyin": "d",
        "representativeChar": "得",
        "title": "声母 d",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L11_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L11_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L11-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L11_quiz_Q1",
                "stimulusText": "低 dī",
                "stimulusStem": "di1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：得",
            "evaluationText": "得",
            "evaluationPinyin": "de2",
            "evaluationStem": "de2",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L12",
        "order": 12,
        "layer": "initial",
        "type": "声母",
        "targetSound": "t",
        "pinyin": "t",
        "representativeChar": "特",
        "title": "声母 t",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L12_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L12_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L12-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L12_quiz_Q1",
                "stimulusText": "踢 tī",
                "stimulusStem": "ti1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：特",
            "evaluationText": "特",
            "evaluationPinyin": "te4",
            "evaluationStem": "te4",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L13",
        "order": 13,
        "layer": "initial",
        "type": "声母",
        "targetSound": "n",
        "pinyin": "n",
        "representativeChar": "讷",
        "title": "声母 n",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": ["L14"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L13_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L13_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L13-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L13_quiz_Q1",
                "stimulusText": "男 nán",
                "stimulusStem": "nan2",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：讷",
            "evaluationText": "讷",
            "evaluationPinyin": "ne4",
            "evaluationStem": "ne4",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L14",
        "order": 14,
        "layer": "initial",
        "type": "声母",
        "targetSound": "l",
        "pinyin": "l",
        "representativeChar": "勒",
        "title": "声母 l",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": ["L13"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L14_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L14_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L14-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L14_quiz_Q1",
                "stimulusText": "兰 lán",
                "stimulusStem": "lan2",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：勒",
            "evaluationText": "勒",
            "evaluationPinyin": "le4",
            "evaluationStem": "le4",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L15",
        "order": 15,
        "layer": "initial",
        "type": "声母",
        "targetSound": "g",
        "pinyin": "g",
        "representativeChar": "哥",
        "title": "声母 g",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L15_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L15_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L15-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L15_quiz_Q1",
                "stimulusText": "哥 gē",
                "stimulusStem": "ge1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：哥",
            "evaluationText": "哥",
            "evaluationPinyin": "ge1",
            "evaluationStem": "ge1",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L16",
        "order": 16,
        "layer": "initial",
        "type": "声母",
        "targetSound": "k",
        "pinyin": "k",
        "representativeChar": "科",
        "title": "声母 k",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L16_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L16_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L16-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L16_quiz_Q1",
                "stimulusText": "科 kē",
                "stimulusStem": "ke1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：科",
            "evaluationText": "科",
            "evaluationPinyin": "ke1",
            "evaluationStem": "ke1",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L17",
        "order": 17,
        "layer": "initial",
        "type": "声母",
        "targetSound": "h",
        "pinyin": "h",
        "representativeChar": "喝",
        "title": "声母 h",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L17_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L17_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L17-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L17_quiz_Q1",
                "stimulusText": "花 huā",
                "stimulusStem": "hua1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：喝",
            "evaluationText": "喝",
            "evaluationPinyin": "he1",
            "evaluationStem": "he1",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L18",
        "order": 18,
        "layer": "initial",
        "type": "声母",
        "targetSound": "j",
        "pinyin": "j",
        "representativeChar": "鸡",
        "title": "声母 j",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L18_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L18_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L18-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L18_quiz_Q1",
                "stimulusText": "鸡 jī",
                "stimulusStem": "ji1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：鸡",
            "evaluationText": "鸡",
            "evaluationPinyin": "ji1",
            "evaluationStem": "ji1",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L19",
        "order": 19,
        "layer": "initial",
        "type": "声母",
        "targetSound": "q",
        "pinyin": "q",
        "representativeChar": "七",
        "title": "声母 q",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L19_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L19_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L19-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L19_quiz_Q1",
                "stimulusText": "七 qī",
                "stimulusStem": "qi1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：七",
            "evaluationText": "七",
            "evaluationPinyin": "qi1",
            "evaluationStem": "qi1",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L20",
        "order": 20,
        "layer": "initial",
        "type": "声母",
        "targetSound": "x",
        "pinyin": "x",
        "representativeChar": "西",
        "title": "声母 x",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L20_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L20_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L20-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L20_quiz_Q1",
                "stimulusText": "西 xī",
                "stimulusStem": "xi1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：西",
            "evaluationText": "西",
            "evaluationPinyin": "xi1",
            "evaluationStem": "xi1",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L21",
        "order": 21,
        "layer": "initial",
        "type": "声母",
        "targetSound": "zh",
        "pinyin": "zh",
        "representativeChar": "知",
        "title": "声母 zh",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": ["L25"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L21_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L21_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L21-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L21_quiz_Q1",
                "stimulusText": "知 zhī",
                "stimulusStem": "zhi1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：知",
            "evaluationText": "知",
            "evaluationPinyin": "zhi1",
            "evaluationStem": "zhi1",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L22",
        "order": 22,
        "layer": "initial",
        "type": "声母",
        "targetSound": "ch",
        "pinyin": "ch",
        "representativeChar": "吃",
        "title": "声母 ch",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": ["L26"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L22_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L22_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L22-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L22_quiz_Q1",
                "stimulusText": "吃 chī",
                "stimulusStem": "chi1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：吃",
            "evaluationText": "吃",
            "evaluationPinyin": "chi1",
            "evaluationStem": "chi1",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L23",
        "order": 23,
        "layer": "initial",
        "type": "声母",
        "targetSound": "sh",
        "pinyin": "sh",
        "representativeChar": "诗",
        "title": "声母 sh",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": ["L27"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L23_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L23_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L23-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L23_quiz_Q1",
                "stimulusText": "诗 shī",
                "stimulusStem": "shi1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：诗",
            "evaluationText": "诗",
            "evaluationPinyin": "shi1",
            "evaluationStem": "shi1",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L24",
        "order": 24,
        "layer": "initial",
        "type": "声母",
        "targetSound": "r",
        "pinyin": "r",
        "representativeChar": "日",
        "title": "声母 r",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L24_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L24_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L24-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L24_quiz_Q1",
                "stimulusText": "热 rè",
                "stimulusStem": "re4",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：日",
            "evaluationText": "日",
            "evaluationPinyin": "ri4",
            "evaluationStem": "ri4",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L25",
        "order": 25,
        "layer": "initial",
        "type": "声母",
        "targetSound": "z",
        "pinyin": "z",
        "representativeChar": "资",
        "title": "声母 z",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": ["L21"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L25_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L25_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L25-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L25_quiz_Q1",
                "stimulusText": "资 zī",
                "stimulusStem": "zi1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：资",
            "evaluationText": "资",
            "evaluationPinyin": "zi1",
            "evaluationStem": "zi1",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L26",
        "order": 26,
        "layer": "initial",
        "type": "声母",
        "targetSound": "c",
        "pinyin": "c",
        "representativeChar": "次",
        "title": "声母 c",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": ["L22"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L26_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L26_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L26-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L26_quiz_Q1",
                "stimulusText": "次 cì",
                "stimulusStem": "ci4",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：次",
            "evaluationText": "次",
            "evaluationPinyin": "ci4",
            "evaluationStem": "ci4",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L27",
        "order": 27,
        "layer": "initial",
        "type": "声母",
        "targetSound": "s",
        "pinyin": "s",
        "representativeChar": "思",
        "title": "声母 s",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": ["L23"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L27_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L27_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L27-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L27_quiz_Q1",
                "stimulusText": "思 sī",
                "stimulusStem": "si1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：思",
            "evaluationText": "思",
            "evaluationPinyin": "si1",
            "evaluationStem": "si1",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L28",
        "order": 28,
        "layer": "initial",
        "type": "声母",
        "targetSound": "y",
        "pinyin": "y",
        "representativeChar": "医",
        "title": "声母 y",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L28_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L28_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L28-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L28_quiz_Q1",
                "stimulusText": "衣 yī",
                "stimulusStem": "yi1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：医",
            "evaluationText": "医",
            "evaluationPinyin": "yi1",
            "evaluationStem": "yi1",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L29",
        "order": 29,
        "layer": "initial",
        "type": "声母",
        "targetSound": "w",
        "pinyin": "w",
        "representativeChar": "乌",
        "title": "声母 w",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L29_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L29_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L29-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L29_quiz_Q1",
                "stimulusText": "乌 wū",
                "stimulusStem": "wu1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：乌",
            "evaluationText": "乌",
            "evaluationPinyin": "wu1",
            "evaluationStem": "wu1",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L34",
        "order": 34,
        "layer": "final",
        "type": "鼻韵母",
        "targetSound": "an",
        "pinyin": "an",
        "representativeChar": "安",
        "title": "鼻韵母 an",
        "tags": ["韵母", "鼻韵母", "前后鼻音"],
        "skeletonPublic": True,
        "confusables": ["L35"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L34_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L34_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L34-Q1",
                "prompt": "读「帮」时，韵尾收在哪里？",
                "options": [{"text": "舌尖轻贴上齿龈"}, {"text": "舌后部抬向软腭"}],
                "answerIndex": 1,
                "stimulusRef": "L34_quiz_Q1",
                "stimulusText": "帮",
                "stimulusStem": "bang1",
                "explanation": "ang 的韵尾是 ng，收在舌根（舌后部抬向软腭）；an 的韵尾是 n，收在舌尖上齿龈。",
            },
        ],
        "practice": [
            "先听 an 和 ang 的同声调示范：「班—帮」「单—当」，注意两个收尾的位置差别。",
            "慢读「班—帮」三次，再读「单—当」三次，每读完一个字就停住，不要连着拖。",
            "录一遍「班、帮、单、当」，回听这四个字的收尾，确认 an 收舌尖、ang 收舌根。",
        ],
        "professional": {
            "description": "an 与 ang 的区别在鼻音韵尾：an 以舌尖鼻音 n 收尾，成阻部位在舌尖与上齿龈，共振峰过渡较短；ang 以舌根鼻音 ng 收尾，成阻部位在舌根与软腭，F2 下降更明显、鼻音段更长。两关主元音相同，辨析主要靠韵尾的时长与共振峰走向。",
        },
        "detection": {
            "promptText": "请朗读：安；收尾用前鼻音 n，舌尖轻贴上齿龈（练习时可连读「班、帮、单、当」）。",
            "evaluationText": "安",
            "evaluationPinyin": "an1",
            "evaluationStem": "an1",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "final", "formants"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "整体读音偏差较大，前后鼻音区分不稳定。", "possibleCause": "韵尾位置未固定：an 收舌尖、ang 收舌根，两套收尾混用。", "cue": "先只练收尾：读完字后保持鼻音，不要补一个元音。", "practice": "慢读「班—帮」两遍，每字后停顿一秒。"},
                {"tag": "final_error", "phenomenon": "韵尾听起来像另一个字：帮读得接近班，或班读得接近帮。", "possibleCause": "韵尾成阻部位不对：该收舌根时收了舌尖，或相反。", "cue": "听「班—帮」这一对，注意第二个字的收尾在口腔后部。", "practice": "跟读「帮—班」两遍，再录一次对照。"},
                {"tag": "tone_error", "phenomenon": "声调与示范不一致，前后鼻音的对比被声调盖住。", "possibleCause": "注意力放在韵尾，忽略了同声调对比这一前提。", "cue": "同声调才听得出韵尾差别。", "practice": "用一声读「班—帮」三遍，保持音高一致。"},
                {"tag": "missing_syllable", "phenomenon": "没有读到本关的目标字。", "possibleCause": "开始录音时漏读或声音太轻。", "cue": "等录音开始后，完整读出提示里的一个字。", "practice": "先听一遍示范，再录一次目标字。"},
                {"tag": "extra_syllable", "phenomenon": "字尾多带出一个元音，收尾不干净。", "possibleCause": "收尾时口腔打开，鼻音后补了元音。", "cue": "收尾时保持鼻音，不要再张嘴。", "practice": "单读「帮」三次，每次收尾停住不补音。"},
                {"tag": "formant_deviation", "phenomenon": "元音共振峰位置偏离目标区域。", "possibleCause": "开口度与舌位不稳定，主元音变形。", "cue": "先稳定 a 的开口度（约两指宽），再谈韵尾。", "practice": "先读「啊」三遍，再读「班—帮」。"},
            ],
        },
        "author": "C 胡鹏伟（内容：I 吴逸然；素材：K 孙悠杨）",
        "license": "真人标准音节语料库授权",
        "changeNote": "2.0 / V2-AC06 新增前后鼻韵母关（an/ang）",
    },
    {
        "id": "L35",
        "order": 35,
        "layer": "final",
        "type": "鼻韵母",
        "targetSound": "ang",
        "pinyin": "ang",
        "representativeChar": "昂",
        "title": "鼻韵母 ang",
        "tags": ["韵母", "鼻韵母", "前后鼻音"],
        "skeletonPublic": True,
        "confusables": ["L34"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L35_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L35_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L35-Q1",
                "prompt": "读「帮」时，韵尾收在哪里？",
                "options": [{"text": "舌尖轻贴上齿龈"}, {"text": "舌后部抬向软腭"}],
                "answerIndex": 1,
                "stimulusRef": "L35_quiz_Q1",
                "stimulusText": "帮",
                "stimulusStem": "bang1",
                "explanation": "ang 的韵尾是 ng，收在舌根（舌后部抬向软腭）；an 的韵尾是 n，收在舌尖上齿龈。",
            },
        ],
        "practice": [
            "先听 an 和 ang 的同声调示范：「班—帮」「单—当」，注意两个收尾的位置差别。",
            "慢读「班—帮」三次，再读「单—当」三次，每读完一个字就停住，不要连着拖。",
            "录一遍「班、帮、单、当」，回听这四个字的收尾，确认 an 收舌尖、ang 收舌根。",
        ],
        "professional": {
            "description": "an 与 ang 的区别在鼻音韵尾：an 以舌尖鼻音 n 收尾，成阻部位在舌尖与上齿龈，共振峰过渡较短；ang 以舌根鼻音 ng 收尾，成阻部位在舌根与软腭，F2 下降更明显、鼻音段更长。两关主元音相同，辨析主要靠韵尾的时长与共振峰走向。",
        },
        "detection": {
            "promptText": "请自然朗读：昂。收尾时舌后部抬向软腭，保留 ng 鼻音。",
            "evaluationText": "昂",
            "evaluationPinyin": "ang2",
            "evaluationStem": "ang2",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "final", "formants"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "整体读音偏差较大，前后鼻音区分不稳定。", "possibleCause": "韵尾位置未固定：an 收舌尖、ang 收舌根，两套收尾混用。", "cue": "先只练收尾：读完字后保持鼻音，不要补一个元音。", "practice": "慢读「班—帮」两遍，每字后停顿一秒。"},
                {"tag": "final_error", "phenomenon": "韵尾听起来像另一个字：帮读得接近班，或班读得接近帮。", "possibleCause": "韵尾成阻部位不对：该收舌根时收了舌尖，或相反。", "cue": "听「班—帮」这一对，注意第二个字的收尾在口腔后部。", "practice": "跟读「帮—班」两遍，再录一次对照。"},
                {"tag": "tone_error", "phenomenon": "声调与示范不一致，前后鼻音的对比被声调盖住。", "possibleCause": "注意力放在韵尾，忽略了同声调对比这一前提。", "cue": "同声调才听得出韵尾差别。", "practice": "用一声读「班—帮」三遍，保持音高一致。"},
                {"tag": "missing_syllable", "phenomenon": "没有读到本关的目标字。", "possibleCause": "开始录音时漏读或声音太轻。", "cue": "等录音开始后，完整读出提示里的一个字。", "practice": "先听一遍示范，再录一次目标字。"},
                {"tag": "extra_syllable", "phenomenon": "字尾多带出一个元音，收尾不干净。", "possibleCause": "收尾时口腔打开，鼻音后补了元音。", "cue": "收尾时保持鼻音，不要再张嘴。", "practice": "单读「帮」三次，每次收尾停住不补音。"},
                {"tag": "formant_deviation", "phenomenon": "元音共振峰位置偏离目标区域。", "possibleCause": "开口度与舌位不稳定，主元音变形。", "cue": "先稳定 a 的开口度（约两指宽），再谈韵尾。", "practice": "先读「啊」三遍，再读「班—帮」。"},
            ],
        },
        "author": "C 胡鹏伟（内容：I 吴逸然；素材：K 孙悠杨）",
        "license": "真人标准音节语料库授权",
        "changeNote": "2.0 / V2-AC06 新增前后鼻韵母关（an/ang）",
    },
    {
        "id": "L36",
        "order": 36,
        "layer": "final",
        "type": "鼻韵母",
        "targetSound": "en",
        "pinyin": "en",
        "representativeChar": "恩",
        "title": "鼻韵母 en",
        "tags": ["韵母", "鼻韵母", "前后鼻音"],
        "skeletonPublic": True,
        "confusables": ["L37", "L51"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L36_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L36_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L36-Q1",
                "prompt": "读「风」时，韵尾收在哪里？",
                "options": [{"text": "舌尖轻贴上齿龈"}, {"text": "舌后部抬向软腭"}],
                "answerIndex": 1,
                "stimulusRef": "L36_quiz_Q1",
                "stimulusText": "风",
                "stimulusStem": "feng1",
                "explanation": "eng 的韵尾是 ng，收在舌根；en 的韵尾是 n，收在舌尖上齿龈。",
            },
        ],
        "practice": [
            "先听 en 和 eng 的同声调示范：「分—风」「真—争」，注意两个收尾。",
            "慢读「分—风」三次，再读「真—争」三次，保持每对字的声调一致。",
            "录一遍「分、风、真、争」，回听四个字是否分得清。",
        ],
        "professional": {
            "description": "en 与 eng 的区别同样在鼻音韵尾：en 以舌尖鼻音 n 收尾，舌位靠前，共振峰过渡较短；eng 以舌根鼻音 ng 收尾，舌位靠后，主元音略后移，F2 下降幅度更大。两者声母相同时（如分/风、真/争），辨析信息几乎全部落在韵尾上。",
        },
        "detection": {
            "promptText": "请朗读：恩；收尾用前鼻音 n，舌尖轻贴上齿龈（练习时可连读「分、风、真、争」）。",
            "evaluationText": "恩",
            "evaluationPinyin": "en1",
            "evaluationStem": "en1",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "final", "formants"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "整体读音偏差较大，en 与 eng 的收尾不稳。", "possibleCause": "韵尾位置未固定：en 收舌尖、eng 收舌根，两套收尾混用。", "cue": "先只练收尾：读完字后保持鼻音，不要补元音。", "practice": "慢读「分—风」两遍，每字后停顿一秒。"},
                {"tag": "final_error", "phenomenon": "韵尾听起来像另一个字：风读得接近分，或分读得接近风。", "possibleCause": "韵尾成阻部位不对：该收舌根时收了舌尖，或相反。", "cue": "听「分—风」这一对，注意第二个字的收尾更靠后。", "practice": "跟读「风—分」两遍，再录一次对照。"},
                {"tag": "tone_error", "phenomenon": "声调与示范不一致，前后鼻音对比被声调盖住。", "possibleCause": "注意力放在韵尾，忽略了同声调对比这一前提。", "cue": "同声调才听得出韵尾差别。", "practice": "用一声读「分—风」三遍，保持音高一致。"},
                {"tag": "missing_syllable", "phenomenon": "没有读到本关的目标字。", "possibleCause": "开始录音时漏读或声音太轻。", "cue": "等录音开始后，完整读出提示里的一个字。", "practice": "先听一遍示范，再录一次目标字。"},
                {"tag": "extra_syllable", "phenomenon": "字尾多带出一个元音，收尾不干净。", "possibleCause": "收尾时口腔打开，鼻音后补了元音。", "cue": "收尾时保持鼻音，不要再张嘴。", "practice": "单读「风」三次，每次收尾停住不补音。"},
                {"tag": "formant_deviation", "phenomenon": "元音共振峰位置偏离目标区域。", "possibleCause": "主元音 e 的舌位不稳定，开口度偏大或偏小。", "cue": "先稳定 e 的舌位（舌面中部抬起），再谈韵尾。", "practice": "先读「鹅」三遍，再读「分—风」。"},
            ],
        },
        "author": "C 胡鹏伟（内容：I 吴逸然；素材：K 孙悠杨）",
        "license": "真人标准音节语料库授权",
        "changeNote": "2.0 / V2-AC06 新增前后鼻韵母关（en/eng）",
    },
    {
        "id": "L37",
        "order": 37,
        "layer": "final",
        "type": "鼻韵母",
        "targetSound": "eng",
        "pinyin": "eng",
        "representativeChar": "鞥",
        "title": "鼻韵母 eng",
        "tags": ["韵母", "鼻韵母", "前后鼻音"],
        "skeletonPublic": True,
        "confusables": ["L36", "L53"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L37_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L37_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L37-Q1",
                "prompt": "读「风」时，韵尾收在哪里？",
                "options": [{"text": "舌尖轻贴上齿龈"}, {"text": "舌后部抬向软腭"}],
                "answerIndex": 1,
                "stimulusRef": "L37_quiz_Q1",
                "stimulusText": "风",
                "stimulusStem": "feng1",
                "explanation": "eng 的韵尾是 ng，收在舌根；en 的韵尾是 n，收在舌尖上齿龈。",
            },
        ],
        "practice": [
            "先听 en 和 eng 的同声调示范：「分—风」「真—争」，注意两个收尾。",
            "慢读「分—风」三次，再读「真—争」三次，保持每对字的声调一致。",
            "录一遍「分、风、真、争」，回听四个字是否分得清。",
        ],
        "professional": {
            "description": "en 与 eng 的区别同样在鼻音韵尾：en 以舌尖鼻音 n 收尾，舌位靠前，共振峰过渡较短；eng 以舌根鼻音 ng 收尾，舌位靠后，主元音略后移，F2 下降幅度更大。两者声母相同时（如分/风、真/争），辨析信息几乎全部落在韵尾上。",
        },
        "detection": {
            "promptText": "请自然朗读：鞥。收尾时舌后部抬向软腭，保留 ng 鼻音。",
            "evaluationText": "鞥",
            "evaluationPinyin": "eng1",
            "evaluationStem": "eng1",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "final", "formants"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "整体读音偏差较大，en 与 eng 的收尾不稳。", "possibleCause": "韵尾位置未固定：en 收舌尖、eng 收舌根，两套收尾混用。", "cue": "先只练收尾：读完字后保持鼻音，不要补元音。", "practice": "慢读「分—风」两遍，每字后停顿一秒。"},
                {"tag": "final_error", "phenomenon": "韵尾听起来像另一个字：风读得接近分，或分读得接近风。", "possibleCause": "韵尾成阻部位不对：该收舌根时收了舌尖，或相反。", "cue": "听「分—风」这一对，注意第二个字的收尾更靠后。", "practice": "跟读「风—分」两遍，再录一次对照。"},
                {"tag": "tone_error", "phenomenon": "声调与示范不一致，前后鼻音对比被声调盖住。", "possibleCause": "注意力放在韵尾，忽略了同声调对比这一前提。", "cue": "同声调才听得出韵尾差别。", "practice": "用一声读「分—风」三遍，保持音高一致。"},
                {"tag": "missing_syllable", "phenomenon": "没有读到本关的目标字。", "possibleCause": "开始录音时漏读或声音太轻。", "cue": "等录音开始后，完整读出提示里的一个字。", "practice": "先听一遍示范，再录一次目标字。"},
                {"tag": "extra_syllable", "phenomenon": "字尾多带出一个元音，收尾不干净。", "possibleCause": "收尾时口腔打开，鼻音后补了元音。", "cue": "收尾时保持鼻音，不要再张嘴。", "practice": "单读「风」三次，每次收尾停住不补音。"},
                {"tag": "formant_deviation", "phenomenon": "元音共振峰位置偏离目标区域。", "possibleCause": "主元音 e 的舌位不稳定，开口度偏大或偏小。", "cue": "先稳定 e 的舌位（舌面中部抬起），再谈韵尾。", "practice": "先读「鹅」三遍，再读「分—风」。"},
            ],
        },
        "author": "C 胡鹏伟（内容：I 吴逸然；素材：K 孙悠杨）",
        "license": "真人标准音节语料库授权",
        "changeNote": "2.0 / V2-AC06 新增前后鼻韵母关（en/eng）",
    },
    {
        "id": "L38",
        "order": 38,
        "layer": "final",
        "type": "鼻韵母",
        "targetSound": "in",
        "pinyin": "in",
        "representativeChar": "音",
        "title": "鼻韵母 in",
        "tags": ["韵母", "鼻韵母", "前鼻音"],
        "skeletonPublic": True,
        "confusables": ["L39", "L52"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L38_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L38_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L38-Q1",
                "prompt": "读「音」时，韵尾收在哪里？",
                "options": [{"text": "舌尖轻贴上齿龈"}, {"text": "舌后部抬向软腭"}],
                "answerIndex": 0,
                "stimulusRef": "L38_quiz_Q1",
                "stimulusText": "音",
                "stimulusStem": "yin1",
                "explanation": "in 的韵尾是前鼻音 n，舌尖轻贴上齿龈；ing 的韵尾是 ng，收在舌根。",
            },
        ],
        "practice": [
            "先在同一个口型下读「音 yīn、心 xīn、林 lín、金 jīn」，每个字用舌尖轻收 n。",
            "逐组练习对照词。心 xīn—星 xīng、林 lín—灵 líng、金 jīn—京 jīng、亲 qīn—青 qīng。同一组保持声调一致，听清韵尾后再跟读。",
            "录一遍「音」。回听时留意鼻音是否拖长、收尾是否太重，或是否读成了「英」。",
        ],
        "professional": {
            "description": "in 是前鼻韵母。发 i 时舌位高而前，嘴唇自然扁平。舌尖轻抵上齿龈，用 n 收尾。如果鼻化过多，或舌后部提前抬起，容易混成 ing。收尾轻而短，避免把 n 压得过重。",
        },
        "detection": {
            "promptText": "请朗读「音」（yīn）。发完 i 后舌尖轻抵上齿龈，用 n 收尾。",
            "evaluationText": "音",
            "evaluationPinyin": "yin1",
            "evaluationStem": "yin1",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "final", "formants"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "整体读音偏差较大，前鼻音收尾不稳定。", "possibleCause": "韵尾位置未固定：in 应收舌尖，实际收到了舌根。", "cue": "先只练收尾：读完「音」后保持鼻音，不要补元音。", "practice": "慢读「音」两遍，每遍后停顿一秒。"},
                {"tag": "final_error", "phenomenon": "韵尾听起来偏后，接近「英」。", "possibleCause": "把前鼻音 n 读成了后鼻音 ng。", "cue": "收尾时舌尖要碰到上齿龈。", "practice": "跟读「音—英」两遍，再单独录「音」。"},
                {"tag": "tone_error", "phenomenon": "声调与示范不一致，韵尾对比被声调盖住。", "possibleCause": "注意力放在韵尾，忽略了同声调前提。", "cue": "同声调才听得出韵尾差别。", "practice": "用一声读「音」三遍，保持音高稳定。"},
                {"tag": "missing_syllable", "phenomenon": "朗读时漏读了字。", "possibleCause": "起音太快或麦克风未就绪。", "cue": "开始朗读前先停顿半秒。", "practice": "先数一二再读「音」。"},
                {"tag": "extra_syllable", "phenomenon": "字尾多带出一个元音。", "possibleCause": "收尾时口腔打开，鼻音后补了元音。", "cue": "收尾保持鼻音，不要张嘴。", "practice": "单读「音」三次，每次收尾停住。"},
                {"tag": "formant_deviation", "phenomenon": "元音共振峰位置偏离目标区域。", "possibleCause": "主元音 i 的舌位偏低或偏后。", "cue": "i 的舌位要高、靠前。", "practice": "先读「衣」两遍，再读「音」。"},
            ],
        },
        "author": "C 胡鹏伟（内容：I 吴逸然；素材：K 孙悠杨）",
        "license": "真人标准音节语料库授权",
        "changeNote": "2.0 / V2-AC06 新增前鼻韵母关（in）",
    },
    {
        "id": "L39",
        "order": 39,
        "layer": "final",
        "type": "鼻韵母",
        "targetSound": "ing",
        "pinyin": "ing",
        "representativeChar": "英",
        "title": "鼻韵母 ing",
        "tags": ["韵母", "鼻韵母", "后鼻音"],
        "skeletonPublic": True,
        "confusables": ["L38"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L39_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L39_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L39-Q1",
                "prompt": "下列哪个字属于后鼻音 ing？",
                "options": [{"text": "英"}, {"text": "音"}],
                "answerIndex": 0,
                "stimulusRef": "L39_quiz_Q1",
                "stimulusText": "英",
                "stimulusStem": "ying1",
                "explanation": "英（yīng）的韵尾是 ng；音（yīn）的韵尾是 n，属前鼻音。",
            },
        ],
        "practice": [
            "先读「英 yīng、星 xīng、明 míng、清 qīng」。留意每个字的收尾都在口腔后部。",
            "逐组练习对照词。心 xīn—星 xīng、林 lín—灵 líng、金 jīn—京 jīng、亲 qīn—青 qīng。先听同调字的韵尾，再交替跟读。",
            "录一遍「英」。回听是否有清楚的 ng 收尾，和「音」对照，检查舌后部有没有抬到位。",
        ],
        "professional": {
            "description": "ing 是后鼻韵母。用 i 起音，嘴唇自然扁平，然后抬起舌后部接近软腭，用 ng 收尾。舌后部要抬到位，避免把 ng 收成 n。保留 i 的开口和舌位，再接后鼻音。",
        },
        "detection": {
            "promptText": "请朗读：英；收尾用后鼻音 ng，舌后部抬向软腭。",
            "evaluationText": "英",
            "evaluationPinyin": "ying1",
            "evaluationStem": "ying1",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "final", "formants"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "整体读音偏差较大，后鼻音收尾不稳定。", "possibleCause": "韵尾位置未固定：ing 应收舌根，实际收到了舌尖。", "cue": "先只练收尾：读完「英」后保持鼻音，不要补元音。", "practice": "慢读「英」两遍，每遍后停顿一秒。"},
                {"tag": "final_error", "phenomenon": "韵尾听起来偏前，接近「音」。", "possibleCause": "把后鼻音 ng 读成了前鼻音 n。", "cue": "收尾时舌后部抬起，舌尖不要碰齿龈。", "practice": "跟读「英—音」两遍，再单独录「英」。"},
                {"tag": "tone_error", "phenomenon": "声调与示范不一致，韵尾对比被声调盖住。", "possibleCause": "注意力放在韵尾，忽略了同声调前提。", "cue": "同声调才听得出韵尾差别。", "practice": "用一声读「英」三遍，保持音高稳定。"},
                {"tag": "missing_syllable", "phenomenon": "朗读时漏读了字。", "possibleCause": "起音太快或麦克风未就绪。", "cue": "开始朗读前先停顿半秒。", "practice": "先数一二再读「英」。"},
                {"tag": "extra_syllable", "phenomenon": "字尾多带出一个元音。", "possibleCause": "收尾时口腔打开，鼻音后补了元音。", "cue": "收尾保持鼻音，不要张嘴。", "practice": "单读「英」三次，每次收尾停住。"},
                {"tag": "formant_deviation", "phenomenon": "元音共振峰位置偏离目标区域。", "possibleCause": "主元音 i 的舌位偏低，或舌根提前抬起。", "cue": "先稳住 i 的高前舌位，再谈韵尾。", "practice": "先读「衣」两遍，再读「英」。"},
            ],
        },
        "author": "C 胡鹏伟（内容：I 吴逸然；素材：K 孙悠杨）",
        "license": "真人标准音节语料库授权",
        "changeNote": "2.0 / V2-AC06 新增后鼻韵母关（ing）",
    },
    {
        "id": "L30",
        "order": 30,
        "layer": "syllable",
        "type": "拼读",
        "targetSound": "mā",
        "pinyin": "mā",
        "representativeChar": "妈",
        "title": "拼读「妈」",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": dict(MA_ARTICULATION),
        "demos": [
            {"ref": "L30_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L30_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L30-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L30_quiz_Q1",
                "stimulusText": "mā 妈",
                "stimulusStem": "ma1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：妈",
            "evaluationText": "妈",
            "evaluationPinyin": "ma1",
            "evaluationStem": "ma1",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_shape_flat", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_start_high", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_start_low", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_rise_insufficient", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_fall_insufficient", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_end_unstable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L31",
        "order": 31,
        "layer": "syllable",
        "type": "拼读",
        "targetSound": "má",
        "pinyin": "má",
        "representativeChar": "麻",
        "title": "拼读「麻」",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": dict(MA_ARTICULATION),
        "demos": [
            {"ref": "L31_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L31_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L31-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L31_quiz_Q1",
                "stimulusText": "má 麻",
                "stimulusStem": "ma2",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：麻",
            "evaluationText": "麻",
            "evaluationPinyin": "ma2",
            "evaluationStem": "ma2",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_shape_flat", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_start_high", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_start_low", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_rise_insufficient", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_fall_insufficient", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_end_unstable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L32",
        "order": 32,
        "layer": "syllable",
        "type": "拼读",
        "targetSound": "mǎ",
        "pinyin": "mǎ",
        "representativeChar": "马",
        "title": "拼读「马」",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": dict(MA_ARTICULATION),
        "demos": [
            {"ref": "L32_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L32_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L32-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L32_quiz_Q1",
                "stimulusText": "mǎ 马",
                "stimulusStem": "ma3",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：马",
            "evaluationText": "马",
            "evaluationPinyin": "ma3",
            "evaluationStem": "ma3",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_shape_flat", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_start_high", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_start_low", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_rise_insufficient", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_fall_insufficient", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_end_unstable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L33",
        "order": 33,
        "layer": "syllable",
        "type": "拼读",
        "targetSound": "mà",
        "pinyin": "mà",
        "representativeChar": "骂",
        "title": "拼读「骂」",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": [],
        "articulation": dict(MA_ARTICULATION),
        "demos": [
            {"ref": "L33_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L33_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L33-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L33_quiz_Q1",
                "stimulusText": "mà 骂",
                "stimulusStem": "ma4",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：骂",
            "evaluationText": "骂",
            "evaluationPinyin": "ma4",
            "evaluationStem": "ma4",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "initial", "final"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "initial_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_shape_flat", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_start_high", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_start_low", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_rise_insufficient", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_fall_insufficient", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_end_unstable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L40",
        "order": 40,
        "layer": "syllable",
        "type": "声调",
        "targetSound": "二声",
        "pinyin": "yí",
        "representativeChar": "姨",
        "title": "第二声（阳平）：从中间往上",
        "tags": ["声调", "阳平", "二声"],
        "skeletonPublic": True,
        "confusables": ["L41"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L40_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L40_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L40-Q1",
                "prompt": "第二声的音高走向是？",
                "options": [{"text": "从中间升到高"}, {"text": "先降后升"}],
                "answerIndex": 0,
                "stimulusRef": "L40_quiz_Q1",
                "stimulusText": "姨",
                "stimulusStem": "yi2",
                "explanation": "阳平从中音区起，一路升到高音区；先降后升是第三声。",
            },
        ],
        "practice": [
            "先听示范「姨」。单读二声时，从中音区起，平稳升到高音区。",
            "逐组慢读「麻—马、鱼—雨、人—忍、糖—躺」；每对的前一个字是二声，只向上升。",
            "录一遍「姨」，看曲线是否从中音区向上升。再比较「椅」的低处转折。",
        ],
        "professional": {
            "description": "阳平（第二声）的调值是 35：从 3 度起，升到 5 度，是一条单调上升的曲线，中途没有折点。与上声（214）的关键差别在起点和折点：上声先降到 1 度再升，起点更高、且有一个明显的低谷。语图上表现为基频曲线斜率的符号不同，这是声调关判读的主要依据。",
        },
        "detection": {
            "promptText": "请朗读：姨；第二声从中间起，一直往上，不要先降。",
            "evaluationText": "姨",
            "evaluationPinyin": "yi2",
            "evaluationStem": "yi2",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "整体音高走向与二声不符。", "possibleCause": "起音位置偏低或中途下沉，听起来接近三声。", "cue": "二声是单调上升，中途不能掉下来。", "practice": "跟着示范升三次「姨——」，每次停在高处。"},
                {"tag": "tone_error", "phenomenon": "声调判为其他调类，主要像第三声。", "possibleCause": "把二声读成了先降后升的上声。", "cue": "二声没有低谷，二声只有上坡。", "practice": "先只读上坡的「姨」，再读「椅」做对照。"},
                {"tag": "tone_rise_insufficient", "phenomenon": "升起幅度不够，曲线偏平。", "possibleCause": "起音已经偏高，或收尾没有继续往上。", "cue": "起点压低一点，尾音顶上去。", "practice": "把「姨」分成两段，前半平、后半升。"},
                {"tag": "tone_start_high", "phenomenon": "起音过高，听感像第四声的前半。", "possibleCause": "起音位置超过了中音区。", "cue": "二声从中音区起，不是从高处起。", "practice": "先用平调读「衣」，再在此基础上往上滑。"},
                {"tag": "tone_shape_flat", "phenomenon": "音高曲线几乎水平。", "possibleCause": "用近似一声的平调代替了上升。", "cue": "尾音要明显高于起音。", "practice": "手随音高上抬，读「姨」三遍。"},
                {"tag": "extra_syllable", "phenomenon": "字尾多带出一个音。", "possibleCause": "收尾时补了元音。", "cue": "读完就停，不要拖尾。", "practice": "单读「姨」三次，每次收尾立停。"},
            ],
        },
        "author": "C 胡鹏伟（内容：I 吴逸然；素材：K 孙悠杨）",
        "license": "真人标准音节语料库授权",
        "changeNote": "2.0 / V2-AC06 新增易混声调关（第二声）",
    },
    {
        "id": "L41",
        "order": 41,
        "layer": "syllable",
        "type": "声调",
        "targetSound": "三声",
        "pinyin": "yǐ",
        "representativeChar": "椅",
        "title": "第三声（上声）：先降后升",
        "tags": ["声调", "上声", "三声"],
        "skeletonPublic": True,
        "confusables": ["L40"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L41_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L41_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L41-Q1",
                "prompt": "第三声的音高走向是？",
                "options": [{"text": "先降后升"}, {"text": "从中间升到高"}],
                "answerIndex": 0,
                "stimulusRef": "L41_quiz_Q1",
                "stimulusText": "椅",
                "stimulusStem": "yi3",
                "explanation": "上声先降到低音区再升回去，有一个明显低谷；从中间一路升到高的是第二声。",
            },
        ],
        "practice": [
            "先听示范「椅」。单读三声时先降到低处，再回升。",
            "逐组读「白—百、齐—起、龙—拢、王—网」，留意每对后一个字的先降后升。",
            "半三声（211）先入门：三声在词语里常只读低降半段，如「椅子」的「椅」、「很好」的「很」——先练稳住低降，再补回升段。",
            "录一遍「椅」，检查有没有读出低点和回升。另读「你好」「可以」，听清三声连读时前一个三声会变读为二声。",
        ],
        "professional": {
            "description": "上声（第三声）的调值是 214：先从 2 度降到 1 度，再升到 4 度，曲线有一个明确低谷。单字朗读时要求读完整；语流中常读成半上（21），但本关按单字全上声评测。与阳平（35）的差别在于是否存在下降段：阳平单调上升，上声先降后升。",
        },
        "detection": {
            "promptText": "请朗读：椅；第三声先降后升，单字要读完整。",
            "evaluationText": "椅",
            "evaluationPinyin": "yi3",
            "evaluationStem": "yi3",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "整体音高走向与三声不符。", "possibleCause": "缺少下降段，读成了上升或平调。", "cue": "三声要先下去，再上来。", "practice": "跟着示范读「椅——」，下压后回升。"},
                {"tag": "tone_error", "phenomenon": "声调判为其他调类，主要像第二声。", "possibleCause": "没有下降到低音区就直接上扬。", "cue": "先压到低处再回升，压低这一步不能省。", "practice": "先单独读下降段，再补回升段。"},
                {"tag": "tone_fall_insufficient", "phenomenon": "下降幅度不够，低谷不明显。", "possibleCause": "起音偏低或下压太浅。", "cue": "起点要够高，低谷才出得来。", "practice": "先用偏高的平调读「衣」，再下压。"},
                {"tag": "tone_end_unstable", "phenomenon": "尾音抖动或断开。", "possibleCause": "回升段气流不稳，收尾仓促。", "cue": "回升要连贯，收尾稳住。", "practice": "慢读「椅」三次，尾音保持两拍。"},
                {"tag": "tone_shape_flat", "phenomenon": "音高曲线几乎水平。", "possibleCause": "用平调代替了先降后升。", "cue": "三声的谷底必须听得出。", "practice": "手随音高下压再上抬，读「椅」三遍。"},
                {"tag": "extra_syllable", "phenomenon": "字尾多带出一个音。", "possibleCause": "收尾时补了元音。", "cue": "读完就停，不要拖尾。", "practice": "单读「椅」三次，每次收尾立停。"},
            ],
        },
        "author": "C 胡鹏伟（内容：I 吴逸然；素材：K 孙悠杨）",
        "license": "真人标准音节语料库授权",
        "changeNote": "2.0 / V2-AC06 新增易混声调关（第三声）",
    },
    {
        "id": "L42",
        "order": 42,
        "layer": "final",
        "type": "复韵母",
        "targetSound": "ai",
        "pinyin": "ai",
        "representativeChar": "哀",
        "title": "复韵母 ai",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": ["L43"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L42_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L42_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L42-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L42_quiz_Q1",
                "stimulusText": "哀 āi",
                "stimulusStem": "ai1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：哀",
            "evaluationText": "哀",
            "evaluationPinyin": "ai1",
            "evaluationStem": "ai1",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "final", "formants"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L43",
        "order": 43,
        "layer": "final",
        "type": "复韵母",
        "targetSound": "ei",
        "pinyin": "ei",
        "representativeChar": "欸",
        "title": "复韵母 ei",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": ["L42", "L48"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L43_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L43_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L43-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L43_quiz_Q1",
                "stimulusText": "欸 ēi",
                "stimulusStem": "ei1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：欸",
            "evaluationText": "欸",
            "evaluationPinyin": "ei1",
            "evaluationStem": "ei1",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "final", "formants"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L44",
        "order": 44,
        "layer": "final",
        "type": "复韵母",
        "targetSound": "ao",
        "pinyin": "ao",
        "representativeChar": "熬",
        "title": "复韵母 ao",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": ["L45"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L44_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L44_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L44-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L44_quiz_Q1",
                "stimulusText": "熬 áo",
                "stimulusStem": "ao2",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：熬",
            "evaluationText": "熬",
            "evaluationPinyin": "ao2",
            "evaluationStem": "ao2",
            "sampleVoice": "male",
            "allowedMetrics": ["score", "pitch_curve", "tone", "final", "formants"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    {
        "id": "L45",
        "order": 45,
        "layer": "final",
        "type": "复韵母",
        "targetSound": "ou",
        "pinyin": "ou",
        "representativeChar": "欧",
        "title": "复韵母 ou",
        "tags": ["占位"],
        "skeletonPublic": True,
        "confusables": ["L44", "L49"],
        "articulation": {
            "media": [],
        },
        "demos": [
            {"ref": "L45_demo_normal_male", "speed": "normal", "voice": "male"},
            {"ref": "L45_demo_normal_female", "speed": "normal", "voice": "female"},
        ],
        "quizzes": [
            {
                "id": "L45-Q1",
                "prompt": "占位题干。",
                "options": [{"text": "占位选项 A"}, {"text": "占位选项 B"}],
                "answerIndex": 0,
                "stimulusRef": "L45_quiz_Q1",
                "stimulusText": "欧 ōu",
                "stimulusStem": "ou1",
                "explanation": "占位解析。",
            },
        ],
        "practice": [
            "占位练习步骤一：……",
            "占位练习步骤二：……",
            "占位练习步骤三：……",
        ],
        "professional": {
            "description": "占位专业与声学说明。",
        },
        "detection": {
            "promptText": "请自然朗读：欧",
            "evaluationText": "欧",
            "evaluationPinyin": "ou1",
            "evaluationStem": "ou1",
            "sampleVoice": "female",
            "allowedMetrics": ["score", "pitch_curve", "tone", "final", "formants"],
            "fourStepTemplates": [
                {"tag": "low_overall_score", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "final_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "tone_error", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "missing_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
                {"tag": "extra_syllable", "phenomenon": "占位现象。", "possibleCause": "占位原因。", "cue": "占位提示。", "practice": "占位短练习。"},
            ],
        },
        "author": "内容组（示例种子）",
        "license": "内部演示授权",
        "changeNote": "初版",
    },
    *_APPENDED_LEVELS,
    *_ZONE_FINAL_LEVELS,
    *_NEW_ZONE_LEVELS,
]

# ---------------- 作者化文案合并（app.seed_content 分区模块） ----------------

# 分区内容模块按六区提供题目/练习/专业说明/学习标签，覆盖骨架的占位字段；
# L40/L41（已作者化的易混声调关）不在模块中，保持原内容。
from app.seed_content import TEXT_BY_LEVEL as _LEVEL_TEXT_BY_ID  # noqa: E402

for _item in LEVELS:
    _text = _LEVEL_TEXT_BY_ID.get(_item["id"])
    if _text:
        _item.update(_text)

# ---------------- 学习顺序与六区归属（order / zone 统一装配） ----------------

# 六区学习路径：声调（置首）→ 单韵母 → 声母 → 复韵母与鼻韵母 → 拼读与拼写。
# 第 6 区易混专项为易混对聚合导航（见 _CONFUSABLE_PAIRS），不占顺序位。
LEARNING_SEQUENCE: list[str] = [
    # 第 1 区 声调：看见音高
    "L30", "L31", "L32", "L33", "L40", "L41", "L89", "L90", "L91",
    # 第 2 区 单韵母：看见口型和舌位（er 属卷舌韵母，按课程表 2-3 与舌尖元音同区）
    "L01", "L02", "L03", "L04", "L05", "L06", "L50", "L92", "L93",
    # 第 3 区 声母：按发音部位组织
    "L07", "L08", "L09", "L10", "L11", "L12", "L13", "L14", "L15", "L16", "L17",
    "L18", "L19", "L20", "L21", "L22", "L23", "L24", "L25", "L26", "L27", "L28", "L29",
    "L94", "L95",
    # 第 4 区 复韵母与鼻韵母
    "L34", "L35", "L36", "L37", "L38", "L39",
    "L42", "L43", "L44", "L45",
    "L46", "L47", "L48", "L49", "L51", "L52", "L53",
    "L96", "L97", "L98", "L99", "L100", "L101", "L102", "L103", "L104", "L105",
    "L106", "L107", "L108",
    # 第 5 区 拼读与拼写
    "L54", "L55", "L56", "L57", "L58", "L59", "L60", "L61", "L62", "L63", "L64", "L65",
    "L66", "L67", "L68", "L69", "L70", "L71", "L72", "L73", "L74", "L75", "L76", "L77",
    "L78", "L79", "L80", "L81", "L82", "L83", "L84", "L85", "L86", "L87", "L88",
    "L109", "L110", "L111",
]

_ORDER_OF = {level_id: index for index, level_id in enumerate(LEARNING_SEQUENCE, start=1)}
_ZONE_OF: dict[str, str] = {}
for _zone, _span in (
    ("tone", (0, 9)),          # 第 1 区 声调
    ("vowel", (9, 18)),        # 第 2 区 单韵母（含 er）
    ("initial", (18, 43)),     # 第 3 区 声母
    ("final", (43, 73)),       # 第 4 区 复韵母与鼻韵母
    ("syllable", (73, 111)),   # 第 5 区 拼读与拼写
):
    for _level_id in LEARNING_SEQUENCE[_span[0]:_span[1]]:
        _ZONE_OF[_level_id] = _zone

# 装配校验：顺序表必须恰好覆盖全部关卡，不重不漏（拼写错误在此处直接报错）
_level_ids = {item["id"] for item in LEVELS}
if set(_ORDER_OF) != _level_ids or len(LEARNING_SEQUENCE) != len(LEVELS):
    raise ValueError(
        "LEARNING_SEQUENCE 与 LEVELS 不一致："
        f"缺少 {sorted(_level_ids - set(_ORDER_OF))}，多余 {sorted(set(_ORDER_OF) - _level_ids)}")
for _item in LEVELS:
    _item["order"] = _ORDER_OF[_item["id"]]
    _item["zone"] = _ZONE_OF[_item["id"]]

# ---------------- 开放集合（课程表口径：只开放六区学习路径提及的关卡） ----------------

# 1.0 首批开放按六区课程表圈定，seed 侧 published 按此集合写入；未提及的关卡
# 仍建档（order / zone / 内容齐备）但不开放，在地图上以未开放骨架节点呈现。
# 第 1 区 声调：一声与四声（妈 / 骂，1-1）、二声与三声专项（1-2）、四声听辨（1-3）、
#              轻声（1-4）、单字声调综合（★）；麻 / 马两单字关暂缓（二、三声有专项关）
# 第 2 区 单韵母：a o e（2-1）、i u ü（2-2）、er 与舌尖元音 -i（2-3）、单韵母综合（★）
# 第 3 区 声母：21 个辅音声母按发音部位全开、送气专项（3-7）、声母综合（★）；
#              y / w 发音关暂缓（其拼写用法教学归第 5 区文章与整体认读关）
# 第 4 区 复韵母与鼻韵母：前响（4-1）、后响（4-2）、中响（4-3）、前鼻音（4-4）、
#              后鼻音（4-5）、复韵母综合（★）
# 第 5 区 拼读与拼写：声韵调相拼（代表字拼读 35 关，5-1）、整体认读（5-2，
#              y / w 用法与 ü 省写教学落在此区）、单音节字词（★，PSC 第一题型）
OPEN_LEVEL_IDS: frozenset[str] = frozenset({
    # 第 1 区 声调
    "L30", "L33", "L40", "L41", "L89", "L90", "L91",
    # 第 2 区 单韵母
    "L01", "L02", "L03", "L04", "L05", "L06", "L50", "L92", "L93",
    # 第 3 区 声母
    "L07", "L08", "L09", "L10", "L11", "L12", "L13", "L14", "L15", "L16", "L17",
    "L18", "L19", "L20", "L21", "L22", "L23", "L24", "L25", "L26", "L27",
    "L94", "L95",
    # 第 4 区 复韵母与鼻韵母
    "L34", "L35", "L36", "L37", "L38", "L39",
    "L42", "L43", "L44", "L45", "L46", "L47", "L48", "L49", "L51", "L52", "L53",
    "L96", "L97", "L98", "L99", "L100", "L101", "L102", "L103", "L104", "L105",
    "L106", "L107", "L108",
    # 第 5 区 拼读与拼写
    "L54", "L55", "L56", "L57", "L58", "L59", "L60", "L61", "L62", "L63", "L64", "L65",
    "L66", "L67", "L68", "L69", "L70", "L71", "L72", "L73", "L74", "L75", "L76", "L77",
    "L78", "L79", "L80", "L81", "L82", "L83", "L84", "L85", "L86", "L87", "L88",
    "L109", "L110", "L111",
})
_unknown_open = OPEN_LEVEL_IDS - _level_ids
if _unknown_open:
    raise ValueError(f"OPEN_LEVEL_IDS 含未定义关卡：{sorted(_unknown_open)}")

# ---------------- 易混对（第 6 区聚合导航；对称化写入两侧关卡） ----------------

# 既有易混关联（各关卡 confusables 列表）与本清单合并后统一对称化重写，
# 修复历史单向登记（响应侧按 level_id < confusable_level_id 去重，单向会丢对）。
_CONFUSABLE_PAIRS: list[tuple[str, str]] = [
    ("L02", "L03"),   # o / e
    ("L04", "L06"),   # i / ü
    ("L05", "L06"),   # u / ü
    ("L07", "L08"),   # b / p
    ("L10", "L17"),   # f / h
    ("L11", "L12"),   # d / t
    ("L13", "L14"),   # n / l
    ("L15", "L16"),   # g / k
    ("L18", "L19"),   # j / q
    ("L18", "L21"),   # j / zh
    ("L20", "L23"),   # x / sh
    ("L21", "L25"),   # zh / z
    ("L22", "L26"),   # ch / c
    ("L23", "L27"),   # sh / s
    ("L14", "L24"),   # r / l
    ("L24", "L28"),   # r / y
    ("L36", "L37"),   # en / eng
    ("L38", "L39"),   # in / ing
]

_neighbors: dict[str, set[str]] = {item["id"]: set(item.get("confusables") or []) for item in LEVELS}
for _a, _b in _CONFUSABLE_PAIRS:
    _neighbors.setdefault(_a, set()).add(_b)
    _neighbors.setdefault(_b, set()).add(_a)
for _item in LEVELS:
    _item["confusables"] = sorted(_neighbors.get(_item["id"], set()))

# ---------------- 四步反馈模板（占位模板 → 分区化真实文案） ----------------

# 按模板 tag 生成本关文案，{sound} 插值为目标音；已作者化的关卡（如 L40/L41）
# 文本非占位，跳过不覆盖。
_FOUR_STEP_TEMPLATES: dict[str, tuple[str, str, str, str]] = {
    "low_overall_score": (
        "本关整体得分偏低，声母、韵母或声调还有明显偏差。",
        "目标音「{sound}」的完整发音动作还没到位，先找差距最大的一项。",
        "对照示范音完整听一遍自己的录音，先改最明显的那个问题。",
        "跟着示范音逐字慢读三遍，再原速读一遍，确认每一遍都比上一遍稳。"),
    "initial_error": (
        "声母被判错，读成了别的声母。",
        "「{sound}」所在音节的起音部位或送气方式不对。",
        "放慢到慢速，把声母单独摆对部位，再连上韵母。",
        "看本关构形图摆好部位，用示范音对照读三遍，只盯声母。"),
    "final_error": (
        "韵母被判错，读成了别的韵母。",
        "「{sound}」的口型或舌位没到位，音色偏离了目标韵母。",
        "对照构形图把口型舌位摆对，先单读韵母再带声母。",
        "对着实时元音空间读三遍，让落点靠近参考区。"),
    "tone_error": (
        "声调被判成其他调类。",
        "「{sound}」的音高走向与目标调不符，多半是起点或走向错了。",
        "先听示范音记住走向，再用手势跟着画一遍调型。",
        "跟着示范音读三遍，每遍对照实时音高曲线确认走向一致。"),
    "missing_syllable": (
        "评测文本里有字没有读出来。",
        "多字朗读时漏读了某个音节。",
        "按评测字表逐字点读，确认每个字都读到。",
        "把字表分成小段，每段读完自查有没有漏字。"),
    "extra_syllable": (
        "读出了评测文本之外的音节。",
        "字尾拖长或补了元音，多带出一个音。",
        "读完立即收声，不要拖尾。",
        "逐字朗读并立即收声，每字读完停一拍。"),
    "tone_shape_flat": (
        "音高曲线几乎水平，调型没有起伏。",
        "「{sound}」的声调被读成了平调。",
        "记住目标调的走向，起音和收音要拉开距离。",
        "手势跟随五度走向读三遍，看曲线是否出现起伏。"),
    "tone_start_high": (
        "起音过高。",
        "「{sound}」的起音超出了目标调的起点音区。",
        "起音先放低到目标音区，再开始读。",
        "先哼出目标起点音高，再从这个高度起读三遍。"),
    "tone_start_low": (
        "起音过低。",
        "「{sound}」的起音低于目标调的起点音区。",
        "起音抬高到目标音区再开始。",
        "先哼目标起点音高，从这个高度起读三遍。"),
    "tone_rise_insufficient": (
        "上升幅度不够，升调偏平。",
        "「{sound}」的曲线升不到位，起点偏高或收尾没顶上去。",
        "起点压低，收尾明显抬高。",
        "分两段读：前半段压低起音，后半段果断上扬。"),
    "tone_fall_insufficient": (
        "下降幅度不够，降调偏平。",
        "「{sound}」的曲线降不到位，起点偏低或收尾没降下去。",
        "起点抬高，收尾果断下降。",
        "分两段读：前半段抬高起音，后半段干脆降到底。"),
    "tone_end_unstable": (
        "尾音不稳，抖动或断开。",
        "「{sound}」的收尾气流不稳，结束得太仓促。",
        "收尾放缓并保持气流稳定，读满时长再收声。",
        "慢读三遍，尾音保持两拍再收。"),
    "formant_deviation": (
        "元音落点偏离参考区。",
        "「{sound}」的口型舌位与参考发音人有系统性偏差。",
        "对照参考元音区，微调口型舌位让落点回到区内。",
        "用实时元音空间读三遍，逐步把落点移进参考区。"),
}

for _item in LEVELS:
    _templates = (_item.get("detection") or {}).get("fourStepTemplates") or []
    if not _templates or not any(t.get("phenomenon") == "占位现象。" for t in _templates):
        continue
    _sound = _item["targetSound"]
    _item["detection"]["fourStepTemplates"] = [
        {"tag": _tpl["tag"],
         **dict(zip(("phenomenon", "possibleCause", "cue", "practice"),
                    (part.format(sound=_sound)
                     for part in _FOUR_STEP_TEMPLATES[_tpl["tag"]])))}
        for _tpl in _templates
    ]

# ---------------- 关卡 VTL 发音媒体注入 ----------------

# 关卡 →（构型键, 演示音节或 None）。单韵母/声母关只保留该音素本体的静态构型剖面
# （单韵母取韵腹稳态帧，声母取成阻/稳态主构型），syllable 为 None 不配构音动画；
# 鼻韵母关（L34–L39）与复韵母关（L42–L45、L46–L53、L96–L107）配韵腹构型剖面与
# 整音节构音动画（与全音素库 _PHONEME_FINAL_DEMO 同口径，in/ing 用零声母拼写
# yin/ying）；L30–L33 拼读关的同类条目已并入上方 MA_ARTICULATION，不在此表；
# 追加层（L46–L88）与六区新增关的条目由派生段提供。
_VTL_LEVEL_DEMO = {
    "L01": ("final:a:1", None),
    "L02": ("final:o:1", None),
    "L03": ("final:e:1", None),
    "L04": ("final:i:1", None),
    "L05": ("final:u:1", None),
    "L06": ("final:v:1", None),
    "L07": ("initial:b:closure", None),
    "L08": ("initial:p:closure", None),
    "L09": ("initial:m", None),
    "L10": ("initial:f", None),
    "L11": ("initial:d:closure", None),
    "L12": ("initial:t:closure", None),
    "L13": ("initial:n", None),
    "L14": ("initial:l", None),
    "L15": ("initial:g:closure", None),
    "L16": ("initial:k:closure", None),
    "L17": ("initial:h", None),
    "L18": ("initial:j:closure", None),
    "L19": ("initial:q:closure", None),
    "L20": ("initial:x", None),
    "L21": ("initial:zh:closure", None),
    "L22": ("initial:ch:closure", None),
    "L23": ("initial:sh", None),
    "L24": ("initial:r", None),
    "L25": ("initial:z:closure", None),
    "L26": ("initial:c:closure", None),
    "L27": ("initial:s", None),
    "L28": ("initial:y", None),
    "L29": ("initial:w", None),
    "L34": ("final:an:1", "an"),
    "L35": ("final:ang:1", "ang"),
    "L36": ("final:en:1", "en"),
    "L37": ("final:eng:1", "eng"),
    "L38": ("final:in:1", "yin"),
    "L39": ("final:ing:1", "ying"),
    "L40": ("final:i:1", None),
    "L41": ("final:i:1", None),
    "L42": ("final:ai:1", "ai"),
    "L43": ("final:ei:1", "ei"),
    "L44": ("final:ao:1", "ao"),
    "L45": ("final:ou:1", "ou"),
    # 六区新增：轻声/四声听辨/声调综合用 m+a 的构音；舌尖元音关取舌尖后构型
    # （舌尖前变体条目在下方 _VTL_EXTRA_MEDIA 补充）；综合关取代表性构型。
    "L89": ("initial:m", "ma"),
    "L90": ("initial:m", "ma"),
    "L91": ("initial:m", "ma"),
    "L92": ("final:iii:1", "zhi"),
    "L93": ("final:a:1", None),
    "L94": ("initial:p:closure", "pa"),
    "L95": ("initial:b:closure", "ba"),
    "L108": ("final:ai:1", "ai"),
    "L109": ("final:iii:1", "zhi"),
    "L110": ("initial:y", "yi"),
    "L111": ("final:a:1", None),
}
_VTL_LEVEL_DEMO.update(_APPENDED_VTL)
_VTL_LEVEL_DEMO.update(_ZONE_FINAL_VTL)

# 附加构型条目：单关配多个构型（当前仅 L92 舌尖元音的舌尖前/舌尖后两变体）。
_VTL_EXTRA_MEDIA: dict[str, list[tuple[str, str | None]]] = {
    "L92": [("final:ii:1", "zi")],
}

for _item in LEVELS:
    # VTL 条目已并入模板的关卡（ma 四关经 MA_ARTICULATION）不重复注入；
    # 其余关卡一律查表，漏配即报错。
    if any(m.get("component") in ("vtl-profile", "vtl-sequence")
           for m in _item["articulation"]["media"]):
        continue
    _pose_key, _syllable = _VTL_LEVEL_DEMO[_item["id"]]
    _item["articulation"]["media"].extend(_vtl_media(_pose_key, _syllable))
    for _extra_pose, _extra_syllable in _VTL_EXTRA_MEDIA.get(_item["id"], []):
        _item["articulation"]["media"].extend(_vtl_media(_extra_pose, _extra_syllable))

# ---------------- 全音素发音媒体库（任务 05） ----------------

# 全部声母键（21 声母 + 仅作韵尾的 ŋ + y/w/ɥ 零声母拼写）→（构型键, 演示音节或 None）。
# 键名与 src/phonology/mandarin.ts INITIALS 及静态烘焙索引对齐；塞音/塞擦音取成阻闭塞帧，
# 其余取稳态主构型；ŋ 仅作韵尾、不成音节起始，只配剖面不配动画。
_PHONEME_INITIAL_DEMO = {
    "b": ("initial:b:closure", "ba"),
    "p": ("initial:p:closure", "pa"),
    "d": ("initial:d:closure", "da"),
    "t": ("initial:t:closure", "ta"),
    "g": ("initial:g:closure", "ga"),
    "k": ("initial:k:closure", "ka"),
    "z": ("initial:z:closure", "zi"),
    "c": ("initial:c:closure", "ci"),
    "zh": ("initial:zh:closure", "zhi"),
    "ch": ("initial:ch:closure", "chi"),
    "j": ("initial:j:closure", "ji"),
    "q": ("initial:q:closure", "qi"),
    "f": ("initial:f", "fa"),
    "s": ("initial:s", "si"),
    "sh": ("initial:sh", "shi"),
    "x": ("initial:x", "xi"),
    "h": ("initial:h", "ha"),
    "m": ("initial:m", "ma"),
    "n": ("initial:n", "na"),
    "ŋ": ("final:ang:2", None),
    "r": ("initial:r", "ri"),
    "y": ("initial:y", "yi"),
    "ɥ": ("initial:yu", "yu"),
    "w": ("initial:w", "wu"),
    "l": ("initial:l", "la"),
}

# 全部韵母键（39 条，含单韵母、复韵母、鼻韵母；舌尖 -i 按前后两变体分列）→（韵腹构型键, 演示音节或 None）。
# 复韵母/鼻韵母取韵腹稳态帧（带介音者为主元音阶段，如 ian 取第 2 阶段 ɛ）；
# 演示音节用零声母拼写（ia→ya、üe→yue……）；单韵母（a/o/e/i/u/ü）是单独音素、无段间过渡，不配动画，
# 无零声母音节的韵母（ê/er）也不配动画；ong 无零声母音节、用含该韵腹的最小音节 hong；舌尖 -i 用 zi/zhi。
_PHONEME_FINAL_DEMO = {
    "a": ("final:a:1", None),
    "o": ("final:o:1", None),
    "e": ("final:e:1", None),
    "ê": ("final:ê:1", None),
    "er": ("final:er:1", None),
    "-i": ("final:ii:1", "zi"),
    "-i-back": ("final:iii:1", "zhi"),
    "i": ("final:i:1", None),
    "u": ("final:u:1", None),
    "ü": ("final:v:1", None),
    "ai": ("final:ai:1", "ai"),
    "ei": ("final:ei:1", "ei"),
    "ao": ("final:ao:1", "ao"),
    "ou": ("final:ou:1", "ou"),
    "an": ("final:an:1", "an"),
    "en": ("final:en:1", "en"),
    "ang": ("final:ang:1", "ang"),
    "eng": ("final:eng:1", "eng"),
    "ong": ("final:ong:1", "hong"),
    "ia": ("final:ia:2", "ya"),
    "ie": ("final:ie:2", "ye"),
    "iao": ("final:iao:2", "yao"),
    "iou": ("final:iou:2", "you"),
    "ian": ("final:ian:2", "yan"),
    "in": ("final:in:1", "yin"),
    "iang": ("final:iang:2", "yang"),
    "ing": ("final:ing:1", "ying"),
    "ua": ("final:ua:2", "wa"),
    "uo": ("final:uo:2", "wo"),
    "uai": ("final:uai:2", "wai"),
    "uei": ("final:uei:2", "wei"),
    "uan": ("final:uan:2", "wan"),
    "uen": ("final:uen:2", "wen"),
    "uang": ("final:uang:2", "wang"),
    "ueng": ("final:ueng:2", "weng"),
    "üe": ("final:ve:2", "yue"),
    "üan": ("final:van:2", "yuan"),
    "ün": ("final:vn:1", "yun"),
    "iong": ("final:iong:2", "yong"),
}


def _phoneme_media(kind_label: str, key: str, pose_key: str, syllable: str | None) -> list[dict]:
    """全音素库单键的媒体条目（component 键与载荷口径同 _vtl_media，altText 带音素定位）。"""
    pose_suffix = "（闭塞持阻构型）" if pose_key.endswith(":closure") else ""
    media = [
        {"mediaId": f"vtl-pose:{pose_key}", "kind": "animation", "component": "vtl-profile",
         "altText": f"{kind_label} {key} 声道矢状面剖面：{pose_key}{pose_suffix}，"
                    f"含最小截面积与共振峰读数（VTL 引擎几何）"},
    ]
    if syllable is not None:
        media.append(
            {"mediaId": f"vtl-syllable:{syllable}", "kind": "animation", "component": "vtl-sequence",
             "altText": f"{kind_label} {key} 构音动画（{syllable}）：VTL 声道逐帧几何，可变速播放与逐帧检视"})
    return media


PHONEME_ARTICULATION_MEDIA = {
    "initials": {key: _phoneme_media("声母", key, pose, syllable)
                 for key, (pose, syllable) in _PHONEME_INITIAL_DEMO.items()},
    "finals": {key: _phoneme_media("韵母", key, pose, syllable)
               for key, (pose, syllable) in _PHONEME_FINAL_DEMO.items()},
}

# 四步反馈全局兜底模板：关卡未覆盖某标签时回退使用，practice 为兜底模板自带的短练习文本。
GLOBAL_FOUR_STEP_FALLBACKS = [
    {"tag": "low_overall_score", "phenomenon": "本关整体得分偏低，声母、韵母或声调还有明显偏差。",
     "possibleCause": "目标音的完整发音动作还没到位。",
     "cue": "对照示范音完整听一遍自己的录音，先改最明显的那个问题。",
     "practice": "跟着示范音逐字慢读三遍，再原速读一遍。"},
    {"tag": "initial_error", "phenomenon": "声母被判错，读成了别的声母。",
     "possibleCause": "起音部位或送气方式不对。",
     "cue": "放慢速度，把声母单独摆对部位，再连上韵母。",
     "practice": "看构形图摆好部位，用示范音对照读三遍，只盯声母。"},
    {"tag": "final_error", "phenomenon": "韵母被判错，读成了别的韵母。",
     "possibleCause": "口型或舌位没到位，音色偏离了目标韵母。",
     "cue": "对照构形图把口型舌位摆对，先单读韵母再带声母。",
     "practice": "对着实时元音空间读三遍，让落点靠近参考区。"},
    {"tag": "tone_error", "phenomenon": "声调被判成其他调类。",
     "possibleCause": "音高走向与目标调不符。",
     "cue": "先听示范音记住走向，再用手势跟着画一遍调型。",
     "practice": "跟着示范音读三遍，每遍对照实时音高曲线。"},
    {"tag": "missing_syllable", "phenomenon": "评测文本里有字没有读出来。",
     "possibleCause": "多字朗读时漏读了某个音节。",
     "cue": "按评测字表逐字点读，确认每个字都读到。",
     "practice": "把字表分成小段，每段读完自查有没有漏字。"},
    {"tag": "extra_syllable", "phenomenon": "读出了评测文本之外的音节。",
     "possibleCause": "字尾拖长或补了元音，多带出一个音。",
     "cue": "读完立即收声，不要拖尾。",
     "practice": "逐字朗读并立即收声，每字读完停一拍。"},
    {"tag": "tone_shape_flat", "phenomenon": "音高曲线几乎水平，调型没有起伏。",
     "possibleCause": "声调被读成了平调。",
     "cue": "记住目标调的走向，起音和收音要拉开距离。",
     "practice": "手势跟随五度走向读三遍，看曲线是否出现起伏。"},
    {"tag": "tone_start_high", "phenomenon": "起音过高。",
     "possibleCause": "起音超出了目标调的起点音区。",
     "cue": "起音先放低到目标音区，再开始读。",
     "practice": "先哼出目标起点音高，再从这个高度起读三遍。"},
    {"tag": "tone_start_low", "phenomenon": "起音过低。",
     "possibleCause": "起音低于目标调的起点音区。",
     "cue": "起音抬高到目标音区再开始。",
     "practice": "先哼目标起点音高，从这个高度起读三遍。"},
    {"tag": "tone_rise_insufficient", "phenomenon": "上升幅度不够，升调偏平。",
     "possibleCause": "起点偏高或收尾没顶上去。",
     "cue": "起点压低，收尾明显抬高。",
     "practice": "分两段读：前半段压低起音，后半段果断上扬。"},
    {"tag": "tone_fall_insufficient", "phenomenon": "下降幅度不够，降调偏平。",
     "possibleCause": "起点偏低或收尾没降下去。",
     "cue": "起点抬高，收尾果断下降。",
     "practice": "分两段读：前半段抬高起音，后半段干脆降到底。"},
    {"tag": "tone_end_unstable", "phenomenon": "尾音不稳，抖动或断开。",
     "possibleCause": "收尾气流不稳，结束得太仓促。",
     "cue": "收尾放缓并保持气流稳定，读满时长再收声。",
     "practice": "慢读三遍，尾音保持两拍再收。"},
    {"tag": "formant_deviation", "phenomenon": "元音落点偏离参考区。",
     "possibleCause": "口型舌位与参考发音人有系统性偏差。",
     "cue": "对照参考元音区，微调口型舌位让落点回到区内。",
     "practice": "用实时元音空间读三遍，逐步把落点移进参考区。"},
]

# 标定短文：音域估计的朗读语料，个人音域上下限取自其可靠基频帧的
# 半音域 μ±2σ（先对数化再统计，学术惯例口径）。
# 语料：《北风和太阳》结尾段节选（国际语音学会标准朗读语料的标准汉译文本），
# 与语音学研究的音域测量惯例同源可比；开头与强总结句不入选。
# 设计口径：四声 + 轻声全覆盖，含儿化（没法儿）与上声连读（只好 ×2）等自然
# 语流现象；"的得着了"等轻声助词高频出现，诱发接近自然语流的音域。覆盖六个
# 单韵母（FR-1403 字母归属口径）。每字带拼音标注：读音与声调以标注为准
# （ü 按 xfyun 词典写作 v，轻声按 xfyun 口径记 5；儿化"儿"按轻声独立记音；
# "只好"等上声连读记本调，连读变调由发音人自然语流体现；"出来"作主要动词
# 记本调 lai2，"起来/下来"作补语记轻声 lai5）；文本改动必须同步升级
# textVersion。
CALIBRATION_TEXT = {
    "textVersion": "v4",
    "text": "可是他吹得越厉害，行人就把大衣裹得越紧。到后来，北风没法儿了，"
            "只好算了。接着太阳出来了。他暖洋洋的照着，没多大工夫，行人就觉得"
            "热起来，把大衣脱下来了。这样，北风只好承认，两个人当中，还是太阳"
            "的本事大。",
    "syllables": [
        {"text": "可", "pinyin": "ke3"},
        {"text": "是", "pinyin": "shi4"},
        {"text": "他", "pinyin": "ta1"},
        {"text": "吹", "pinyin": "chui1"},
        {"text": "得", "pinyin": "de5"},
        {"text": "越", "pinyin": "yue4"},
        {"text": "厉", "pinyin": "li4"},
        {"text": "害", "pinyin": "hai5"},
        {"text": "行", "pinyin": "xing2"},
        {"text": "人", "pinyin": "ren2"},
        {"text": "就", "pinyin": "jiu4"},
        {"text": "把", "pinyin": "ba3"},
        {"text": "大", "pinyin": "da4"},
        {"text": "衣", "pinyin": "yi1"},
        {"text": "裹", "pinyin": "guo3"},
        {"text": "得", "pinyin": "de5"},
        {"text": "越", "pinyin": "yue4"},
        {"text": "紧", "pinyin": "jin3"},
        {"text": "到", "pinyin": "dao4"},
        {"text": "后", "pinyin": "hou4"},
        {"text": "来", "pinyin": "lai2"},
        {"text": "北", "pinyin": "bei3"},
        {"text": "风", "pinyin": "feng1"},
        {"text": "没", "pinyin": "mei2"},
        {"text": "法", "pinyin": "fa3"},
        {"text": "儿", "pinyin": "er5"},
        {"text": "了", "pinyin": "le5"},
        {"text": "只", "pinyin": "zhi3"},
        {"text": "好", "pinyin": "hao3"},
        {"text": "算", "pinyin": "suan4"},
        {"text": "了", "pinyin": "le5"},
        {"text": "接", "pinyin": "jie1"},
        {"text": "着", "pinyin": "zhe5"},
        {"text": "太", "pinyin": "tai4"},
        {"text": "阳", "pinyin": "yang2"},
        {"text": "出", "pinyin": "chu1"},
        {"text": "来", "pinyin": "lai2"},
        {"text": "了", "pinyin": "le5"},
        {"text": "他", "pinyin": "ta1"},
        {"text": "暖", "pinyin": "nuan3"},
        {"text": "洋", "pinyin": "yang2"},
        {"text": "洋", "pinyin": "yang2"},
        {"text": "的", "pinyin": "de5"},
        {"text": "照", "pinyin": "zhao4"},
        {"text": "着", "pinyin": "zhe5"},
        {"text": "没", "pinyin": "mei2"},
        {"text": "多", "pinyin": "duo1"},
        {"text": "大", "pinyin": "da4"},
        {"text": "工", "pinyin": "gong1"},
        {"text": "夫", "pinyin": "fu5"},
        {"text": "行", "pinyin": "xing2"},
        {"text": "人", "pinyin": "ren2"},
        {"text": "就", "pinyin": "jiu4"},
        {"text": "觉", "pinyin": "jue2"},
        {"text": "得", "pinyin": "de5"},
        {"text": "热", "pinyin": "re4"},
        {"text": "起", "pinyin": "qi3"},
        {"text": "来", "pinyin": "lai5"},
        {"text": "把", "pinyin": "ba3"},
        {"text": "大", "pinyin": "da4"},
        {"text": "衣", "pinyin": "yi1"},
        {"text": "脱", "pinyin": "tuo1"},
        {"text": "下", "pinyin": "xia4"},
        {"text": "来", "pinyin": "lai5"},
        {"text": "了", "pinyin": "le5"},
        {"text": "这", "pinyin": "zhe4"},
        {"text": "样", "pinyin": "yang4"},
        {"text": "北", "pinyin": "bei3"},
        {"text": "风", "pinyin": "feng1"},
        {"text": "只", "pinyin": "zhi3"},
        {"text": "好", "pinyin": "hao3"},
        {"text": "承", "pinyin": "cheng2"},
        {"text": "认", "pinyin": "ren4"},
        {"text": "两", "pinyin": "liang3"},
        {"text": "个", "pinyin": "ge5"},
        {"text": "人", "pinyin": "ren2"},
        {"text": "当", "pinyin": "dang1"},
        {"text": "中", "pinyin": "zhong1"},
        {"text": "还", "pinyin": "hai2"},
        {"text": "是", "pinyin": "shi4"},
        {"text": "太", "pinyin": "tai4"},
        {"text": "阳", "pinyin": "yang2"},
        {"text": "的", "pinyin": "de5"},
        {"text": "本", "pinyin": "ben3"},
        {"text": "事", "pinyin": "shi5"},
        {"text": "大", "pinyin": "da4"},
    ],
}
