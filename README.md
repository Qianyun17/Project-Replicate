# Project Replicate

[复刻主控](.agents/skills/rae-project-orchestrator/SKILL.md) · [打开工作台](00%20工作台/README.md) · [批量开发与自动推送](.agents/skills/rae-app-build/references/tools.md) · [正式流程](https://app.notion.com/p/43969e23df9f8121a2b3ecdb7c67b08c)

先看懂原产品，再开发自己的版本。这里同时存放工作方法和本方应用。原产品研究正文留在 [Notion 项目案例拆解](https://app.notion.com/p/43169e23df9f80b7a1c9cf1b89ce3ca2)。

| 要做的事 | 从哪里开始 |
| --- | --- |
| 了解产品、筛选或判断商业价值 | [01 应用拆解与理解](01%20应用拆解与理解/) |
| 确认项目后开始编写代码 | [02 应用复刻与开发](02%20应用复刻与开发/) |
| 核对工具条件和 Notion 方法快照 | [03 共用资源](03%20共用资源/) |
| 找本方版本、接手续作 | [04 复刻项目总站](04%20复刻项目总站/) |

## 如何接手

1. 查看 [工作约定](AGENTS.md) 和目标项目的 00 项目管理中的 AI接手说明.md。用 git log 和远端分支核对最新成果。
2. 按项目 README 在隔离环境重现样例。用 技术设计中的开发方案 找下一项，用 测试与验收中的验收记录 查验收证据。
3. 在对应分支提交代码和交接更新。保留其他人的修改。回到 GitHub 核对分支和提交。

main 是整合版。methods/update 用于方法更新，projects/development 用于开发。它们都含完整目录。分支按工作划分，项目按目录划分。改动通过 PR 合入 main。仓库读者可以看到整个仓库，按项目隔离权限时应另建仓库。

在根目录运行 `python3 -B -m unittest discover -s tests` 测试交接工具。应用自身的测试见各项目说明。

## IDE 工作区

打开 Project Replicate.code-workspace 查看按 00 到 04 排列的目录。普通打开仓库根目录可查看技能、配置和总站测试。工作区只调整显示，不删除文件。在 Markdown 预览里阅读工作台。工作台由脚本生成，不手改。有新进度时先看任务所在的开发分支。
