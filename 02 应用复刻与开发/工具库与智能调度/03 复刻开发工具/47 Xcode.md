# Xcode

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://developer.apple.com/documentation/xcode/installing-the-command-line-tools)

xcrun 为目标 SDK 定位并调用编译工具。

## 适用范围

- 用途　在调试复杂桌面项目前先确认选中的 Apple 开发工具链能编译本机代码。
- 边界　单文件样例未覆盖 IDE、签名或归档。禁止直接构建第三方 .xcodeproj。

## 安装与入口

macOS 安装与系统相容的 Xcode 并完成本机组件准备。完整 IDE 和独立命令行工具分别核对。

- 入口类型　命令，参考文件 `xcodebuild`
- 登记后在工具库目录运行 `python3 tools.py check 47`，再用 `python3 tools.py path 47` 取得本机位置。
- 使用已核对的本机命令，例中的命令名可换成 path 返回的绝对路径。

## 调用与核验

xcrun --sdk macosx clang hello.c -o hello，执行自有 hello。

- 预期结果　生成的程序打印预设文本。
- 交叉检查　Swift 可复用同一 SDK。
- 失败处理　若仅安装 Command Line Tools，标出 xcodebuild 缺口。仅在已有且获准路径使用全量 Xcode。

## 开发和验收

将平台 SDK 问题与工程设置、业务逻辑问题分别登记。

**历史范围 · 场景已核**　Xcode 26.2 命令行构建小程序输出 42。未验 IDE 或签名交付。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
