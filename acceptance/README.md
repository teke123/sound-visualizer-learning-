# acceptance —— 验收测试套件（成员 H / 梁熙贤）

2.0 六项验收的自动化检查与回归工具，**可独立运行**（pytest 部分不需要后端）。

## 怎么跑

```bash
cd acceptance
python -m pytest tests -q        # 89 passed / 1 skipped（不依赖后端）
```

需要后端的检查（先确保 `127.0.0.1:8000` 在跑）：

```bash
python ac03/check_ac03.py        # AC03 推荐组件（13 项）
python ac04/check_ac04.py        # AC04 标签切换一致性（9 项）
python ac07/check_ac07.py        # AC07 完成度与推荐（16 项，含 1 次真实检测）
python smoke/smoke_new_levels.py --targets "an,ang,en,eng,in,ing,二声,三声" --also L01
python baseline/run_baseline.py  # 与 baseline/baseline.json 对比（head: a1f1f3f）
```

或者一条命令：

```bash
python run_all.py            # 只跑用例
python run_all.py --live     # 再跑需要后端的检查（会消耗讯飞配额）
```

## 目录

| 路径 | 说明 |
|---|---|
| `tests/` | 89 项用例：AC01 契约（Z0 20 条评测集 × 6 检查点）+ AC01 结论指纹 + 模型对比格式/过渡态 |
| `ac01/` | AC01 判据：`consistency.py`（结论指纹）、`contract.py`（Z0 检查点校验）、`eval_set.py`（读评测集）、`data/` |
| `ac03/check_ac03.py` | AC03 推荐组件（`NextLevelSuggestions.vue`）检查 13 项 |
| `ac04/check_ac04.py` | AC04 标签切换同关内容一致（9 项） |
| `ac07/check_ac07.py` | AC07 完成度与推荐链路（16 项，动态取当前顺序的第一关/下一关） |
| `smoke/smoke_new_levels.py` | 新关冒烟：搜索/地图/详情/检测四段；语料找不到时退回本关示范音 |
| `baseline/` | `run_baseline.py` + `baseline.json`（7 个套件，head 写在 json 里） |
| `datasets/` | `samples_format_demo/` 示例数据集（2 条，音频为真实语料）+ `make_sample.py` |
| `stability/e2e_async_test_ascii.py` | 异步/故障注入自测副本（202 / down / timeout） |

## 依赖与前置

- 仓库 `HEAD` 为准；`baseline/baseline.json` 记的 `head` 是它冻结时的提交。
- 需要后端的检查：后端在 `127.0.0.1:8000`，且 `CORPUS_DIR` 指向语料库（`.env` 或环境变量）。
- `model_compare` 的脚本正式位置在仓库 `scripts/model_compare.py`（与这里的测试对应用）。
- 注册限流 `5 次/小时/IP`：`ac07` / `smoke` 连跑前请重启后端。

## 说明

- 本目录只放测试/检查工具，不含业务实现。
- 报告文档（六项回归 / 稳定性 / 归档）在交付目录，不在仓库内。
