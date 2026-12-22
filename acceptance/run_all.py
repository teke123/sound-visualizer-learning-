"""acceptance 一键运行入口。

用法（在仓库根目录）：
    python acceptance/run_all.py            # 只跑 pytest（不依赖后端）
    python acceptance/run_all.py --live     # 再跑需要后端的检查（会消耗讯飞/注册配额）

说明：
- 需要后端的检查会启动真实请求；`ac07` 与 `smoke` 会做真实检测（消耗讯飞配额，约 7–10 次）。
- 注册限流 5 次/小时/IP —— 连跑前重启后端。
- 每个检查都会把结果写到各自目录的 *_result.json。
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ACC = Path(__file__).resolve().parent
PY = sys.executable

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass


def run(label: str, args: list[str], cwd: Path) -> int:
    print(f"\n=== {label} ===")
    sys.stdout.flush()
    return subprocess.call(args, cwd=str(cwd))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="再跑需要后端的检查")
    ap.add_argument("--skip-smoke", action="store_true")
    args = ap.parse_args(argv)

    rc = run("pytest tests", [PY, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider"], ACC)

    if args.live:
        rc |= run("AC03 推荐", [PY, "check_ac03.py"], ACC / "ac03")
        rc |= run("AC04 标签一致性", [PY, "check_ac04.py"], ACC / "ac04")
        rc |= run("AC07 完成度与推荐", [PY, "check_ac07.py"], ACC / "ac07")
        if not args.skip_smoke:
            rc |= run("新关冒烟", [PY, "smoke_new_levels.py",
                                   "--targets", "an,ang,en,eng,in,ing,二声,三声", "--also", "L01"],
                      ACC / "smoke")
        rc |= run("回归基线对比", [PY, "run_baseline.py"], ACC / "baseline")

    print(f"\n退出码: {rc}  （0 = 全部通过）")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
