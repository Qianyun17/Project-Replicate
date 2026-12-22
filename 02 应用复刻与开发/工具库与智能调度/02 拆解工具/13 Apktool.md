# Apktool

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://apktool.org/docs/install/) · [版本或接口参考](https://apktool.org/docs/cli-parameters/)

把 APK 中的二进制资源和清单解析为可读文件。

## 适用范围

- 用途　验证本方 APK 的清单、资源与附件往返构建
- 边界　重建包尚需单独安装验证，解析坏包会失败

## 安装与入口

按 Apktool 安装指南下载发行 JAR 及对应系统的启动脚本，使用该版要求的 Java 运行时。

- 入口类型　命令，参考文件 `apktool`
- 登记后在工具库目录运行 `python3 tools.py check 13`，再用 `python3 tools.py path 13` 取得本机位置。
- 使用已核对的本机命令，例中的命令名可换成 path 返回的绝对路径。

## 调用与核验

apktool d -s sample.apk -o decoded，仅在新目录读取自制 APK 的清单与资源。

- 预期结果　decoded 内出现 AndroidManifest.xml，预置资源名与构建件相符。
- 交叉检查　用 Android Studio APK Analyzer 核对同一构建的资源名。
- 失败处理　区分框架资源缺失与包损坏，先用已知可读样本复核

## 开发和验收

对比两个目录的资源值、属性及附件字节，整理本方构建器的验收清单。

**历史范围 · 场景已核**　自制 APK 重建后核对四组资源及附件，坏包拒绝。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
