# 通用模块

先查现有模块，再设计新功能。收录时附适用条件、源码位置、许可证、配置、失败恢复、测试命令和最近验证版本。未经验证的候选只记在项目方案中。

| 模块 | 可复用范围 | 验法 |
| --- | --- | --- |
| [项目模板](../../.agents/skills/rae-app-build/scripts/project.py) | 批量功能编号、文档、进度 | 在根目录运行 `python3 -B "00 工作台/系统配置/selftest.py"` |
| [阶段同步](../../.agents/skills/rae-app-build/scripts/sync.py) | 单项目开发分支 | 同上，测试使用隔离仓库 |
| [文件证据核对](文件证据/README.md) | 项目内单文件依据与固定摘要核对 | `python3 -B "00 工作台/系统配置/selftest.py" -p test_post_assets.py` |
| [文本逐字对照](文本逐字对照/README.md) | 查核文稿字符、换行与不可见字符 | `python3 -B "00 工作台/系统配置/selftest.py" -p test_text_fidelity.py` |

尚无经过应用验证的登录、支付或模型模块。提取前核对使用条件和真实复用需求。
