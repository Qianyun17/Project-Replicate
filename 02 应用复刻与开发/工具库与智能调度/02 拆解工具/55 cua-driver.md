# cua-driver

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://cua.ai/docs/cua-driver/reference/mcp-tools/apps-windows-and-screen)

读取操作系统暴露的应用与窗口信息。

## 适用范围

- 用途　取证自有桌面程序某个可逆交互及控件反馈。
- 边界　截断的控件树不能当完整页面，不向未确认的窗口输入。

## 安装与入口

按官方 Quickstart 在支持的桌面系统安装 Cua Driver，在专用桌面启动服务并按平台配置桌面权限。

- 入口类型　桌面程序，参考文件 `cua-driver`
- 登记后在工具库目录运行 `python3 tools.py check 55`，再用 `python3 tools.py path 55` 取得本机位置。
- 从已核实的应用或其官方客户端打开。不要把桌面程序当作通用命令行工具。

## 调用与核验

在专用桌面打开计算器，运行 cua-driver doctor，再运行 cua-driver call list_apps。

- 预期结果　返回计算器应用及其运行状态。此例只验应用发现。
- 交叉检查　与 Excel 搭配时可定位已打开的自有工作簿窗口。
- 失败处理　窗口变化即重取树。权限拒绝保留原回执，改用已有截图人工核对。

## 开发和验收

将可观察控件变化整理为桌面回归步骤。

**历史范围 · 场景已核**　已见 QtyLab 窗口截图回执及 elements_complete=false，未外推到其他窗口。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
