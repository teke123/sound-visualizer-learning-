# 用于 LLM 发音建议的声学材料

该功能从学习者录音和声母、韵母时间对齐中提取声学测量，生成结构化数值与六类复合图像。产品在关卡评分任务的 `finalizing` 阶段生成 `pronunciationEvidence`；结果页展示图像并提供数据下载。大模型反馈材料（`llm_input`）即在线发音建议链路发给模型的实际输入，由 `app/detection/pronunciation_advice.py` 统一组装，随检测结果一并下发。

## 输入

产品分析使用 44.1 kHz 单声道录音、评分服务返回的音节及音素时间戳、受理录音时保存的个人音域快照和已有元音空间标定。音域由项目现有的标定与自适应机制提供。个人元音空间中的 `overall` 用于 F1/F2 的 z 分数换算，`i/u/a` 锚点用于元音图的背景三角形；数据含 `speaker_max_formant` 时用于 Burg 共振峰分析上限。

当前产品的标准参考字段为 `null`。命令行可显式输入一条参考录音及其对齐结果，供独立分析使用。

## 图像

产品管线按关卡目标声音类型选择图像：`P01` 总览常驻；声母目标按发音方式映射类别图（塞音→P03、塞擦音→P03+P04、擦音→P04、鼻音声母→P05、l/r→P06），鼻韵尾目标增加 P05，韵母/声调/元音目标出 P02，整音（syllable）练习发全部适用图；录音中不存在的声音类别对应的图不会渲染。这些图像即大模型的输入图像（目标音节面板第一张，类别图随后逐张发送），结果页图库与之同源。

命令行 `--goal` 走另一套按目标方向精选的逻辑，单次最多四张。

| 文件 | 图中数据 | 适用内容 |
| --- | --- | --- |
| `P01_overview_prosody.png` | 波形、相对强度、音素与时长、0–5 kHz 宽带和窄带语谱、F1/F2/F3、事件边界、五度值和对应 Hz 轴。 | 所有录音 |
| `P02_tone_vowel_norm.png` | 每音节 21 点五度曲线、Chao 调值、个人音域数值、固定 Bark 坐标中的单元音稳态点或滑动元音轨迹，以及 i/u/a 三角形。 | 所有录音 |
| `P03_plosive_affricate.png` | 局部波形、0–12 kHz 宽带和 0–5 kHz 窄带语谱、高频摩擦与中频气流包络；除阻、摩擦结束、浊音起点、VOT 和分段时长。 | 塞音、塞擦音 |
| `P04_sibilant_spectrum.png` | 摩擦频谱、谱峰、重心、标准差、偏度、峰度及相对元音电平差；f/h 等非咝音擦音的频谱带起点自动降至 1500 Hz。 | 擦音、塞擦音 |
| `P05_nasal_dynamics.png` | 鼻音及元音的宽带、窄带语谱，F1/F2/F3、鼻尾起点和时长、ΔF2、A1−P0 与中低频能量差。 | 鼻声母、鼻韵尾 |
| `P06_approximant_transition.png` | 边音或 r 的宽带、窄带语谱，F1/F2/F3 过渡、F3 谷值或 ΔF1、谐噪比与高频电平。 | l、r |

命令行 `--goal` 的精选规则：`general` 优先选总览、声调元音图，再按音素类别补充局部图；`tone` 选总览与声调元音图；`vowel` 选总览与声调元音图，鼻韵尾增加鼻音图；`initial` 选总览及对应声母图；`nasal` 选总览、鼻音图和声调元音图。

## 数值与图像的关系

一条录音共用一组基频、强度、共振峰、声门脉冲、语谱和事件时间点。各图按相同时间锚点显示数据。`measurements` 记录目标音、音素与音节时长、声调 21 点 Hz/五度值、元音 11 点 F1/F2/F3、稳态共振峰、Bark 稳态位置与波动范围、稳态位移、轨迹长度、塞音 VOT、塞擦音分段、摩擦频谱矩、鼻音过渡和边音/r 特征。测量状态位于 `reliability`，参考对比项的有效性位于 `can_use`。

`llm_input` 是发音建议链路发给大模型的实际输入：`system` 为教练提示词，`context` 含音节判定、发音要领、现象、评分、自动测量数值与 `figureImages` 图像顺序，`audio` 说明随请求发送的录音 WAV，`image` 为按判错部位渲染的目标音节面板快照（Base64 PNG，对照重录的上一轮恢复依赖它），`imageNames` 为全部发送图像的顺序清单；类别图数据随证据载荷 `images` 下发（与模型输入严格同源），前端下载时合并为完整输入。

## 独立运行

在 `backend/` 目录执行：

```sh
python -m app.acoustics.pronunciation_figures --audio learner.wav --alignment alignment.json --output output --goal initial
```

输出目录包含 `measurements.json` 和所选 PNG。`--all-figures` 生成全部适用图像；`--vowel-space` 可传入个人元音空间 JSON；`--pitch-range LOW HIGH` 提供个人音域；`--reference`、`--reference-alignment` 和 `--reference-pitch-range` 用于显式参考录音。

测量参数与调用流程详见 [音频分析图像功能说明](音频分析图像功能说明.md)。
