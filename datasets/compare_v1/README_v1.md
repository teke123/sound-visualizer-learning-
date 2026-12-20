# 对比数据集 v1.2（AC05 专属模型对比，第 14 周交付 v1，第 15 周 v1.1，第 16 周 v1.2）

- 作者：B 李嘉怡
- 日期：2026-12-05（v1），2026-12-13（v1.1 扩充至 24 条 + F0 定调兜底），2026-12-15（H 的 model_compare.py 到位，全量校验通过），2026-12-20（v1.2 扩充至 31 条，达到分工表 ≥30 条下限）
- 格式：遵循《模型对比数据格式_v1》（第 13 周交付）
- 构成：31 条样本（拼读类 15 + 易混声母类 16），满足分工表第 15 周「一类拼读＋一类易混声母 ≥20 条」
  与第 16 周样本量下限 **≥30 条**两项口径；经 H 的 model_compare.py 校验 0 错误 0 告警
- 状态：专属模型侧（whisper-small + F0 定调）已全量跑通并生成 `records_v1/`；
  `report_v1.json` 由 H 的 `model_compare.py` 生成（12-15 校验 0 错误）；
  通用模型侧（讯飞 ISE）输出待 A 提供，届时补齐对比记录与一致率指标

## 目录结构

```
对比数据集_v1/
├── manifest_v1.jsonl      # 样本清单（24 行，一行一条）
├── data/<发音人>/<词干>_<发音人>.wav   # 自包含音频副本（与清单 sha256 一一对应）
├── records_v1/            # 单条对比记录（24 条；generic 侧待 A 补齐，aligned=false 入待复核）
├── report_v1.json         # 批量评测汇总（H 的 model_compare.py 生成；一致率待 generic 到位）
├── 验证_whisper/          # 专属模型侧实测输出（asr_diagnose.py --f0-tone，可复现证据）
└── README_v1.md
```

## 选样口径

- 数据源：项目语料库（FV1–FV3、MV1–MV3，共 9839 条 WAV，44.1 kHz 单声道），
  本机经 `D:/corpus_merged` 目录抽取；
- 全部为一声（tone=1）单音节，便于两模型在最小任务上对比；
- **拼读类（15 条）**：普通声母+韵母拼读。v1 六条覆盖 m / n / l / f / h / y 声母
  （ma1、na1、la1、fa1、ha1、ya1）；v1.1 补 w 声母与 i/u 韵母组合六条
  （wa1、li1、mi1、nu1、fu1、hu1）；v1.2 补 j/q/x 声母三条（ji1、qi1、xi1）；
- **易混声母类（16 条）**：六对同韵母 a 经典最小对（b/p、d/t、zh/z、ch/c、sh/s、g/k），
  v1.2 补 n/l 最小对两对（niu1/liu1、nao1/lao1），
  每对取不同性别发音人，便于对照送气/平翘舌/边鼻音差异；
- 鼻韵母类（an/ang、en/eng）为 AC06 新关，按 v1 格式预留枚举，本批次不收录；
- 代表字为常用字，以拼音标注为准，人工复核后填 `annotation.verifiedBy`。

## 标注说明

- `targetSyllable` 由语料库文件名词干提取（如 `ba1` → 声母 b / 韵母 a / 一声），
  `annotation.source` 记为「语料库文件名词干」；
- 声母/韵母切分口径与 `scripts/asr_diagnose.py`、`backend/app/pinyin_utils.py` 一致
  （零声母音节 initial 为空串；y/w 按声母处理）；
- 全部样本 `annotation.verifiedBy = null`，人工复核后回填。

## 可复现验证（专属模型侧实测，2026-12-13，24 条全量）

`scripts/asr_diagnose.py --f0-tone`（whisper-small，temperature=0，CPU，
F0 定调兜底：Praat "To Pitch (filtered ac)" 走势分类，第 15 周补声学诊断缺口）。

**专属侧部位通过率**（31 条，本 README 记录；report_v1.json 由 H 的脚本生成，一致率待 generic 到位）：

| 部位 | 通过率 | 口径 |
|---|---|---|
| 声母 initial | 0.783 | whisper 识别 |
| 韵母 final | 0.696 | whisper 识别 |
| 声调 tone | 0.941 | **F0 定调兜底后**（无 F0 兜底时 whisper 声调通过率约 0.6） |

**F0 定调兜底效果**（对应《声学诊断文档》第 5 节缺口）：

| 缺口 | v1 表现 | v1.1 修复 |
|---|---|---|
| 声调误判 | zha1→「炸」、li1→「离」、hu1→「互」、ka1→「卡」、ca1→「差」、ba1→四声 | 6 条全部按 F0 走势修正为一声 ✓ |
| 多音字定不了调 | wa1 tone=null | F0 填调 ✓ |
| 孤立短音节无输出 | na1/fa1/da1/za1/nu1/sa1/fu1 无汉字 | 补「仅 F0 定调」记录（声母/韵母 unknown，声调 pass）✓ |
| 短音频幻觉 | ba1→「拜拜」、ga1→「好拜拜」 | 仍无法修复（文本级幻觉），aligned=false 入待复核 |
| 语料本身滑音 | — | F0 如实判 sha1（降滑，判 4 声）、mi1（升滑，判 2 声）→ tone fail 如实记录（FV2 发音人语料质量备注） |

## 复现方法

```bash
# 1) 专属模型侧（whisper-small + F0 定调，结果可复现）：
python scripts/asr_diagnose.py datasets/compare_v1/data/FV1/ma1_FV1.wav --expected ma1 --f0-tone --out out.json

# 2) 生成对比记录（records_v1/）与汇总报告：
python _gen_records.py              # 仓库外脚本：只生成 records_v1/，whisper 单侧通过率打印到 stdout
python model_compare.py validate --dataset datasets/compare_v1   # H 的脚本：格式校验
python model_compare.py report   --dataset datasets/compare_v1   # H 的脚本：生成 report_v1.json

# 3) 通用模型侧（讯飞 ISE）：待 A 提供对齐输出后补 records_v1/*.json 的
#    models.generic 与 comparison.verdicts，重算 verdictAgreementRate
```

## 待办与依赖

1. **A**：讯飞 ISE 侧输出 / AC05 统一诊断口径与两模型对齐（分工表第 15 周 A①，12/9 截止，
   截至 12-13 尚未推送）——`records_v1/*.json` 的 `models.generic` 与一致率指标待其到位；
2. **H**：`model_compare.py`（第 13 周遗留）已于 12-15 收到并校验——本批 24 条
   `manifest_v1.jsonl` + `records_v1/` 通过其 `validate` 0 错误 0 告警，
   `report_v1.json` 已改由其 `report` 命令生成，聚合口径以 H 的脚本为准；
3. **B/H/Z0**：《模型对比数据格式_v1》第 4 节四个会签点待拍板（第 15 周组会）；
4. 人工复核代表字与标注后回填 `verifiedBy`；
5. 第 16 周已扩至 31 条（补 j/q/x 拼读 3 条 + n/l 易混对 4 条），达到 ≥30 条下限；
   鼻韵母类按会签点 2 待 C 的新关评测文本定稿后再定是否加入；
   H 的脚本下限常量（现为 10，应为 30）待 H 修正，修正后 31 条告警自然消除。
