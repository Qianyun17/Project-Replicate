# Tally

## 本方名称与版本
- **基础复刻版**：Tally Local（`v1.0.0-local`，当前目录 `04 程序源码/index.html`，纯前端 19 项核心能力）
- **升级全栈版**：Tally AI Collector（已合并至当前目录下的 [升级版-AI补件助手/README.md](升级版-AI补件助手/README.md)，入口为 `升级版-AI补件助手/04 程序源码/server.py` + `index.html`，含 Python 后端 + SQLite + 真实附件落盘 + 多轮补件核验与折算比价）
- **交付入口**：`04 程序源码/index.html`（基础版） / `升级版-AI补件助手/04 程序源码/server.py`（升级全栈版）

## 用途与本方范围
- **用途**：面向需要离线/本地搭建文档式条件表单、收集结构化答卷与导出 CSV 的个人与业务团队（如售后补件、供应商报价收集、运营表单）。
- **本方已实现范围（F001–F019）**：文档式标题/正文、`/` 斜杠建块、`⋮⋮` 块菜单删改排序、`Cmd/Ctrl+Z` 撤销、`/page` 分页与 `/thank` 感谢页、`/logic` 与 `Cmd/Ctrl+Shift+L` 双入口条件逻辑、`/hidden` 隐藏字段与 URL 参数透传、`@` 答案引用、`/calc` 安全计算、`/file` 上传与 10 MB 校验、`Customize` 明暗主题与主色、`Preview` 零污染试填、`Publish` 不可变快照、`Share` 链接与三种嵌入代码、必填校验与提交、`Submissions` 查看/RFC 4180 CSV 导出/删除、`Settings` 关闭/限额/密码/防重、多表单隔离与浏览器重开持久化。
- **受限未实现范围（R020–R024）**：外部邮件真实发信、Webhooks/第三方 OAuth 实时推送、Pro Partial Submissions、Pro/Business 团队工作区/域名/CSS/Stripe 收款/Ask AI 及 Tally REST API，均保留于范围复核受限清单及恢复条件。

## 参考链接
- 原版官网：https://tally.so/
- 官方帮助中心：https://tally.so/help/features · https://tally.so/pricing
- Notion 既有拆解：https://app.notion.com/p/43169e23df9f8130b7cce87dc6c1b415

## 样例与预期结果
- **主样例（售后补件表单）**：创建标题与 `/short` 订单号、`/multiple` 问题类型与 `/logic` 条件分支、`/hidden` `ticket_id`、`/thank` `@ticket_id` 引用；发布后带 `?ticket_id=TK-2026-01` 提交，感谢页渲染 `已收到工单 TK-2026-01 的补充材料`，Submissions 导出含完整字段的 CSV，开启限额 1 或 Email 防重后二次提交被拦截。
- **独立新样例（供应商报价收集表）**：完整验证见 `05 测试与验收/independent.py` 与 `05 测试与验收/F001-本方.json`–`F019-本方.json`。
