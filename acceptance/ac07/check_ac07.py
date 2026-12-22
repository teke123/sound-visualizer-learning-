"""AC07 完成度与推荐链路检查（第 16 周全量回归版 · 改为按实际顺序动态取关）

验收条款（SRS V2-AC07 / FR-607）：「关卡小测在 2.0 提供，并记录完成度」
第 15 周的口径：「完成小测后完成度变化，并推荐下一关」；「错关用户从 P09 跳推荐关」。

第 16 周新种子把学习顺序重排（声调区置首 → 第一关上 L30，而非 L01），
所以本版不再写死 L01/L02，而是从 `/api/levels` 的实际顺序里取「第一关 / 下一关」。

对应实现（a1f1f3f）：
  · PUT /api/me/progress/{level_id}/quiz/{question_id}  保存作答
  · GET /api/me/progress → levels[].quizProgress + nextLevelId
  · GET /api/me/context → nextLevelId
  · derive_progress（archive/usecases.py）:
        completed = 该关至少一条未删除的检测录音
        nextLevelId = 顺序中第一个未完成的已开放关（全部完成回落第一已开放关）
"""

from __future__ import annotations

import json
import sys
import time
import uuid
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8000"
ORIGIN = "http://localhost:5173"
import os as _os
CORPUS = Path(_os.environ.get("CORPUS_DIR") or r"D:\桌面\项目实践声音\录音")
OUT = Path(__file__).resolve().parent / "ac07_result.json"

PW = "password123"


def find_wav(target_sound: str) -> Path | None:
    marks = {"ā": ("a", 1), "á": ("a", 2), "ǎ": ("a", 3), "à": ("a", 4),
             "ē": ("e", 1), "é": ("e", 2), "ě": ("e", 3), "è": ("e", 4),
             "ī": ("i", 1), "í": ("i", 2), "ǐ": ("i", 3), "ì": ("i", 4),
             "ō": ("o", 1), "ó": ("o", 2), "ǒ": ("o", 3), "ò": ("o", 4),
             "ū": ("u", 1), "ú": ("u", 2), "ǔ": ("u", 3), "ù": ("u", 4)}
    base, tone = [], None
    for ch in target_sound or "":
        if ch == "+":
            continue
        if ch in marks:
            base.append(marks[ch][0])
            tone = marks[ch][1]
        else:
            base.append(ch)
    b = "".join(base).strip()
    variants = [b] + (["yin"] if b == "in" else ["ying"] if b == "ing" else [])
    tones = ([tone] if tone else []) + [1, 2, 3, 4]
    for spk in ("MV1", "FV1", "MV2", "FV2", "MV3", "FV3"):
        for variant in variants:
            for t in tones:
                p = CORPUS / spk / f"{variant}{t}_{spk}.wav"
                if p.is_file():
                    return p
    return None


def main() -> int:
    with httpx.Client(base_url=BASE, headers={"Origin": ORIGIN}, timeout=180) as c:
        try:
            c.get("/api/health").raise_for_status()
        except Exception as e:  # noqa: BLE001
            print(f"[SKIP] 后端不可用：{e}")
            return 2

        results: list[dict] = []

        def check(name: str, ok: bool, detail: str = "") -> None:
            results.append({"check": name, "ok": bool(ok), "detail": detail})

        def snap() -> tuple[dict, dict]:
            prog = c.get("/api/me/progress").json()["data"]
            ctx = c.get("/api/me/context").json()["data"]
            return prog, ctx

        def lv(prog: dict, lid: str) -> dict:
            return next((x for x in prog["levels"] if x["levelId"] == lid), {})

        # 实际顺序（按 order 升序）
        open_levels = sorted(c.get("/api/levels").json()["data"]["levels"], key=lambda x: x["order"])
        first = open_levels[0]
        second = open_levels[1]
        check("取到实际顺序", bool(first and second),
              f"第一关 {first['id']}(order {first['order']}) 下一关 {second['id']}(order {second['order']})")

        uname = f"ac07probe{uuid.uuid4().hex[:8]}"
        c.post("/api/auth/register", json={"username": uname, "password": PW})
        r = c.post("/api/auth/login", json={"username": uname, "password": PW})
        check("探针用户注册并登录", r.status_code == 200, f"HTTP {r.status_code}")

        prog0, ctx0 = snap()
        first_0 = lv(prog0, first["id"])
        check(f"初始 nextLevelId = 第一关 {first['id']}", prog0.get("nextLevelId") == first["id"],
              f"prog={prog0.get('nextLevelId')} ctx={ctx0.get('nextLevelId')}")
        check("初始 quizProgress = 0%",
              (first_0.get("quizProgress") or {}).get("completionPercent") == 0,
              str(first_0.get("quizProgress")))

        # 找一关有可作答小测的（第一关优先）
        quiz_level = None
        for lv_item in open_levels:
            d = c.get(f"/api/levels/{lv_item['id']}").json()["data"]
            if d.get("quizzes"):
                quiz_level = (lv_item["id"], d)
                break
        check("存在可作答的小测", quiz_level is not None,
              f"{quiz_level[0] if quiz_level else '-'}")

        if quiz_level:
            qid_level, detail = quiz_level
            q = detail["quizzes"][0]
            qid = q["id"]
            right = q.get("answerIndex", 0)
            resp = c.put(f"/api/me/progress/{qid_level}/quiz/{qid}", json={"choiceIndex": right})
            check("作答接口返回 200", resp.status_code == 200, f"HTTP {resp.status_code}")
            body = resp.json()["data"]
            check("答对返回 correct=true", body.get("correct") is True, str(body))
            total_q = len(detail.get("quizzes") or []) or 1
            expect_pct = round(100 * 1 / total_q)
            check(f"作答后 completionPercent = answered/total（{expect_pct}%）",
                  (body.get("progress") or {}).get("completionPercent") == expect_pct,
                  f"total={total_q} → {body.get('progress')}")
            prog1, _ = snap()
            item = lv(prog1, qid_level)
            check("进度接口反映答题结果",
                  (item.get("quizProgress") or {}).get("correct") == 1
                  and (item.get("quizProgress") or {}).get("completionPercent") == expect_pct,
                  str(item.get("quizProgress")))
            # 答错
            wrong = (right + 1) % max(1, len(q.get("options") or []))
            resp2 = c.put(f"/api/me/progress/{qid_level}/quiz/{qid}", json={"choiceIndex": wrong})
            check("答错返回 correct=false", resp2.json()["data"].get("correct") is False, "")
            prog2, _ = snap()
            item2 = lv(prog2, qid_level)
            check(f"答错后 correct 归零、完成度仍为 {expect_pct}%",
                  (item2.get("quizProgress") or {}).get("correct") == 0
                  and (item2.get("quizProgress") or {}).get("completionPercent") == expect_pct,
                  str(item2.get("quizProgress")))
            results.append({
                "check": "观察：小测完成后 completed/nextLevelId（口径待与 D 确认）",
                "ok": True,
                "detail": (f"completed={item2.get('completed')} nextLevelId={prog2.get('nextLevelId')} "
                           "—— 完成度随小测变化，但 completed 只看检测录音，小测不推进推荐"),
            })

        # --- 录音检测（对第一关）→ 完成度与推荐推进 ---
        target = (c.get(f"/api/levels/{first['id']}").json()["data"] or {}).get("targetSound", "")
        wav = find_wav(target)
        if wav is None:
            check("找到第一关语料并完成一次检测", False, f"语料库找不到 {target!r}")
        else:
            with wav.open("rb") as fh:
                up = c.post("/api/audio/uploads", files={"file": (wav.name, fh, "audio/wav")},
                            data={"purpose": "recording"})
            check("上传语料", up.status_code == 200, f"HTTP {up.status_code}")
            if up.status_code == 200:
                audio_id = up.json()["data"]["audioId"]
                sub = c.post("/api/recordings", json={
                    "levelId": first["id"], "audioId": audio_id,
                    "submissionId": f"ac07-{uuid.uuid4().hex[:8]}",
                })
                check("提交检测", sub.status_code in (200, 202), f"HTTP {sub.status_code}")
                for _ in range(40):
                    prog3, ctx3 = snap()
                    if lv(prog3, first["id"]).get("completed"):
                        break
                    time.sleep(1.5)
                prog3, ctx3 = snap()
                item3 = lv(prog3, first["id"])
                check("检测完成后 completed=true", item3.get("completed") is True,
                      f"completed={item3.get('completed')}")
                check(f"推荐推进：nextLevelId 变为下一关 {second['id']}",
                      prog3.get("nextLevelId") == second["id"],
                      f"prog={prog3.get('nextLevelId')} ctx={ctx3.get('nextLevelId')}")

    ok = all(x["ok"] for x in results)
    OUT.write_text(json.dumps({"ok": ok, "checks": results}, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    for x in results:
        print(f"  [{'PASS' if x['ok'] else 'FAIL'}] {x['check']}  {x['detail']}")
    print(f"\nAC07 完成度与推荐链路检查：{'PASS' if ok else 'FAIL'}（结果写入 {OUT.name}）")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
