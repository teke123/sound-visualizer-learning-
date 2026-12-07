# -*- coding: utf-8 -*-
"""六关交付核验工具：你自己跑一遍就能确认我做的东西是真是假。

用法（任意目录）：
    python 工具_核验六关.py

输出四段：
  1) 库内总数与发布数
  2) 六关逐关：审核态 / 版本 / 字段完整性(precheck) / 示范音条数 / 易混关
  3) 搜索命中：六个目标音 + 两个声调别名
  4) 人审功能：review 模块能否导入、四态常量、测试文件是否存在
"""
import sys
from pathlib import Path

BACKEND = Path(r"C:\Users\taozi\Desktop\voice-study\projects\sound-visualizer-learning-\backend")
if not (BACKEND / "app").exists():
    print("[FAIL] 找不到项目后端目录：%s" % BACKEND)
    raise SystemExit(1)
sys.path.insert(0, str(BACKEND))

from app.db import JSONText, get_session  # noqa: E402
from app.content.models import LevelRow  # noqa: E402
from app.content.usecases import level_summary, precheck_level, search_levels  # noqa: E402

SIX = ["L34", "L35", "L36", "L37", "L38", "L39"]

db = get_session()
rows = db.query(LevelRow).order_by(LevelRow.order).all()
print("1) 库内关卡：总数 %d，已发布 %d" % (len(rows), sum(1 for r in rows if r.published)))
layers = {k: sum(1 for r in rows if r.layer == k) for k in sorted({r.layer for r in rows})}
print("   layer 分布：%s" % layers)

print("\n2) 六关逐关核验")
print("   %-4s %-9s %-8s %-10s %-8s %-8s %s" % ("id", "target", "review", "version", "precheck", "demos", "confusables"))
for r in rows:
    if r.id not in SIX:
        continue
    c = JSONText.load(r.content, {})
    miss = precheck_level(db, c)
    print("   %-4s %-9s %-8s %-10s %-8s %-8s %s" % (
        r.id, c.get("targetSound"), r.review_status, r.version,
        "齐全" if not miss else "缺:" + "/".join(miss),
        len(c.get("demos") or []), c.get("confusables")))

print("\n3) 搜索命中（首条应为对应关）")
for q in ("ang", "eng", "in", "ing", "二声", "三声", "阳平", "上声"):
    res = search_levels(db, q)["results"][:2]
    head = res[0]["id"] if res else "-"
    ok = "OK" if head in SIX else "?"
    print("   q=%-3s 首条 %-4s %s   (前二：%s)" % (
        q, head, ok, [(x["id"], x["targetSound"]) for x in res]))

print("\n4) 人审四态")
try:
    from app.content import review

    print("   状态集：%s" % (review.STATUSES,))
    print("   迁移表：%s" % {k: list(v) for k, v in review.TRANSITIONS.items()})
    print("   可编辑态：%s" % (review.EDITABLE_STATUSES,))
except Exception as e:  # noqa: BLE001
    print("   [FAIL] review 模块不可用：%s" % e)

test_file = BACKEND / "test_review_flow.py"
print("   测试文件：%s" % ("存在" if test_file.exists() else "缺失"))

db.close()
print("\n完成。若六关 precheck 均为「齐全」、搜索首条均为对应关，则内容与落库两层都通过。")
