# 交付 · CMS 人审四态（第14周②）

时间：2026-12-06 22:10　仓库：`voice-study\projects\sound-visualizer-learning-`（分支 `fix/cms-calibration-form`）
状态：**已实现并通过自测**（单元测试 6/6、HTTP 全流程 12 步通过）

## 一、做了什么

| 文件 | 改动 |
|---|---|
| `backend/app/content/review.py`（新增） | 四态状态机与四个动作：`submit_review / approve / reject / unpublish`；`ensure_editable` 编辑守卫；`sync_for_publish` 兼容旧的一键开放接口 |
| `backend/app/content/models.py` | `LevelRow` 增 7 列：`review_status, submitted_at, reviewed_at, reviewer, review_comment, creator, version` |
| `backend/app/db/__init__.py` | `create_all()` 里用现成 `_ensure_column` 补列，并按 `published` 回填 `review_status`（35 关全部落成 `published`，不丢数据） |
| `backend/app/api/routes_admin.py` | 4 个新端点 + 后台列表/详情返回审核字段；`X-Operator` 头声明审核人（百分号编码，支持中文） |
| `backend/app/content/usecases.py` | 保存内容时校验"待审/已发布不可改"、版本 +1、记录 `creator`；一键开放时同步 `review_status` |
| `backend/app/admin_ui/index.html` | 后台列表加「审核」列（草稿/待审/已驳回/已发布 + 驳回原因）、版本列、提交审核/通过/驳回/下架按钮；顶部加「审核人」输入并本地记忆 |
| `backend/seed.py` | 建关时写 `review_status="published"`、`creator="seed"`、`version=1` |
| `backend/test_review_flow.py`（新增） | 6 个回归用例 |

## 二、状态机（与第 6 周 CMS 口径一致）

```
draft ──submit_review──> pending_review ──approve──> published
                              │                        │
                              └──reject（必填原因）──> rejected
rejected ──submit_review──> pending_review（清空上一轮审核人/时间/意见）
published ──unpublish──> draft
```

约束：只有 `draft/rejected` 可改内容；状态只能走流转接口；驳回必填原因；**创建人不可自审**；
`published` 布尔与 `review_status == "published"` 始终同口径。

## 三、验收记录

单测（`pytest test_review_flow.py`）：`6 passed`

HTTP 全流程（真实库、`SVS_PROVIDER=mock`、端口 8126）：

```
/admin 页面 -> 200；管理员登录 -> 200
初始                    审核态=published  开放=True   审核人=—
下架                   审核态=draft      开放=False
草稿态改内容 -> 200（版本 1→2）
提交审核               审核态=pending_review
待审时改内容 -> 409 STATE_CONFLICT
空原因驳回 -> 422 VALIDATION_ERROR
驳回（谢昊原）          审核态=rejected   驳回原因=练习文案里「帮」的收尾说明与示例音不一致
驳回后重提             审核态=pending_review（审核人/原因已清空）
创建人自审 -> 403 SELF_REVIEW_FORBIDDEN
他人通过（彭春粹）       审核态=published  开放=True  审核人=彭春粹  审核时间=2026-12-06T14:01
已发布直接驳回/提交审核 -> 409 STATE_CONFLICT
```

回归：`pytest` 全套 **16 passed / 1 skipped / 1 failed**。唯一失败是 `test_xfyun_parse`（依赖 `docs/` 下的示例 XML，
本机克隆缺该文档），与本改动无关；F0 相关用例这次全部通过（切换到完整文件权限后临时目录清理不再报错）。

## 四、库内现状

```
level 行数=35；review_status 分布={published: 35}
L34: published / creator=C 胡鹏伟 / 审核人=空 / 版本=2
L35: published / creator=C 胡鹏伟 / 审核人=空 / 版本=1
```

## 五、遗留与下一步

1. **审核留痕只到 `level` 行**，没有独立 audit 表（`app.db` 没有 audit_log）。第16周要"可追溯"，建议补一张
   `review_log(level_id, action, operator, comment, created_at)`，约 0.5 天；或先用现有字段凑合。
2. **后台是共享口令**，所以"审核人"靠 `X-Operator` 显式声明，不是登录身份；真要做权限隔离是另一件事。
3. 第16周②要的"人审记录 ≥3 条"，现在可以在 `/admin` 页面点出来：造 3 关分别停在 待审 / 已驳回 / 已发布。
4. 第11周台账里挂着的"创建人不能审核自己"，本次已在代码里拦截（单元测试覆盖）。
