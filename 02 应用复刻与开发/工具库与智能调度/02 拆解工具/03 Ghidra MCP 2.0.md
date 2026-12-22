# Ghidra MCP 2.0

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://github.com/LaurieWired/GhidraMCP) · [版本或接口参考](https://raw.githubusercontent.com/LaurieWired/GhidraMCP/main/src/ghidra_mcp/server.py)

桥接器读取当前打开程序的分析数据库，可展示程序身份和函数名目录。

## 适用范围

- 用途　核对自有原生构建的函数目录
- 边界　需要确认二进制身份，函数名不足以还原业务规则

## 安装与入口

从 GhidraMCP Releases 取匹配 Ghidra 主版本的扩展，按配套说明安装桥接组件。需要对应 JDK 和 Ghidra。

- 入口类型　脚本，参考文件 `bridge_mcp_ghidra.py`
- 登记后在工具库目录运行 `python3 tools.py check 3`，再用 `python3 tools.py path 3` 取得本机位置。
- 核对仓库修订、脚本所在目录和配套解释器。

## 调用与核验

在自有带符号构建上先读取 get_program_info，再读取 list_functions 的第一页，参数按本版 tools/list。

- 预期结果　返回程序名称与当前样本相符，目录中出现预置符号。裁剪过的符号另记。
- 交叉检查　LLDB 可对照同次构建中的已知符号。
- 失败处理　文件身份不符即退出本次分析，使用本方构建产物和符号表

## 开发和验收

把条目与该次构建的符号表匹配，生成需要单测的本方业务函数名单。

**历史范围 · 场景已核**　历史自制报价程序原件摘要、函数和修改回读核实，未新开会话。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
