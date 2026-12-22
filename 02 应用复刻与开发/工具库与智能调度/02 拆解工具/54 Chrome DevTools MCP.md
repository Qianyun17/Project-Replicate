# Chrome DevTools MCP

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://github.com/ChromeDevTools/chrome-devtools-mcp)

将浏览器页面结构和操作结果提供给 MCP 客户端。

## 适用范围

- 用途　核实网页当前元素、加载和异常请求
- 边界　无连接时不可推测返回正文，不采集账号凭据

## 安装与入口

使用上游 README 支持的 Node LTS 和 Chrome 稳定版，在隔离 Node 工程安装 chrome-devtools-mcp，配置 MCP 客户端调用其本地可执行文件。

- 入口类型　命令，参考文件 `chrome-devtools-mcp`
- 登记后在工具库目录运行 `python3 tools.py check 54`，再用 `python3 tools.py path 54` 取得本机位置。
- 使用已核对的本机命令，例中的命令名可换成 path 返回的绝对路径。

## 调用与核验

在独立配置的浏览器打开自有本地演示页，调用 list_pages、select_page 和 take_snapshot。

- 预期结果　快照显示选定页的已知标题与控件。
- 交叉检查　与 Playwright 同页断言对照。
- 失败处理　正文缺失保留未知。只报告可见状态，不自行开启远程调试

## 开发和验收

以已证实的加载顺序、错误状态建立本地夹具并复验

**历史范围 · 场景已核**　历史报价页和编辑器回读，不能推定本次已连接

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
