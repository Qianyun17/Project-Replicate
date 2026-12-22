# Swift

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://www.swift.org/install/macos/)

Swift 编译器先检查类型，再生成平台机器码。

## 适用范围

- 用途　将新功能的纯逻辑拆为可重复运行的 Swift 命令行样例。
- 边界　SwiftPM 清单和插件含可执行逻辑，不得加载原项目 Package.swift。

## 安装与入口

macOS 安装与目标 SDK 匹配的 Xcode 或 Swift 官方工具链。

- 入口类型　命令，参考文件 `swift`
- 登记后在工具库目录运行 `python3 tools.py check 44`，再用 `python3 tools.py path 44` 取得本机位置。
- 使用已核对的本机命令，例中的命令名可换成 path 返回的绝对路径。

## 调用与核验

swiftc -typecheck Quote.swift，通过后用 swiftc Quote.swift -o quote 编译并运行。

- 预期结果　类型检查通过，可执行件对已知输入给出预期值。
- 交叉检查　Xcode 提供匹配的 SDK。
- 失败处理　先用空模板检查工具链和 SDK，再添加自有逻辑定位失败。

## 开发和验收

用同一 CLI 协议比较不同 Swift 工具链及相同逻辑的其他实现。

**历史范围 · 场景已核**　两版编译器实测报价运行和错误恢复。默认版旧交互模式有失败。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
