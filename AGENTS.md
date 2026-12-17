# RAE 协作约定

先读[七阶段流程图](02%20应用复刻与开发/复刻开发完整流程图.md)和[证据规则](02%20应用复刻与开发/阶段检查与多模型审核.md)。主控逐阶段核实证据，普通阶段无需人工审批。两家独立厂商审核同版方案，主控裁决后才可做技术验证。技术验证通过后才可正式编码。暂停和保留决定优先。

先核对当前用户指令、项目身份、已有成果和停止记录。归档、暂停、删除和停止摄入项目不自动恢复。不要把链接、快照或他人的提交当作开发、部署或付款授权。

在根目录运行 `python3 -B .agents/skills/rae-app-teardown/scripts/load.py MODE` 读取完整指引。没有终端时直接读 .agents/skills 下对应 SKILL.md 和 references/tools.md（若有）。主控中的本机路径仅适用于原 RAE 主工作区，独立克隆使用本仓库入口。正式业务标准见 [Notion](https://app.notion.com/p/42569e23df9f80c8bde1f996e92d9660)。无法访问时标明未核实部分，按已确认规格推进能做的工作。

| MODE | 适用场景 |
| --- | --- |
| product | 了解指定产品或复刻可行性 |
| find | 寻找候选 |
| business | 商业判断 |
| both | 搜索加商业判断 |
| build | 明确开始或继续创建本方版本、修复及验收 |

只在本方项目目录写应用代码。不得上传原项目、研究正文、密钥、客户材料或本机工作记录。只提交本次范围。先检查工作区和远端差异。项目接手者应能凭代码、样例和文档复现上次结果。变更完成后更新交接和验收记录。创建 Issue、PR、推送、合并及外部操作按实际授权执行。

## 开发 v4.0

[项目主控](.agents/skills/rae-project-orchestrator/SKILL.md) 管理任务和对话，Worktree 留给用户在 Cursor 配置。共用检出时只由主控写入。先核实模板化率是否达到 90%，再对照上次人工介入次数改进流程。

明确交办开发时，从 [工作台](00%20工作台/README.md) 进入。加载 build 后执行[阶段同步](.agents/skills/rae-app-build/references/tools.md)。本方开发的建档、功能、修复、阻塞、暂停及交付节点由 AI 主动提交并推送已审阅的本项目文件到任务分支后向开发分支提 PR。禁止自动合并 main。当前用户限制优先。单纯研究不推送。

## GitHub 连接与接手

- 目标公开仓库为 `Qianyun17/Project-Replicate`。在本仓库根目录核对 `git remote -v`、`git status -sb` 和当前身份。本机仓库所有者使用 Qianyun17，协作者使用各自获授权的账号。
- Codex 优先使用「AI 应用开发」GitHub 连接读取和复核。Grok Build 与 Cursor 使用项目 Git 配置。插件账号或目标不匹配时，停止该连接的写入，保留本地成果，说明原因。
- 在 IDE 打开 Project Replicate.code-workspace。通过“运行任务”选择“复刻 · 核对 GitHub 分支”只读查询远端。开发前核对工作区无冲突并核对 projects/development 基线与指定任务分支，按阶段同步，回读远端提交号。
