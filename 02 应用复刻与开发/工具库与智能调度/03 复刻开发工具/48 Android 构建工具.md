# Android 构建工具

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://developer.android.com/tools/aapt2)

AAPT2 将资源编译、链接，并可从已有 APK 读取包声明。

## 适用范围

- 用途　验证本方 Android 资源能编译、链接并回读软件包标识。
- 边界　仅链接资源生成未签名包，不代表 DEX、设备安装或真机功能通过。

## 安装与入口

通过 Android Studio SDK Manager 安装对应 SDK Platform、Build Tools。Gradle 工程还需匹配的 JDK 和插件。

- 入口类型　命令，参考文件 `aapt2`
- 登记后在工具库目录运行 `python3 tools.py check 48`，再用 `python3 tools.py path 48` 取得本机位置。
- 使用已核对的本机命令，例中的命令名可换成 path 返回的绝对路径。

## 调用与核验

用对应 Build Tools 中的 aapt2 dump badging demo.apk 检查自建 APK。

- 预期结果　输出的包名、版本与自有清单相符。
- 交叉检查　Kotlin 可提供自有 APK 的业务代码。
- 失败处理　核对 android.jar、缺失资源名与清单引用。修复后重新编译、链接再回读。

## 开发和验收

将资源名、平台 API 和清单声明错误提前从整机安装流程分离。

**历史范围 · 场景已核**　两版 SDK 核对构建及资源，SDK 36 不支持 JDK 25 的类文件。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
