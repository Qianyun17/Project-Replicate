# Vitest

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://vitest.dev/guide/cli)

加载 JavaScript 或 TypeScript 用例并执行断言。

## 适用范围

- 用途　针对自有 JavaScript 或 TypeScript 模块运行单次断言回归。
- 边界　覆盖率数字不能替代金额对照。

## 安装与入口

在兼容 Node 工程中运行 npm install -D vitest。

- 入口类型　命令，参考文件 `vitest`
- 登记后在工具库目录运行 `python3 tools.py check 57`，再用 `python3 tools.py path 57` 取得本机位置。
- 使用已核对的本机命令，例中的命令名可换成 path 返回的绝对路径。

## 调用与核验

npx --no-install vitest run total.test.ts

- 预期结果　指定测试文件和断言通过，进程退出 0。
- 交叉检查　与 Playwright 分别核内部计算和页面显示。
- 失败处理　本地依赖未解析时核 Node 与包路径，保留故障记录，不临时下载另一版。

## 开发和验收

把特定输入的输出差异固化为跨版本回归样本。

**历史范围 · 场景已核**　已核 5.1.2 包和 retail 等覆盖率用例，未测任意前端应用。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
