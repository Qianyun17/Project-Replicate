# python-pptx

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://python-pptx.readthedocs.io/en/latest/api/chart.html)

从 PPTX 中读取幻灯片图形及其关联图表。

## 适用范围

- 用途　读取自有 PPTX 中的分类图表，对照系列、分类和值。
- 边界　库级 XML 或数据一致不能验证桌面排版。

## 安装与入口

在 Python 虚拟环境运行 python -m pip install python-pptx。

- 入口类型　Python 包，参考文件 `__init__.py`
- 登记后在工具库目录运行 `python3 tools.py check 67`，再用 `python3 tools.py path 67` 取得本机位置。
- 使用安装此包的虚拟环境解释器导入，登记包文件用于识别安装位置。

## 调用与核验

用 Presentation('sample.pptx') 打开自有柱状图样本，在第一页 shapes 中筛选 has_chart 后读 chart.series[0].values。

- 预期结果　第一组数值顺序与原始数据相同。
- 交叉检查　PowerPoint 查看同图表标签及呈现。
- 失败处理　不支持的图表保留原件。桌面渲染问题交由 PowerPoint 在副本核验。

## 开发和验收

定位图表数据错列、缺项或顺序错误，并留原生渲染待单独检查。

**历史范围 · 有盲测产物**　核过 1.0.2、图表原生系列及嵌入工作簿对照，未验证屏幕排版。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
