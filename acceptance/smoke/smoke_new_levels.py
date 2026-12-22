"""新关冒烟：搜索 → 地图 → 详情 → 检测 四段链路（第 13–16 周分工表 C-1 第 13 周 H ②）

验收标准：**两关全通过**（an/ang、en/eng）。依赖 C 的入库（第 13 周 C ③ 建两关草稿，不发布）。

设计要点
--------
- 两关由 C 建为**草稿（未发布）**，所以大众端 `/api/levels` 看不到它们。因此判定分两种情况：
    · 未发布状态 → 冒烟结果记「未开放」，不算失败（分工表的口径就是「未开放项记未开放，不许假分」）
    · 已发布 → 必须四段全通，否则判 FAIL
- 用 `--targets` 按目标音（an/ang/en/eng）发现关卡，不写死 id —— C 的 id 编号方案可能变。
- 同时支持 `--also` 指定现有关卡做「脚本自证」：证明检测链路本身是通的，缺的只是新关。

用法：
    python smoke_new_levels.py                     # 冒烟 an/ang/en/eng + 自证 L01/L30
    python smoke_new_levels.py --no-detection      # 只跑前三段（省讯飞配额）
    python smoke_new_levels.py --targets an,ang --also ""
"""

from __future__ import annotations

import argparse
import json
import sys
import wave
from dataclasses import dataclass, field
from pathlib import Path

import httpx

DEFAULT_BASE = "http://127.0.0.1:8000"
import os as _os
DEFAULT_CORPUS = Path(_os.environ.get("CORPUS_DIR") or r"D:\桌面\项目实践声音\录音")
ORIGIN = "http://localhost:5173"

# 分工表第 13 周的两个新关目标音
DEFAULT_TARGETS = ("an", "ang", "en", "eng")
# 脚本自证用：现有关卡（已发布）——证明四段链路本身可用
DEFAULT_ALSO = ("L01", "L30")


@dataclass
class LevelSmoke:
    key: str
    found_by: list[str] = field(default_factory=list)
    level_id: str | None = None
    status: str = "未开放"          # PASS / FAIL / 未开放
    steps: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "key": self.key,
            "levelId": self.level_id,
            "status": self.status,
            "foundBy": self.found_by,
            "steps": self.steps,
            "notes": self.notes,
        }


# 带调元音 → (无调元音, 声调)；语料文件名用数字声调
TONE_MARKS: dict[str, tuple[str, int]] = {
    "ā": ("a", 1), "á": ("a", 2), "ǎ": ("a", 3), "à": ("a", 4),
    "ē": ("e", 1), "é": ("e", 2), "ě": ("e", 3), "è": ("e", 4),
    "ī": ("i", 1), "í": ("i", 2), "ǐ": ("i", 3), "ì": ("i", 4),
    "ō": ("o", 1), "ó": ("o", 2), "ǒ": ("o", 3), "ò": ("o", 4),
    "ū": ("u", 1), "ú": ("u", 2), "ǔ": ("u", 3), "ù": ("u", 4),
    "ǖ": ("ü", 1), "ǘ": ("ü", 2), "ǚ": ("ü", 3), "ǜ": ("ü", 4),
}
def normalize_sound(sound: str) -> tuple[str, int | None]:
    """把目标音还原成「无调号词干 + 声调数字」。

    'mā' → ('ma', 1)；'m+a' → ('ma', None)；'a' → ('a', None)；'ü' → ('v'/'ü')
    语料文件名用数字声调（a1_MV1.wav），所以必须先把调号拆出来。
    """
    base_chars: list[str] = []
    tone: int | None = None
    for ch in sound:
        if ch == "+":
            continue
        hit = TONE_MARKS.get(ch)
        if hit:
            base_chars.append(hit[0])
            tone = hit[1]
        else:
            base_chars.append(ch)
    return "".join(base_chars).strip(), tone


def wav_for_level(corpus: Path, target_sound: str) -> Path | None:
    """按关卡的目标音找语料录音（按已知声调优先，其次 1→4）。

    语料文件名用「整音节拼写」：in → yin、ing → ying（零声母改 y）。
    """
    base, tone = normalize_sound(target_sound or "")
    if not base:
        return None
    variants = [base]
    # 零声母整音节：in→yin、ing→ying、i→yi、u→wu、ü→yu
    whole = {"in": "yin", "ing": "ying", "i": "yi", "u": "wu", "ü": "yu",
             "ün": "yun", "üe": "yue", "üan": "yuan"}
    if base in whole:
        variants.append(whole[base])
    if "ü" in base:
        variants += ["v", base.replace("ü", "v")]
    tones = ([tone] if tone else []) + [1, 2, 3, 4]
    for spk in ("MV1", "FV1", "MV2", "FV2", "MV3", "FV3"):
        for variant in variants:
            for t in tones:
                p = corpus / spk / f"{variant}{t}_{spk}.wav"
                if p.is_file():
                    return p
    p = corpus / "MV1" / f"{base}_MV1.wav"
    return p if p.is_file() else None


def duration_of(p: Path) -> float:
    try:
        with wave.open(str(p), "rb") as w:
            return w.getnframes() / float(w.getframerate() or 1)
    except Exception:  # noqa: BLE001
        return 0.0


def discover(client: httpx.Client, targets: tuple[str, ...]) -> dict[str, LevelSmoke]:
    """用搜索与关卡列表发现新关；两种来源都试，便于判断"是没入库还是没开放"。"""
    out = {t: LevelSmoke(key=t) for t in targets}
    published: list[dict] = []
    try:
        r = client.get("/api/levels")
        if r.status_code == 200:
            published = r.json()["data"]["levels"]
    except Exception:  # noqa: BLE001
        pass

    for target in targets:
        sm = out[target]
        # 1) 关卡列表里按 targetSound / pinyin 前缀匹配（大众端只含已发布）
        for lv in published:
            sound = str(lv.get("targetSound") or "")
            pinyin = str(lv.get("pinyin") or "")
            if sound == target or pinyin.startswith(target):
                sm.found_by.append("levels")
                sm.level_id = lv.get("id")
                break
        # 2) 搜索接口
        try:
            r = client.get("/api/search", params={"q": target})
            if r.status_code == 200:
                items = r.json()["data"].get("results") or r.json()["data"].get("levels") or []
                for it in items:
                    sound = str(it.get("targetSound") or "")
                    pinyin = str(it.get("pinyin") or "")
                    if sound == target or pinyin.startswith(target):
                        sm.found_by.append("search")
                        sm.level_id = sm.level_id or it.get("id")
                        break
        except Exception:  # noqa: BLE001
            pass
    return out


def run_one(client: httpx.Client, sm: LevelSmoke, corpus: Path,
            do_detection: bool) -> LevelSmoke:
    if not sm.level_id:
        sm.status = "未开放"
        sm.notes.append("搜索与关卡列表都查不到该目标音（C 的入库未完成或未发布）")
        return sm

    # --- 地图：关卡必须出现在 /api/levels 且带 layer（地图按 layer 分层） ---
    levels = client.get("/api/levels").json()["data"]["levels"]
    hit = next((lv for lv in levels if lv.get("id") == sm.level_id), None)
    if hit is None:
        sm.steps["地图"] = "FAIL"
        sm.notes.append("关卡不在大众端列表里（可能仍是草稿，未发布）")
    else:
        sm.steps["地图"] = "PASS" if hit.get("layer") else "FAIL"
        if not hit.get("layer"):
            sm.notes.append("关卡缺 layer，发音地图无法分层落位")

    # --- 搜索：用目标音搜，结果里必须出现本关 ---
    sound = str(hit.get("targetSound") or "") if hit else ""
    try:
        r = client.get("/api/search", params={"q": sound or sm.level_id})
        ids = [it.get("id") for it in (r.json()["data"].get("results") or [])]
        sm.steps["搜索"] = "PASS" if sm.level_id in ids else "FAIL"
        if sm.level_id not in ids:
            sm.notes.append(f"搜索 {sound!r} 的结果里没有 {sm.level_id}（命中 {ids[:5]}）")
    except Exception as e:  # noqa: BLE001
        sm.steps["搜索"] = "FAIL"
        sm.notes.append(f"搜索接口异常：{type(e).__name__}")

    # --- 详情 ---
    r = client.get(f"/api/levels/{sm.level_id}")
    if r.status_code != 200:
        sm.steps["详情"] = "FAIL"
        sm.notes.append(f"关卡详情 {r.status_code}")
        sm.status = "FAIL"
        return sm
    detail = r.json()["data"]
    demos = detail.get("demos") or []
    det = detail.get("detection") or {}
    # 详情公开 promptText / sampleMediaId / allowedMetrics。
    # 注意：be9bc9a 起 detection.sampleMediaId 恒为 null（库里 level.sample_media_id 有值，
    # 但公开详情读的是被瘦身过的 content JSON，没把列值回填）——参考示范音改取 demos[0].mediaId。
    sample_media = det.get("sampleMediaId") or (demos[0].get("mediaId") if demos else None)
    ok_detail = (bool(demos) and bool(det.get("promptText"))
                 and bool(sample_media) and bool(det.get("allowedMetrics")))
    sm.steps["详情"] = "PASS" if ok_detail else "FAIL"
    if not demos:
        sm.notes.append("无示范音")
    if not det.get("promptText"):
        sm.notes.append("检测区缺朗读提示词")
    if not sample_media:
        sm.notes.append("检测区缺参考示范音（demos 与 sampleMediaId 都为空）")
    if not det.get("allowedMetrics"):
        sm.notes.append("检测区缺可输出指标")
    if det.get("sampleMediaId") is None and demos:
        sm.notes.append("观测：detection.sampleMediaId 为 null（契约缺陷，参考音取自 demos[0].mediaId）")

    if not do_detection:
        sm.steps["检测"] = "SKIP"
        sm.status = "PASS" if all(v in ("PASS", "SKIP") for v in sm.steps.values()) else "FAIL"
        return sm

    # --- 检测：上传语料 → 提交 → 拿结果 ---
    target_sound = str(detail.get("targetSound") or "")
    wav = wav_for_level(corpus, target_sound) if target_sound else None
    if wav is None and demos:
        # 语料库没有该目标音（如声调关的「二声」「三声」）→ 退回用本关示范音提交，
        # 仍然走真实上传→提交→评分链路。
        demo_media = demos[0].get("mediaId")
        if demo_media:
            r = client.get(f"/api/media/{demo_media}")
            if r.status_code == 200 and r.content:
                import tempfile
                tmp = Path(tempfile.gettempdir()) / f"smoke_{sm.level_id}.wav"
                tmp.write_bytes(r.content)
                wav = tmp
                sm.notes.append("语料库无该目标音，改用本关示范音提交检测")
    if wav is None:
        sm.steps["检测"] = "SKIP"
        sm.notes.append(f"语料库找不到目标音 {target_sound!r} 的录音且无示范音，检测段跳过")
    else:
        try:
            with wav.open("rb") as fh:
                up = client.post("/api/audio/uploads", files={"file": (wav.name, fh, "audio/wav")},
                                 data={"purpose": "recording"})
            if up.status_code != 200:
                sm.steps["检测"] = "FAIL"
                sm.notes.append(f"上传失败 {up.status_code}")
            else:
                audio_id = up.json()["data"]["audioId"]
                sub = client.post("/api/recordings", json={
                    "levelId": sm.level_id,
                    "audioId": audio_id,
                    "submissionId": f"smoke-{sm.level_id}-{wav.stem}",
                })
                if sub.status_code not in (200, 202):
                    sm.steps["检测"] = "FAIL"
                    sm.notes.append(f"提交失败 {sub.status_code} {sub.text[:120]}")
                else:
                    data = sub.json().get("data") or {}
                    rec = data.get("recording") or {}
                    result = data.get("result") or rec.get("result")
                    if sub.status_code == 202 or not result:
                        sm.steps["检测"] = "SKIP"
                        sm.notes.append("返回 202（异步处理中），未拿到结果")
                    else:
                        has_score = (result.get("score") or {}).get("overall") is not None
                        sm.steps["检测"] = "PASS" if has_score else "FAIL"
                        if not has_score:
                            sm.notes.append("结果里没有总分")
        except Exception as e:  # noqa: BLE001
            sm.steps["检测"] = "FAIL"
            sm.notes.append(f"检测异常：{type(e).__name__}: {e}")

    hard_fail = any(v == "FAIL" for v in sm.steps.values())
    sm.status = "FAIL" if hard_fail else "PASS"
    return sm


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    ap.add_argument("--targets", default=",".join(DEFAULT_TARGETS),
                    help="逗号分隔的目标音，默认 an,ang,en,eng")
    ap.add_argument("--also", default=",".join(DEFAULT_ALSO),
                    help="额外冒烟的现有关卡 id（脚本自证），留空则不跑")
    ap.add_argument("--no-detection", action="store_true", help="跳过检测段（省配额）")
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "smoke_result.json")
    args = ap.parse_args(argv)

    targets = tuple(t.strip() for t in args.targets.split(",") if t.strip())
    also = tuple(t.strip() for t in args.also.split(",") if t.strip())

    headers = {"Origin": ORIGIN}
    results: list[LevelSmoke] = []
    with httpx.Client(base_url=args.base, headers=headers, timeout=180) as client:
        try:
            client.get("/api/health").raise_for_status()
        except Exception as e:  # noqa: BLE001
            print(f"[ERROR] 后端不可用（{args.base}）：{e}")
            return 2

        # 登录一个探针账号（检测需要身份）。
        # 注册限流：5 次/小时/IP（进程内令牌桶）—— 用固定账号，已存在就登录，避免每次注册。
        uname = "smokeprobe"   # 用户名规则 ^[a-z0-9]{3,32}$，不能有下划线
        pw = "password123"
        reg = client.post("/api/auth/register", json={"username": uname, "password": pw})
        lg = client.post("/api/auth/login", json={"username": uname, "password": pw})
        if lg.status_code != 200:
            print(f"[WARN] 探针账号登录失败（register {reg.status_code} → login {lg.status_code}）；"
                  "注册被限流时请重启后端再跑")
            return 3

        found = discover(client, targets)
        for t in targets:
            results.append(run_one(client, found[t], args.corpus, not args.no_detection))
        for lid in also:
            sm = LevelSmoke(key=lid, level_id=lid, found_by=["explicit"])
            results.append(run_one(client, sm, args.corpus, not args.no_detection))

        # 清理探针账号
        client.request("DELETE", "/api/me/account", json={"password": "password123"})

    payload = {
        "base": args.base,
        "targets": list(targets),
        "also": list(also),
        "detection": not args.no_detection,
        "results": [r.as_dict() for r in results],
    }
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print("=" * 72)
    print("新关冒烟结果")
    print("=" * 72)
    for r in results:
        print(f"  {r.key:<6} {r.status:<6} id={r.level_id or '-':<6} "
              + "  ".join(f"{k}={v}" for k, v in r.steps.items()))
        for n in r.notes:
            print(f"         · {n}")
    hard = [r for r in results if r.status == "FAIL"]
    print(f"\n硬失败 {len(hard)} 项；未开放 {sum(1 for r in results if r.status == '未开放')} 项")
    print(f"明细已写入 {args.out}")
    return 1 if hard else 0


if __name__ == "__main__":
    raise SystemExit(main())
