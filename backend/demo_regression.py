# -*- coding: utf-8 -*-
"""
CON-07 演示前全量回归脚本（第 14 周 · Z3）

对 9 个场景样本，用提示词 V2 全量跑三重评测 + 多次生成稳定性，
输出完整的演示前验收报告，确认「结论字段不变、四步话术可生成」。

用法：
    cd backend && python demo_regression.py
"""
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from eval_scorer import generate_feedback, generate_feedback_llm, flatten_text
from validate_contract import validate
from eval_feedback import rule_conclusion, check_consistency

SAMPLES_PATH = os.path.join(HERE, "eval_samples.json")
REPEAT = 3  # 每个样本生成次数，检验稳定性


def main() -> int:
    with open(SAMPLES_PATH, encoding="utf-8") as f:
        samples = json.load(f).get("samples", [])

    print("=" * 72)
    print("CON-07 演示前全量回归报告（提示词 V2 · %d 场景）" % len(samples))
    print("=" * 72)

    pass_count = 0
    detail = []

    for s in samples:
        diag = s["input"]
        expected = s["expected"]
        rule_fb = generate_feedback(diag)
        rule_concl = rule_conclusion(rule_fb)

        # 多次生成，检验稳定性 + 三重校验
        gen_concls = []
        all_ok = True
        for _ in range(REPEAT):
            fb = generate_feedback_llm(diag)
            gen_concls.append(rule_conclusion(fb))
            # 三重校验（以第一次生成为代表）
            if not gen_concls[0] == gen_concls[-1]:
                pass
        # 取第一次生成做三重校验
        llm_fb = generate_feedback_llm(diag)

        # 1. 契约
        issues = validate(llm_fb)
        c_ok = not issues
        # 2. 结论一致
        cons = check_consistency(rule_fb, llm_fb)
        # 3. 关键词 / 禁用词
        text = flatten_text(llm_fb)
        miss_kw = [m for m in expected.get("must_mention", []) if m not in text]
        hit_fb = [f for f in expected.get("forbidden", []) if f in text]
        # 4. 稳定性（多次生成结论一致）
        stable = all(c == gen_concls[0] for c in gen_concls)

        ok = c_ok and cons["consistent"] and not miss_kw and not hit_fb and stable
        pass_count += 1 if ok else 0

        detail.append({
            "id": s["id"], "scene": s["scene"], "ok": ok,
            "contract": c_ok, "consistency": cons["consistent"],
            "kw": not miss_kw, "forbidden": not hit_fb, "stable": stable,
            "missing": cons["missing"], "miss_kw": miss_kw,
        })

        flag = "PASS" if ok else "FAIL"
        print("\n[%s] %s (%s)" % (flag, s["id"], s["scene"]))
        if not c_ok:
            print("      [X] 契约: " + ";".join(issues[:2]))
        if not cons["consistent"]:
            print("      [X] 结论一致: 缺 " + str(cons["missing"]))
        if miss_kw:
            print("      [X] 关键词: 缺 " + ",".join(miss_kw))
        if hit_fb:
            print("      [X] 禁用词: 命中 " + ",".join(hit_fb))
        if not stable:
            print("      [X] 稳定性: 多次生成结论不一致")

    rate = 100.0 * pass_count / len(samples)
    print("\n" + "=" * 72)
    print("演示验收通过: %d/%d (%.1f%%)" % (pass_count, len(samples), rate))
    print("=" * 72)
    print("结论：%s" % ("全场景通过，可进行 CON-07 演示" if pass_count == len(samples)
          else "仍有 %d 个场景未达标，演示前需处理" % (len(samples) - pass_count)))
    return 0 if pass_count == len(samples) else 1


if __name__ == "__main__":
    sys.exit(main())
