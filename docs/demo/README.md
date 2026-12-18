# 演示数据包与回退

构建于 2026 年 12 月 18 日。主线基线为 `a1f1f3f`，生成数据包的 C 分支代码为 `a29aace`。本地归档使用实际授课文案和语料媒体。录音演示使用本地模拟评分。

## 冻结范围

30 关候选以 L34–L41 为固定范围，再按当前课程的开放顺序选入 22 关。具体清单、备考／职场标签和审核样例见 `manifest.json`。组长确认范围后可将这一版定为团队冻结版。

入库包内开放 30 关，保留目录中其余关卡条目供 CMS 维护。备考和职场入口各提供 L34–L39。L38、L39 的学习示范有一段共同的 in/ing 对照录音，单字检测仍使用各关参考音。

## 交付文件

| 文件 | 用途 |
|---|---|
| `demo-import.zip` | 演示库、课程媒体和 30 关导出 JSON |
| `demo-rollback.zip` | 加入待审和驳回演示记录前的数据库与媒体 |
| `SHA256SUMS.txt` | 校验两个 ZIP 文件 |
| `restore_demo.py` | 恢复到新目录，自动核对哈希、SQLite 外键、关卡数和媒体 |
| `levels-30.json` | 30 关的公开详情和 CMS 内容 |
| `manifest.json` | 构建提交、清单、标签和审核样例 |

## 安装和回退

将交付文件放在同一个目录。按应用的启动文档安装依赖。运行下面任一命令，将 `SVS_DATA_DIR` 指向恢复完成的目录，再启动后端和前端。

```text
python restore_demo.py demo-import.zip ./data-demo
python restore_demo.py demo-rollback.zip ./data-demo-rollback
```

本机离线演示可设置 `SVS_PROVIDER=mock`。访问 `/api/levels` 检查 30 关，再从 `/map`、`/learn/L38` 验证关卡和试听。从 `/admin` 的关卡列表可以展示以下状态。逐步操作见 [CMS 后台操作手册](../CMS后台操作手册.md)。

| 样例 | 入库版 | 回退版 |
|---|---|---|
| L28 | 待审核 | 草稿 |
| L29 | 已驳回，含审核意见 | 草稿 |
| L38 | 已发布，含审核时间与审核人 | 已发布 |
