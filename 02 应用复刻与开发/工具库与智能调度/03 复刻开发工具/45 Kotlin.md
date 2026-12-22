# Kotlin

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://kotlinlang.org/docs/command-line.html)

Kotlin 编译为 JVM 字节码，由 Java 运行。

## 适用范围

- 用途　构建可复验 JVM 小程序，核对业务规则跨平台表现。
- 边界　命令行 JVM 样例不覆盖 Android 生命周期。未知 jar 不执行。

## 安装与入口

安装兼容 JDK，下载 Kotlin 官方编译器 ZIP，解压使用 kotlinc/bin。

- 入口类型　命令，参考文件 `kotlinc`
- 登记后在工具库目录运行 `python3 tools.py check 45`，再用 `python3 tools.py path 45` 取得本机位置。
- 使用已核对的本机命令，例中的命令名可换成 path 返回的绝对路径。

## 调用与核验

kotlinc Quote.kt -include-runtime -d quote.jar，再用 java -jar quote.jar 运行自有入口。

- 预期结果　JAR 启动并输出预期报价。
- 交叉检查　Android 构建工具可在另一个安卓目标使用同类共享逻辑。
- 失败处理　JDK 加载失败先核 JAVA_HOME。无入口核对本方 main 函数与 jar 清单。

## 开发和验收

用相同数据与其他平台实现逐项比较，再保留差异最小的输入。

**历史范围 · 有盲测产物**　历史测试中 Kotlin 指定项目 JDK 后两组各 328 笔一致。未加载 JDK 会失败。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
