"""AC04 一致性检查（标签切换 → 同一关内容一致）

任务口径（第 15 周 H ①）：跑 AC04 一致性检查（标签切换同关内容）
验收标准：「内容一致」；依赖 D。
另据汇总口径：「标签切换前后同一关内容一致、仅入口/推荐不同；通用路径可直达同一关」。

对应实现（c66db5c）：
  · 后端 /api/levels 支持 `audience` 参数（exam / workplace），数据来自 level_audience 表
  · 前端 useSceneTag.ts 用 `?tag=` 传递场景标签，通用路径（不带 tag）仍然直达
  · 六个鼻韵母关（L34–L39 an/ang/en/eng/in/ing）同时写入 exam 与 workplace 标签

本脚本打的是**真实接口**，产出 JSON 结果。若后端未运行则退出码 2。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8000"
ORIGIN = "http://localhost:5173"
OUT = Path(__file__).resolve().parent / "ac04_result.json"

# 汇总口径里「标签切换前后同一关内容一致」要求比对的字段（关卡摘要）
SUMMARY_FIELDS = ("id", "order", "layer", "type", "targetSound", "pinyin",
                  "representativeChar", "title", "phonology", "demoMediaId", "availability")


def main() -> int:
    with httpx.Client(base_url=BASE, headers={"Origin": ORIGIN}, timeout=60) as c:
        try:
            c.get("/api/health").raise_for_status()
        except Exception as e:  # noqa: BLE001
            print(f"[SKIP] 后端不可用：{e}")
            return 2

        all_levels = c.get("/api/levels").json()["data"]["levels"]
        by_id = {lv["id"]: lv for lv in all_levels}

        results: list[dict] = []

        def check(name: str, ok: bool, detail: str = "") -> None:
            results.append({"check": name, "ok": ok, "detail": detail})

        # 1) 标签筛选生效：exam / workplace 都能拿到集合
        tagged: dict[str, list[dict]] = {}
        for a in ("exam", "workplace"):
            r = c.get("/api/levels", params={"audience": a})
            assert r.status_code == 200, r.text
            tagged[a] = r.json()["data"]["levels"]
            check(f"audience={a} 返回 200 且非空", bool(tagged[a]), f"{len(tagged[a])} 关")

        exam_ids = [lv["id"] for lv in tagged["exam"]]
        work_ids = [lv["id"] for lv in tagged["workplace"]]

        # 2) 两个标签集合一致（C 的说法：六个鼻韵母关都写入两个标签）
        check("exam 与 workplace 关卡集合一致", exam_ids == work_ids,
              f"exam={exam_ids} workplace={work_ids}")
        check("标签集合是通用集合的子集", set(exam_ids) <= set(by_id),
              f"标签 {sorted(exam_ids)} 通用 {len(by_id)}")

        # 3) 同一关在标签下的摘要字段与通用一致（内容一致）
        mismatches = []
        for a, lv_list in tagged.items():
            for lv in lv_list:
                base = by_id.get(lv["id"])
                if base is None:
                    mismatches.append(f"{a}:{lv['id']} 不在通用列表")
                    continue
                for f in SUMMARY_FIELDS:
                    if lv.get(f) != base.get(f):
                        mismatches.append(f"{a}:{lv['id']}.{f} 通用={base.get(f)!r} 标签={lv.get(f)!r}")
        check("标签下的关卡摘要与通用一致", not mismatches, "; ".join(mismatches[:6]) or "逐字段一致")

        # 4) 通用路径可直达同一关（不带 audience 也能拿详情）
        detail_mismatch = []
        for lid in exam_ids:
            r1 = c.get(f"/api/levels/{lid}")
            r2 = c.get(f"/api/levels/{lid}")
            if r1.status_code != 200 or r2.status_code != 200:
                detail_mismatch.append(f"{lid} 详情 {r1.status_code}/{r2.status_code}")
                continue
            # 同一关两次取详情应完全一致（内容稳定）
            if r1.json()["data"] != r2.json()["data"]:
                detail_mismatch.append(f"{lid} 两次详情不一致")
        check("标签内每关都能被通用路径直达且详情稳定", not detail_mismatch,
              "; ".join(detail_mismatch[:6]) or f"{len(exam_ids)} 关全部可达")

        # 5) 非法 audience 应被拒（契约）
        r = c.get("/api/levels", params={"audience": "bogus"})
        check("非法 audience 返回 422", r.status_code == 422, f"HTTP {r.status_code}")

        # 6) 观察项：不在任何标签里的关卡（不做硬判）
        outside = sorted(set(by_id) - set(exam_ids) - set(work_ids))
        results.append({"check": "观察：不在任何标签里的关卡", "ok": True,
                        "detail": f"{len(outside)} 关未写入 exam/workplace（如 {outside[:4]}）"})
        # 7) 观察项：新六关的 targetSound
        new_ids = sorted(set(exam_ids) | set(work_ids))
        results.append({"check": "观察：标签内关卡", "ok": True,
                        "detail": ", ".join(f"{i}:{by_id[i]['targetSound']}" for i in new_ids)})

    ok = all(x["ok"] for x in results)
    OUT.write_text(json.dumps({"ok": ok, "checks": results}, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    for x in results:
        print(f"  [{'PASS' if x['ok'] else 'FAIL'}] {x['check']}  {x['detail']}")
    print(f"\nAC04 一致性检查：{'PASS' if ok else 'FAIL'}（结果写入 {OUT.name}）")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
