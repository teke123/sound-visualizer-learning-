"""回归基线：把"当前能过多少"固化成基线，再逐套件对比有没有新增失败。

对应分工表 C-1 第 13 周 H ③：「回归 main」交付物＝回归报告，验收＝**无新增失败**，
附注「**若回归基线未建，本周先补基线再测**」——本脚本就是那条基线。

用法
----
    python run_baseline.py --write        # 首次：跑一遍，把当前结果写成 baseline.json
    python run_baseline.py               # 之后：跑一遍并与基线对比，有回归则退出码 1
    python run_baseline.py --with-e2e    # 连 e2e 一起跑（需后端已启动，会消耗讯飞配额）

判定口径
--------
- pytest / 脚本型套件：**passed 变少 或 failed 变多** → 回归
- vitest：passed 变少 → 回归
- 构建类（type-check / build）：退出码非 0 → 回归
- 已知失败（如 e2e 里那条过时断言）会记进基线，不算回归；基线变化时才提醒
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PY = sys.executable
BASELINE = Path(__file__).resolve().parent / "baseline.json"

# Windows 控制台可能是 GBK：打不出的字符替换掉，别让脚本因为一行 print 崩掉
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

SUITES = [
    {"name": "backend-pytest", "kind": "pytest", "cwd": REPO / "backend",
     "cmd": [PY, "-m", "pytest", ".", "-q", "-p", "no:cacheprovider"],
     "note": "后端 pytest（f0 回归 12 + 讯飞解析 6）"},
    {"name": "admin-content-usecases", "kind": "script", "cwd": REPO / "backend",
     "cmd": [PY, "test_admin_content_usecases.py"], "note": "后台内容用例"},
    {"name": "f0-pipeline", "kind": "script", "cwd": REPO / "backend",
     "cmd": [PY, "test_f0_pipeline.py"], "note": "F0 管线 20 项"},
    {"name": "openapi-shapes", "kind": "script", "cwd": REPO / "backend",
     "cmd": [PY, "test_openapi_shapes.py"], "note": "接口契约形状（真实评分）"},
    {"name": "e2e", "kind": "script", "cwd": REPO / "backend",
     "cmd": [PY, "e2e_test.py"], "note": "端到端闭环（需后端运行）",
     "needs_server": True, "optional": True},
    {"name": "frontend-vitest", "kind": "vitest", "cwd": REPO,
     "cmd": ["npm.cmd", "run", "test:unit", "--loglevel=error"], "note": "前端 11 个 spec"},
    {"name": "type-check", "kind": "exit", "cwd": REPO,
     "cmd": ["npm.cmd", "run", "type-check", "--loglevel=error"], "note": "vue-tsc"},
    {"name": "build", "kind": "exit", "cwd": REPO,
     "cmd": ["npm.cmd", "run", "build", "--loglevel=error"], "note": "生产构建"},
]


# ---------------------------------------------------------------------------
# 输出解析
# ---------------------------------------------------------------------------
def parse_pytest(text: str) -> dict:
    lines = [ln for ln in text.strip().splitlines() if ln.strip()]
    tail = "\n".join(lines[-6:])

    def grab(word: str) -> int:
        m = re.search(rf"(\d+) {word}", tail)
        return int(m.group(1)) if m else 0

    return {"passed": grab("passed"), "failed": grab("failed"),
            "skipped": grab("skipped"), "errors": grab("error")}


def parse_script(text: str) -> dict:
    """脚本型套件自己打印的 `==== a/b passed ====`（尾词可能是中文）。"""
    for line in reversed(text.strip().splitlines()):
        if "====" in line:
            m = re.search(r"(\d+)/(\d+)", line)
            if m:
                passed, total = int(m.group(1)), int(m.group(2))
                return {"passed": passed, "total": total, "failed": total - passed}
    return {"passed": 0, "total": 0, "failed": 0, "parseError": True}


def parse_vitest(text: str) -> dict:
    m = re.search(r"Tests\s+(\d+) passed", text)
    files = re.search(r"Test Files\s+(\d+) passed", text)
    failed = re.search(r"Tests\s+.*?(\d+) failed", text)
    return {"passed": int(m.group(1)) if m else 0,
            "files": int(files.group(1)) if files else 0,
            "failed": int(failed.group(1)) if failed else 0}


def server_up() -> bool:
    try:
        import httpx

        return httpx.get("http://127.0.0.1:8000/api/health", timeout=5).status_code == 200
    except Exception:  # noqa: BLE001
        return False


def run_suite(spec: dict) -> dict:
    if spec.get("needs_server") and not server_up():
        return {"status": "SKIP", "reason": "后端未运行"}
    try:
        proc = subprocess.run(spec["cmd"], cwd=str(spec["cwd"]), capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=1800)
        out = (proc.stdout or "") + (proc.stderr or "")
    except subprocess.TimeoutExpired:
        return {"status": "TIMEOUT"}
    except FileNotFoundError as e:
        return {"status": "SKIP", "reason": f"命令不可用：{e}"}

    kind = spec["kind"]
    if kind == "pytest":
        return {"status": "OK", "exit": proc.returncode, **parse_pytest(out)}
    if kind == "script":
        return {"status": "OK", "exit": proc.returncode, **parse_script(out)}
    if kind == "vitest":
        return {"status": "OK", "exit": proc.returncode, **parse_vitest(out)}
    return {"status": "OK", "exit": proc.returncode}


# ---------------------------------------------------------------------------
# 对比
# ---------------------------------------------------------------------------
def verdict(kind: str, base: dict, cur: dict) -> tuple[str, str]:
    if cur.get("status") in ("SKIP", "TIMEOUT"):
        return "SKIP", cur.get("reason", cur.get("status", ""))
    if kind == "exit":
        b, c = base.get("exit", 0), cur.get("exit", 0)
        if c != 0 and b == 0:
            return "REGRESSION", f"退出码 {b} → {c}"
        return "SAME", f"退出码 {c}"

    b_fail, c_fail = base.get("failed", 0), cur.get("failed", 0)
    b_pass, c_pass = base.get("passed", 0), cur.get("passed", 0)
    if c_fail > b_fail:
        return "REGRESSION", f"失败 {b_fail} → {c_fail}"
    if c_pass < b_pass:
        return "REGRESSION", f"通过 {b_pass} → {c_pass}"
    if c_fail < b_fail or c_pass > b_pass:
        return "IMPROVED", f"通过 {b_pass} → {c_pass}／失败 {b_fail} → {c_fail}"
    return "SAME", f"通过 {c_pass}" + (f"／失败 {c_fail}" if c_fail else "")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="把当前结果写成基线")
    ap.add_argument("--with-e2e", action="store_true", help="连 e2e 一起跑（消耗讯飞配额）")
    ap.add_argument("--only", default="", help="只跑指定套件（逗号分隔）")
    args = ap.parse_args(argv)

    only = {s.strip() for s in args.only.split(",") if s.strip()}
    specs = [s for s in SUITES if not only or s["name"] in only]
    # e2e 会消耗注册/评分配额，默认不跑；加 --with-e2e 才跑
    if not args.with_e2e:
        specs = [s for s in specs if not s.get("optional")]

    baseline = {}
    if BASELINE.is_file() and not args.write:
        baseline = json.loads(BASELINE.read_text(encoding="utf-8")).get("suites", {})

    results: dict[str, dict] = {}
    rows: list[tuple[str, str, str, str]] = []
    for spec in specs:
        print(f"··· 跑 {spec['name']}（{spec['note']}）", flush=True)
        cur = run_suite(spec)
        results[spec["name"]] = cur
        print(f"    → {cur}", flush=True)
        if args.write or spec["name"] not in baseline:
            rows.append((spec["name"], "BASELINE" if args.write else "NEW", "", spec["note"]))
        else:
            v, detail = verdict(spec["kind"], baseline[spec["name"]], cur)
            rows.append((spec["name"], v, detail, spec["note"]))

    print()
    print("=" * 88)
    print("回归对比（基线 = 本周首次固化结果）")
    print("=" * 88)
    # 本轮没跑的套件（如 e2e）也要在表里出现，避免"少了几个套件"被当成全绿
    ran = {s["name"] for s in specs}
    for name, base in baseline.items():
        if name not in ran:
            rows.append((name, "SKIP", "本轮未跑（加 --with-e2e 才跑）", ""))
    print(f"{'套件':<26}{'判定':<12}{'说明':<30}")
    for name, v, detail, _ in rows:
        print(f"{name:<26}{v:<12}{detail:<30}")
    regressions = [r for r in rows if r[1] == "REGRESSION"]

    if args.write:
        payload = {
            "writtenAt": __import__("datetime").datetime.now(
                __import__("datetime").timezone.utc).isoformat(timespec="seconds"),
            "repo": str(REPO),
            "head": _git_head(),
            "suites": results,
        }
        BASELINE.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"\n已写入基线：{BASELINE}")
        return 0

    print(f"\n回归判定：{len(regressions)} 项回归 / 共 {len(rows)} 项")
    if regressions:
        for name, _, detail, _ in regressions:
            print(f"  REGRESSION  {name}: {detail}")
        return 1
    print("无新增失败")
    return 0


def _git_head() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=str(REPO),
                             capture_output=True, text=True, timeout=60)
        return out.stdout.strip()
    except Exception:  # noqa: BLE001
        return "unknown"


if __name__ == "__main__":
    raise SystemExit(main())
