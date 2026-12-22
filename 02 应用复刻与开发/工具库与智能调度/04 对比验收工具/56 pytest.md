# pytest

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://docs.pytest.org/en/stable/how-to/usage.html)

发现测试函数并检查断言。

## 适用范围

- 用途　执行自有 Python 模块测试，定位与复核特定输入触发的失败。
- 边界　本地模拟服务不证明外部真实交付。

## 安装与入口

在项目 Python 虚拟环境运行 python -m pip install pytest。

- 入口类型　命令，参考文件 `pytest`
- 登记后在工具库目录运行 `python3 tools.py check 56`，再用 `python3 tools.py path 56` 取得本机位置。
- 使用已核对的本机命令，例中的命令名可换成 path 返回的绝对路径。

## 调用与核验

为自有计算函数编写 test_total.py，运行 python -m pytest -q test_total.py。

- 预期结果　用例被收集、通过且退出码为 0。
- 交叉检查　结合 openpyxl 断言订单格数值。
- 失败处理　收集数为零时先用 --collect-only -q 检查测试命名和模块路径。

## 开发和验收

将观察到的外部行为变成可复跑断言。

**历史范围 · 有盲测产物**　核过 9.2.0 隔离用例和明确标记的外部未测项。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
