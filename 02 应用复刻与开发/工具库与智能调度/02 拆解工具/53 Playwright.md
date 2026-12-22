# Playwright

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://playwright.dev/docs/test-assertions)

通过浏览器操作页面，等待断言满足。

## 适用范围

- 用途　重复点击、表单、下载和重载回归
- 边界　不能用合成事件宣称真人键盘、跨设备或全流程通过

## 安装与入口

在兼容 Node 项目安装 npm install -D @playwright/test，运行 npx playwright install chromium。

- 入口类型　Node 包，参考文件 `index.js`
- 登记后在工具库目录运行 `python3 tools.py check 53`，再用 `python3 tools.py path 53` 取得本机位置。
- 在锁定依赖的项目目录导入。登记模块入口文件，不直接运行它。

## 调用与核验

在 sample.spec.ts 中访问本地样例并断言已知标题，再运行 npx --no-install playwright test sample.spec.ts。

- 预期结果　指定用例通过且断言对应预期标题。
- 交叉检查　pytest 核对同一输入的后端结果。
- 失败处理　连接条件不满足就留待验，禁止另开配置或调试端口

## 开发和验收

将固定交互写成回归用例，保留新输入作对比

**历史范围 · 场景已核**　编辑器操作和下载曾实测。当前指定 Chrome 合成操作单列

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
