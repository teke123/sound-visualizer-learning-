# -*- coding: utf-8 -*-
"""八关交付核验工具：你自己跑一遍就能确认我做的东西是真是假。

用法（任意目录）：
    python docs/交付_C_第14-15周/06_工具_核验六关.py

输出四段：
  1) 库内总数与发布数
  2) 八关逐关：审核态 / 版本 / 字段完整性(precheck) / 示范音条数 / 易混关
  3) 搜索命中：六个目标音 + 两个声调别名
  4) 人审功能：review 模块能否导入、四态常量、测试文件是否存在
"""
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))

from app import models_registry  # noqa: E402, F401
from app.db import get_session  # noqa: E402
from app.content.models import LevelRow  # noqa: E402
from app.content.usecases import level_full_content, precheck_level, search_levels  # noqa: E402

EXPECTED = {
    "an": "L34", "ang": "L35", "en": "L36", "eng": "L37",
    "in": "L38", "ing": "L39", "二声": "L40", "三声": "L41",
    "阳平": "L40", "上声": "L41",
}

db = get_session()
rows = db.query(LevelRow).order_by(LevelRow.order).all()
print("1) 库内关卡：总数 %d，已发布 %d" % (len(rows), sum(1 for r in rows if r.published)))
layers = {k: sum(1 for r in rows if r.layer == k) for k in sorted({r.layer for r in rows})}
print("   layer 分布：%s" % layers)

print("\n2) 八关逐关核验")
print("   %-4s %-9s %-8s %-10s %-8s %-8s %s" % ("id", "target", "review", "version", "precheck", "demos", "confusables"))
for r in rows:
    if r.id not in EXPECTED.values():
        continue
    c = level_full_content(db, r)
    miss = precheck_level(db, c)
    print("   %-4s %-9s %-8s %-10s %-8s %-8s %s" % (
        r.id, c.get("targetSound"), r.review_status, r.version,
        "齐全" if not miss else "缺:" + "/".join(miss),
        len(c.get("demos") or []), c.get("confusables")))

print("\n3) 搜索命中（首条应为对应关）")
for q, expected in EXPECTED.items():
    res = search_levels(db, q)["results"][:2]
    head = res[0]["id"] if res else "-"
    ok = "OK" if head == expected else "?"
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
print("\n完成。若八关 precheck 均为「齐全」、搜索首条均为对应关，则内容与落库两层都通过。")
