# 对比数据集 v1（AC05 专属模型对比，第 14 周交付）

- 作者：B 李嘉怡
- 日期：2026-12-05
- 格式：遵循《模型对比数据格式_v1》（第 13 周交付）
- 构成：12 条样本（拼读类 6 + 易混声母类 6），每类 ≥5，满足第 13–14 周起步量
- 状态：标注齐全，待 H 的 `scripts/model_compare.py` 到齐后跑两模型对比生成 `records_v1/`

## 目录结构

```
对比数据集_v1/
├── manifest_v1.jsonl      # 样本清单（12 行，一行一条）
├── data/<发音人>/<词干>_<发音人>.wav   # 自包含音频副本（与清单 sha256 一一对应）
├── records_v1/            # 单条对比记录（H 的脚本生成，当前为空）
├── 验证_whisper/          # 专属模型侧实测输出（asr_diagnose.py，可复现证据）
└── README_v1.md
```

## 选样口径

- 数据源：项目语料库（FV1–FV3、MV1–MV3，共 9839 条 WAV，44.1 kHz 单声道），
  本机经 `D:/corpus_merged` 目录抽取；
- 全部为一声（tone=1）单音节，便于两模型在最小任务上对比；
- **拼读类（6 条）**：普通声母+韵母拼读，覆盖 m / n / l / f / h / y 六个声母，
  发音人 3 女 3 男各一条（ma1、na1、la1、fa1、ha1、ya1）；
- **易混声母类（6 条）**：三对经典易混声母最小对（同韵母 a）：
  b/p（ba1、pa1）、d/t（da1、ta1）、zh/z（zha1、za1），每对取不同性别发音人，
  便于对照送气/平翘舌差异；
- 鼻韵母类（an/ang、en/eng）为 AC06 新关，按 v1 格式预留枚举，本批次不收录；
- 代表字为常用字（八/趴/搭/他/扎/匝/妈/那/拉/发/哈/呀），以拼音标注为准，
  人工复核后填 `annotation.verifiedBy`。

## 标注说明

- `targetSyllable` 由语料库文件名词干提取（如 `ba1` → 声母 b / 韵母 a / 一声），
  `annotation.source` 记为「语料库文件名词干」；
- 声母/韵母切分口径与 `scripts/asr_diagnose.py`、`backend/app/pinyin_utils.py` 一致
  （零声母音节 initial 为空串；y/w 按声母处理）；
- 全部样本 `annotation.verifiedBy = null`，人工复核后回填。

## 可复现验证（专属模型侧实测）

已用 `scripts/asr_diagnose.py`（whisper-small，temperature=0，CPU）对 12 条样本
全部跑通，输出在 `验证_whisper/`。结果摘要（2026-12-05）：

| 样本 | 识别结果 | 结论 |
|---|---|---|
| ma1/la1/ha1/ya1/pa1/ta1 | 单音节命中 | 三部位全 pass |
| zha1 | 识别为「炸」（zhà） | 声调 fail（一声→二声） |
| ba1 | 幻觉「拜拜」（2 音节） | final/tone fail |
| na1/fa1/da1/za1 | 无汉字输出（"Nah"/"Faaaa"/空/日文） | 无法对齐 |

要点：专属模型侧对孤立短音节存在识别失败与幻觉（详见《声学诊断文档_v1》第 5 节）；
这些样本进入对比时按 v1 格式对齐规则记 `aligned=false`，入待复核清单。
这也说明选样不能只选"好录"的音节——失败样本正是两模型差异所在。

## 复现方法

```bash
# 1) 重建清单校验（可选）：sha256 与时长已写入 manifest
python _build_dataset.py   # 在 Documents/第14周交付_李嘉怡/ 下

# 2) 专属模型侧（whisper-small，结果可复现）：
python scripts/asr_diagnose.py datasets/compare_v1/data/FV1/ma1_FV1.wav --expected ma1 --out out.json

# 3) 通用模型侧（讯飞 ISE）与两模型对比：
#    等 H 的 scripts/model_compare.py 到齐后按《模型对比数据格式_v1》第 2、3 节执行
```

## 待办与依赖

1. **H**：交付 `scripts/model_compare.py`（第 13 周遗留，截至 12-05 尚未推送），
   跑通两模型对比并生成 `records_v1/` 与 `report_v1.json`；
2. **B/H/Z0**：《模型对比数据格式_v1》第 4 节四个会签点待拍板（第 15 周组会）；
3. 人工复核代表字与标注后回填 `verifiedBy`；
4. 第 15 周按分工表扩到 ≥30 条（补易混对 g/k、j/q/x、n/l 及鼻韵母类）。
