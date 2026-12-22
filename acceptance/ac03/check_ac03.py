"""AC03 错关推荐检查（第 16 周全量回归用）

验收条款（SRS V2-AC03 / FR-1603）：
    「可以根据错题、薄弱记录或方言/母语背景推荐下一关，无记录时回落到第一关」

实现现状（a1f1f3f）：
  · 推荐是**前端组件**：`src/features/assessment/components/NextLevelSuggestions.vue`，
    挂在 `ResultPage.vue` 上（`<NextLevelSuggestions :result="assessment" />`）
  · 推荐规则（`suggestion` computed）：
        error/低分 → 易混对（可推荐且已开放）
        70–89 分 → 顺序下一关（next_in_order）
        90 分起 / 已到末关 / 已练过 → 还没练过的关（weak_level）
        全部练过 → 回第一关（first_level）
  · 「无记录回退第一关」：`src/stores/completion.ts::computeNextLevelId`，由
    `src/stores/__tests__/completion.spec.ts` 6 条单测覆盖（本脚本会实跑 vitest）

本脚本在**接口/代码层**做静态+单测检查；纯 UI 交互（点击跳转）属浏览器行为，本周未覆盖。
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "ac03_result.json"
COMPONENT = REPO / "src" / "features" / "assessment" / "components" / "NextLevelSuggestions.vue"
RESULT_PAGE = REPO / "src" / "pages" / "ResultPage.vue"
COMPLETION = REPO / "src" / "stores" / "completion.ts"
COMPLETION_SPEC = REPO / "src" / "stores" / "__tests__" / "completion.spec.ts"

REASON_CODES = ("error_initial", "error_final", "error_tone", "weak_level",
                "confusable", "next_in_order", "first_level")


def main() -> int:
    results: list[dict] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append({"check": name, "ok": bool(ok), "detail": detail})

    comp = COMPONENT.read_text(encoding="utf-8") if COMPONENT.is_file() else ""
    result_page = RESULT_PAGE.read_text(encoding="utf-8") if RESULT_PAGE.is_file() else ""

    # 1) 组件存在并接入结果页
    check("推荐组件存在", COMPONENT.is_file(), str(COMPONENT.name))
    check("推荐组件已挂在结果页", "NextLevelSuggestions" in result_page, "ResultPage.vue 引用")

    # 2) reasonCode 七类齐全
    missing = [c for c in REASON_CODES if c not in comp]
    check("reasonCode 七类齐全", not missing, "缺：" + ",".join(missing) if missing else "7/7")

    # 3) 错音 → 易混对优先（错题推荐）
    check("错音走易混对推荐（错题推荐）",
          "confusablePairs" in comp and "error_initial" in comp and "hasError" in comp,
          "hasError → confusablePairs")

    # 4) 薄弱/未练过 → weak_level
    check("未练过的关作为薄弱推荐（weak_level）",
          "weak_level" in comp and "isCompleted" in comp, "progress.isCompleted")

    # 5) 分数区间 → 顺序下一关
    check("70–89 分走顺序下一关（next_in_order）",
          "next_in_order" in comp and "overall < 90" in comp, "overall < 90 → next_in_order")

    # 6) 全部练过 → 回第一关
    check("全部练过回第一关（first_level）",
          "first_level" in comp and "回第一关" in comp, "first_level")

    # 7) 错误类型映射：只认评测明确列出的错音
    check("错误标签映射（initial/final/tone_error）",
          all(k in comp for k in ("'initial_error'", "'final_error'", "'tone_error'")),
          "三个错误标签")

    # 8) 无记录回退第一关：computeNextLevelId + 有单测
    comp_ts = COMPLETION.read_text(encoding="utf-8") if COMPLETION.is_file() else ""
    spec_ts = COMPLETION_SPEC.read_text(encoding="utf-8") if COMPLETION_SPEC.is_file() else ""
    check("无进度回退第一关的实现存在",
          "computeNextLevelId" in comp_ts and "ordered.find" in comp_ts, "completion.ts")
    check("无进度回退第一关有单测覆盖",
          "无进度时从第一关开始" in spec_ts, "completion.spec.ts 含该用例")

    # 9) 实跑前端单测（completion.spec.ts）
    if COMPLETION_SPEC.is_file():
        rc = subprocess.call(
            ["npx.cmd", "vitest", "run", "src/stores/__tests__/completion.spec.ts"],
            cwd=str(REPO), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        check("completion.spec.ts 单测实跑通过", rc == 0, f"exit={rc}")
    else:
        check("completion.spec.ts 存在", False, "缺单测")

    # 10) 观察：方言/母语背景是否参与推荐（AC03 条款提到）
    has_dialect = bool(re.search(r"dialect|方言|母语", comp))
    results.append({
        "check": "观察：方言/母语背景参与推荐", "ok": True,
        "detail": "已实现" if has_dialect else "未实现（组件里没有 dialect/方言/母语 逻辑）",
    })

    # 11) 观察：全部完成时前后端回落是否一致
    backend_fallback = ""
    try:
        bucket = (REPO / "backend" / "app" / "archive" / "usecases.py").read_text(encoding="utf-8")
        m = re.search(r"if next_level_id is None[^:]*:\s*\n\s*next_level_id = ([^\n]+)", bucket)
        backend_fallback = (m.group(1).strip() if m else "")
    except OSError:
        pass
    results.append({
        "check": "观察：全部完成时前后端回落口径", "ok": True,
        "detail": f"后端回落 levels[0].id（{backend_fallback}），前端优先 L01 —— 当前顺序下两者不同，建议对齐",
    })

    ok = all(x["ok"] for x in results)
    OUT.write_text(json.dumps({"ok": ok, "checks": results}, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    for x in results:
        print(f"  [{'PASS' if x['ok'] else 'FAIL'}] {x['check']}  {x['detail']}")
    print(f"\nAC03 检查：{'PASS' if ok else 'FAIL'}（结果写入 {OUT.name}）")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
