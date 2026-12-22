# ILSpy

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://www.nuget.org/packages/ilspycmd)

读取 .NET 程序集的元数据，用类型表列出类。

## 适用范围

- 用途　检查本方 .NET 构建导出的类型和内嵌资源
- 边界　序列点存在限制，需匹配程序集依赖

## 安装与入口

准备与 NuGet 页所列目标框架匹配的 .NET SDK 和运行时，在本方工具清单下执行 dotnet tool install --local ilspycmd --version 11.3.0.10298。 使用独立安装时，登记 ilspycmd 和 46 号 dotnet。若使用本地工具清单，按下方 dotnet tool run 入口操作。

- 入口类型　命令，参考文件 `ilspycmd`
- 登记后在工具库目录运行 `python3 tools.py check 6`，再用 `python3 tools.py path 6` 取得本机位置。
- 使用已核对的本机命令，例中的命令名可换成 path 返回的绝对路径。

## 调用与核验

在工具清单所在目录执行 dotnet tool run ilspycmd -- -l c Quote.dll，Quote.dll 为自制样本。

- 预期结果　类清单中出现自己的命名空间及已知类型。
- 交叉检查　与 dotnet build 所用工程内的公开类名逐项核对。
- 失败处理　回编失败核对目标框架与依赖版本，逐项比较可读资源

## 开发和验收

对照类型名、资源清单和测试结果，将差异分配到项目配置、资源打包或业务代码。

**历史范围 · 场景已核**　本地程序集导出、资源读取与回编运行一致。序列点限制保留。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
