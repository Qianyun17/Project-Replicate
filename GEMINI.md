# Project Replicate

先读仓库根目录 AGENTS.md（含「单项目上 main」）。运行 python3 -B .agents/skills/rae-app-teardown/scripts/load.py build 读取开发规则。先运行 stage.py status 检查当前阶段，只做当期获准工作。缺证据不得推进，不能运行时说明缺口。阶段过程推任务分支；用户说 push / 上 main / 给别人看时，只把 `04 复刻项目总站/<该项目>/` 合进 main，不夹带其他项目或方法改动。`check_pr` 已支持：目标分支上尚无该项目时一次提交完整阶段链（摘要须可核），以及已交付（7 阶段）且阶段记录未改时的维护提交。

<!-- RAE issue workflow v1 -->
任务开始与续作先读 02 应用复刻与开发/问题记录与续作.md，执行 python3 -B issue_workflow.py list --project "实际项目名"。发现问题、修复和重验时主动更新记录；不得把配置或CI通过当业务验收。
