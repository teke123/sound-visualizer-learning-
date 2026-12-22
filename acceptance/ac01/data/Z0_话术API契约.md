# 话术 API v1 测试方案 + Badcase 记录

> 编制：Z0 林愉钧
> 日期：2026-12-04
> 验收标准：3类检测结果均返回合规话术；无字段漂移

---

## 1. 测试范围

| 测试维度 | 覆盖项 |
|---|---|
| 3类检测结果 | 全 pass / 含 fail / 含 unknown |
| 2类任务 | 拼读类 / 易混声母类 |
| 话术来源 | LLM 话术 / 规则回落话术 |
| 断网回落 | LLM 超时 / LLM 返回非 JSON / verdict 篡改 |

---

## 2. 测试用例

### TC-01：拼读类 全 pass（LLM 可用）

**请求：**
```json
{
  "model": "qwen-local",
  "messages": [{"role": "system", "content": "..."}, {"role": "user", "content": "..."}],
  "diagnostic_context": {
    "sampleId": "FV1-a1-0001",
    "taskClass": "拼读类",
    "targetSyllable": {"text": "啊", "pinyin": "a1", "initial": "", "final": "a", "tone": 1},
    "verdict": {"initial": "pass", "final": "pass", "tone": "pass"},
    "phenomena": {"description": "韵母 a 发音清晰，音调准确", "errorType": null, "errorDetail": null},
    "acoustic": {"f0Mean": 220.5, "f0Range": [180, 260], "durationSec": 0.72},
    "speakerBackground": {"dialect": "粤语区", "nativeLanguage": "粤语", "ageGroup": "6-8岁"}
  }
}
```

**检查点：**
- [ ] response.choices[0].message.content 可解析为 JSON
- [ ] JSON.verdict == 请求 verdict（字段一致）
- [ ] JSON.source == "llm"
- [ ] JSON.speech 教学四字段齐全（phenomenon/possibleCause/cue/practice，与 P09 口径一致）
- [ ] 话术无禁用词（笨/蠢/错了/不合格/差）
- [ ] 话术总长度 80-150 字（整段），且单字段不超上限（phenomenon 40 / possibleCause 30 / cue 30 / practice 40）

### TC-02：易混声母类 含 fail（LLM 可用）

**请求 diagnostic_context.verdict：**
```json
{"initial": "pass", "final": "fail", "tone": "pass"}
```
**phenomena：**
```json
{"description": "声母 b 发音正确", "errorType": "鼻韵母混淆", "errorDetail": "an 读成 ang"}
```

**检查点：**
- [ ] verdict 一致（pass/fail/pass）
- [ ] phenomenon 包含 errorDetail 信息
- [ ] possibleCause 包含方言背景 + 原因解释
- [ ] practice 包含具体练习动作
- [ ] 话术语气鼓励，不负面

### TC-03：含 unknown（LLM 可用）

**请求 diagnostic_context.verdict：**
```json
{"initial": "unknown", "final": "unknown", "tone": "unknown"}
```

**检查点：**
- [ ] verdict 一致（全 unknown）
- [ ] phenomenon 提示录音不清晰
- [ ] practice 建议重录

### TC-04：LLM 超时回落

**模拟方式：** 将 LLM 调用超时设为 1ms（mock 环境直接跳过 LLM）

**检查点：**
- [ ] response.model == "rule-template"
- [ ] JSON.source == "rule_fallback"
- [ ] verdict 一致
- [ ] latencyMs < 10

### TC-05：LLM 返回非 JSON 回落

**模拟方式：** mock LLM 返回纯文本

**检查点：**
- [ ] 自动回落到规则模板
- [ ] verdict 一致
- [ ] source == "rule_fallback"

### TC-06：verdict 篡改检测

**模拟方式：** mock LLM 返回 verdict 被修改的结果

**检查点：**
- [ ] 系统检测到 verdict 不一致
- [ ] 自动回落到规则模板
- [ ] 日志记录篡改事件

---

## 3. 测试执行

### 环境准备
```bash
# 启动 mock 服务
cd Z0_交付物/mock
pip install fastapi uvicorn
python api_llm_chat_mock.py
```

### 批量测试
```bash
# 用评测集批量调用
python run_tests.py --eval-set ../第14周/评测集_v3.jsonl --endpoint http://localhost:8000/api/llm/chat
```

### 通过标准

| 指标 | 目标 | 说明 |
|---|---|---|
| verdict 一致率 | 100% | 所有用例 verdict 前后一致 |
| 格式合规率 | 100% | 所有响应可解析为 JSON |
| 回落成功率 | 100% | 触发回落条件时均成功回落 |
| 禁用词检出率 | 0% | 话术中不出现禁用词 |
| 话术长度合规率 | ≥95% | 80-150 字范围内 |

---

## 4. Badcase 记录模板

### Badcase 记录表

| 编号 | 日期 | 样本ID | 任务类 | 触发场景 | 问题类型 | 问题描述 | 输入verdict | 输出verdict | 话术片段 | source | 处理状态 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| BC-001 | 2026-12-03 | FV1-a1-0001 | 拼读类 | LLM正常 | verdict漂移 | LLM将pass改为fail | pass/pass/pass | pass/fail/pass | "你这次..." | llm | 已回落 |
| BC-002 | | | | | | | | | | | |
| BC-003 | | | | | | | | | | | |

### Badcase 分类

| 类型代码 | 类型名称 | 判定标准 | 处理方式 |
|---|---|---|---|
| V-DRIFT | verdict 漂移 | 输出 verdict ≠ 输入 verdict | 自动回落 + 记录 |
| F-INVALID | 格式无效 | LLM 返回非 JSON | 自动回落 + 记录 |
| W-BANNED | 禁用词 | 话术含禁用词表中的词 | 标记 + 人工复核 |
| L-OVER | 超长 | 话术总长 >150 字 | 标记 + 人工复核 |
| L-UNDER | 过短 | 话术总长 <80 字 | 标记 + 人工复核 |
| S-MISS | 字段缺失 | 四字段有空值（possibleCause/cue 允许空） | 检查 phenomenon/practice 不为空 |
| T-OFFTOPIC | 偏题 | 话术与诊断信息不相关 | 人工复核 |

### 禁用词表

| 类别 | 禁用词 |
|---|---|
| 负面评价 | 笨、蠢、错了、不合格、差、糟糕、失败 |
| 元词汇 | AI、模型、系统、程序、算法、机器 |
| 医学 | 诊断、病症、异常、障碍、缺陷 |
| 不当表述 | 太难了、你不会、你不行 |

---

## 5. 联调记录（与 P09 / D 简俊腾）

| 日期 | 联调项 | 结果 | 备注 |
|---|---|---|---|
| 2026-12-03 | P09 调用 /api/llm/chat 获取话术 | 待测 | D 前端并排视图 |
| 2026-12-03 | 规则话术 vs LLM 话术并排切换 | 待测 | ResultPage.vue |
| 2026-12-04 | 3条 badcase 修复确认 | 待测 | 无字段漂移 |

---

## 6. 会签

| 方 | 确认内容 | 状态 |
|---|---|---|
| Z0 林愉钧 | 测试方案 + badcase 分类 | 已交付 |
| D 简俊腾 | P09 联调通过 | 待确认 |
| A 淦喻民 | diagnostic_context 字段一致 | 待确认 |
