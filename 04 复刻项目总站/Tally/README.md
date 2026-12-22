# Tally

[本次上传与验收情况](本次上传.md) · [原版与复刻版功能对比表](原版与复刻版功能对比表.md)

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


<!-- RAE project sections -->
## 项目目录

- **00 项目管理** · [AI接手说明.md](00%20%E9%A1%B9%E7%9B%AE%E7%AE%A1%E7%90%86/AI%E6%8E%A5%E6%89%8B%E8%AF%B4%E6%98%8E.md)、[人工介入事项.md](00%20%E9%A1%B9%E7%9B%AE%E7%AE%A1%E7%90%86/%E4%BA%BA%E5%B7%A5%E4%BB%8B%E5%85%A5%E4%BA%8B%E9%A1%B9.md)、[任务分配.md](00%20%E9%A1%B9%E7%9B%AE%E7%AE%A1%E7%90%86/%E4%BB%BB%E5%8A%A1%E5%88%86%E9%85%8D.md)
- **01 产品需求** · [功能清单.json](01%20%E4%BA%A7%E5%93%81%E9%9C%80%E6%B1%82/%E5%8A%9F%E8%83%BD%E6%B8%85%E5%8D%95.json)
- **02 技术设计** · [probe.py](02%20%E6%8A%80%E6%9C%AF%E8%AE%BE%E8%AE%A1/probe.py)
- **03 功能开发** · [功能卡.md](03%20%E5%8A%9F%E8%83%BD%E5%BC%80%E5%8F%91/%E5%8A%9F%E8%83%BD%E5%8D%A1.md)
- **04 程序源码** · [app.js](04%20%E7%A8%8B%E5%BA%8F%E6%BA%90%E7%A0%81/app.js)、[engine.js](04%20%E7%A8%8B%E5%BA%8F%E6%BA%90%E7%A0%81/engine.js)、[index.html](04%20%E7%A8%8B%E5%BA%8F%E6%BA%90%E7%A0%81/index.html)
- **05 测试与验收** · [F001-本方.json](05%20%E6%B5%8B%E8%AF%95%E4%B8%8E%E9%AA%8C%E6%94%B6/F001-%E6%9C%AC%E6%96%B9.json)、[F002-本方.json](05%20%E6%B5%8B%E8%AF%95%E4%B8%8E%E9%AA%8C%E6%94%B6/F002-%E6%9C%AC%E6%96%B9.json)、[F003-本方.json](05%20%E6%B5%8B%E8%AF%95%E4%B8%8E%E9%AA%8C%E6%94%B6/F003-%E6%9C%AC%E6%96%B9.json)
- **06 部署与运行** · [使用说明.md](06%20%E9%83%A8%E7%BD%B2%E4%B8%8E%E8%BF%90%E8%A1%8C/%E4%BD%BF%E7%94%A8%E8%AF%B4%E6%98%8E.md)
- **07 成品与交付** · [版本记录.md](07%20%E6%88%90%E5%93%81%E4%B8%8E%E4%BA%A4%E4%BB%98/%E7%89%88%E6%9C%AC%E8%AE%B0%E5%BD%95.md)
<!-- /RAE project sections -->
