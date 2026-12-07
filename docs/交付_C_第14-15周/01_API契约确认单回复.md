# 对《API 契约确认单》的回复（C 胡鹏伟）

核对基准：main @ `be9bc9a` 的实际路由、Pydantic 响应模型，以及同一 commit 的 `src/api/generated/schema.d.ts`（两处已交叉核对，字段一致）。

## 一、逐条回复

### 1. `GET /api/levels` —— 有差异（字段清单与实际不符）

实际响应由三段组成：

- `levels[]`（LevelSummary）：`id`、`order`、`layer`、`type`、`targetSound`、`pinyin`、`representativeChar`、`title`、`phonology`、`demoMediaId`、`availability`，其中 `layer` 取值 `vowel | initial | syllable`，`availability` 取值 `open | closed`
- `skeleton[]`（未开放的骨架）：`id`、`order`、`layer`、`targetSound`、`availability`（恒为 `closed`）
- `confusablePairs[]`

确认单里列的以下字段**在本接口不存在**：`published`（开放态由 `availability` 表达）、`skeletonPublic`（未开放骨架单独在 `skeleton[]`）、`tags`、`professional.description`、`sampleMediaId`、`referenceSpeakerId`、`nav`。这些字段只在详情接口出现。

`src/api/generated/schema.d.ts` 的 `LevelSummary` / `LevelSkeleton` 与上述一致，确认单的清单与该文件也对不上。

### 2. `GET /api/levels/{id}` —— 有差异

实际字段：`id`、`order`、`layer`、`type`、`targetSound`、`pinyin`、`representativeChar`、`title`、`tags`、`phonology`、`nav`、`articulation`、`demos`、`quizzes`、`practice`、`professional`、`detection`。

嵌套结构：

- `nav`：`prev`、`next`、`confusables`（后两者可为空）
- `articulation`：`media[{mediaId, kind, altText, component}]`、`model3dMediaId`
- `demos[]`：`mediaId`、`speed`（`normal | slow`）、`voice`
- `quizzes[]`：`id`、`stimulusMediaId`、`prompt`、`options[{text, mediaId}]`、`answerIndex`、`explanation`
- `detection`：`promptText`、`sampleMediaId`、`allowedMetrics`

差异点：没有 `published`、`skeletonPublic`、`referenceSpeakerId`；`sampleMediaId` 在 `detection` 内而不是顶层；`demos` 元素没有 `ref`（`ref` 只存在于种子文件）；`nav` 除 `confusables` 还有 `prev`、`next`。

### 3. `GET /api/articles`、`GET /api/articles/{slug}` —— 有差异

- 列表项：`slug`、`title`、`category`、`summary`、`demoMediaId`、`relatedLevelIds`
- 详情：`slug`、`title`、`category`、`summary`、`markdown`、`demo{mediaId, text}`、`practice[{title, instruction}]`、`references[{title, source, license}]`、`relatedLevels[]`

差异点：没有 `categoryId`（`category` 是分类名称字符串，不是外键 id）；公开响应没有 `published`（只返回已发布的）；`demoText` 实际是 `demo.text`。

### 4. `POST /api/feedback`、`POST /api/feedback/wishes` —— 有差异

- `/api/feedback` 请求体：`sourcePage`、`type`、`content`、`articleSlug`、`levelId`、`recordingId`、`subtype`、`rating`（`type` 必填，其余可选）
- `/api/feedback/wishes` 请求体：`content`（必填）、`searchQuery`
- 两者响应均为 `{feedbackId}`

差异点：请求体没有 `kind` 字段，`kind`（`issue` / `wish`）由服务端按调用的路径写入；`searchQuery` 只在 wishes 接口；确认单里没有列出 `content`，但它在两个请求体里都存在。

### 5. `GET /api/recordings`、`GET /api/recordings/{id}` —— 有差异

- 没有 `GET /api/recordings` 列表接口；列表是 `GET /api/me/recordings`，响应 `{recordings: [...], nextCursor}`，游标分页
- 列表元素（ArchiveRecordingSummary）：`recordingId`、`audioId`、`levelId`、`createdAt`、`verdict`、`qualityAdvice`、`score`
- 单条 `GET /api/recordings/{id}`：`{recording: RecordingDTO, result}`；`RecordingDTO` 为 `recordingId`、`audioId`、`levelId`、`status`（`processing | completed | failed`）、`stage`（`queued | analyzing | scoring | finalizing`）、`error`、`createdAt`
- 评分未完成时返回 `202` + `Retry-After`
- 另有 `DELETE /api/recordings/{id}`

差异点：字段是 `recordingId` 而不是 `id`；DTO 里没有 `outcome`、`attempt`、`completedAt`；`result` 是响应中的兄弟字段，不在 DTO 内。

### 6. `GET /api/recordings/{id}/pronunciation-advice` —— 一致

响应 `{status, items}`，`status` 取值 `pending | ready | unavailable`。

`items[]` 是两种结构，用 `status` 区分：

- `explained`：`index`、`text`、`pinyin`、`part`（`initial | final | tone`）、`status`、`analysis`、`nextAction`
- `unable_to_assess`：`index`、`text`、`pinyin`、`part`、`status`、`reasonCode`（`poor_audio | insufficient_evidence | conflicting_evidence`）

### 7. `GET /api/pitch-calibration/sessions`、`/sessions/{id}`、`/sessions/{id}/takes` —— 有差异

- 没有 sessions 列表接口，也没有 `GET /sessions/{id}/takes`
- 实际路由：`GET /api/pitch-calibration`（标定信息）、`POST /api/pitch-calibration/sessions`（创建或取回会话）、`GET /api/pitch-calibration/sessions/{id}`（返回会话，**`takes` 数组在会话对象里**）、`POST /api/pitch-calibration/sessions/{id}/takes`（提交一次录音）、`POST /api/pitch-calibration/sessions/{id}/complete`（触发音域计算）
- take 元素：`audioId`、`kind`（`vowel | pitch`）、`vowel`、`ordinal`、`status`（`accepted | replaced`）、`measurements`（键值不固定）、`createdAt`
- 排序：按 `CalibrationTakeRow.id` 升序，不是 `ordinal`

### 8. `GET /api/search` —— 有差异

- 请求参数是 `q`，不是 `query`；响应 `{results, near, query}`，`query` 是回显
- 结果项结构与 `LevelSummary` 相同
- 匹配字段共 5 个：`target_sound`、`pinyin`、`title`（已拆列）+ `representativeChar`、`tags`（仍在 content JSON 内）
- 排序口径：按命中分数降序、同分按 `order` 升序，最多返回 10 条。分数档为：目标音精确 100、拼音精确 95、代表汉字相等 90、拼音包含 70、标签相等 65、整段文本包含 50，其余走汉字→声母/韵母映射（60/40）
- 无结果时用 `near` 兜底：先取目标音被查询词包含的关（最多 3 关），再退到同层前 3 关

按三列过滤会失去"代表汉字"和"标签"两类命中；拼音映射与 `near` 兜底是应用层逻辑，SQL 列过滤无法等价。

### 9. `GET/POST /api/admin/levels/*`、`/api/admin/articles/*` —— 一致

- 关卡保存：`PUT /api/admin/levels/{id}`，请求体 `{"content": {...}}`，返回 `{"levelId": "..."}`
- `content` 的键与详情接口的非表字段一致：`title`、`targetSound`、`pinyin`、`representativeChar`、`tags`、`phonology`、`articulation`、`demos`、`quizzes`、`practice`、`professional`、`detection`、`confusables`；`id`、`order`、`layer`、`published` 是表字段，不在请求体里
- 预检：`POST /api/admin/levels/{id}/precheck`，返回 `{levelId, ok, missing: []}`
- 开放/发布：`PUT /api/admin/levels/{id}/published`，请求体 `{published: bool}`
- 文章保存：`POST /api/admin/articles`、`PUT /api/admin/articles/{slug}`，请求体同为 `{"content": {...}}`；发布用 `PUT /api/admin/articles/{slug}/published`
- 分类：`{name, sort}`

### 10. `GET/POST /api/admin/feedback*` —— 一致，补字段与枚举

- 只有 `GET /api/admin/feedback?status=&kind=` 与 `PUT /api/admin/feedback/{id}`，没有 POST
- 列表元素：`id`、`kind`、`sourcePage`、`type`、`subtype`、`content`、`searchQuery`、`levelId`、`articleSlug`、`rating`、`status`、`createdAt`（按创建时间倒序，最多 200 条）
- 更新请求体：`{status: string}`；`status` 枚举为 `pending | adopted | rejected`
- 另有 `handled_by`、`handled_at` 两个字段记录处理人与时间

## 二、三个必答问题

**搜索口径**
匹配 5 个字段：`target_sound`、`pinyin`、`title` 已拆列；`representativeChar` 与 `tags` 仍在 content JSON 内。只查三列会丢两类命中。另外搜索结果依赖汉字→声母/韵母映射与 `near` 兜底，这两段是应用层逻辑，等价的 SQL 列过滤写不出来。排序口径见第 8 条。

**advice 枚举是否有第四态**
外层只有 `pending | ready | unavailable` 三态，没有第四态。`items` 内层还有两个 `status` 值：`explained` 与 `unable_to_assess`，后者带 `reasonCode`（三种）。两层枚举不要合并；字段已在 OpenAPI 类型中固定。

**takes 排序**
按 `CalibrationTakeRow.id` 升序，不是 `ordinal` 升序。`ordinal` 表示同一元音的第几次，不参与排序。内联成 JSON 数组后保持同一顺序即可。

## 三、结论汇总

10 条中 3 条一致（第 6、9、10 条），7 条有差异（第 1、2、3、4、5、7、8 条）。3 个问题均已回复。
