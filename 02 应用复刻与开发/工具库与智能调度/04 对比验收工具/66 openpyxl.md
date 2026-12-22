# openpyxl

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://openpyxl.readthedocs.io/en/stable/tutorial.html)

解析 XLSX 的单元格值和格式代码。

## 适用范围

- 用途　逐单元格核对自有工作簿中的公式、值和最后保存的缓存。
- 边界　openpyxl 不计算公式。空缓存不能当数值零。

## 安装与入口

在 Python 虚拟环境运行 python -m pip install openpyxl。

- 入口类型　Python 包，参考文件 `__init__.py`
- 登记后在工具库目录运行 `python3 tools.py check 66`，再用 `python3 tools.py path 66` 取得本机位置。
- 使用安装此包的虚拟环境解释器导入，登记包文件用于识别安装位置。

## 调用与核验

用 openpyxl.load_workbook('orders.xlsx',read_only=True) 打开，读取 wb.active['B2'].value 与 number_format，结束关闭工作簿。

- 预期结果　示例数值零和格式代码 0.00 分别匹配。实际画面另核。
- 交叉检查　Excel 查看应用实际显示。
- 失败处理　需要重算时由已授权的 Excel 在副本重算、保存，然后再读回。

## 开发和验收

将导出问题定位到写错公式、缺缓存或数据本身有误。

**历史范围 · 有盲测产物**　核过 3.1.5 及无缓存注入的独立金额对照，未证明库能运行 Excel 公式。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
