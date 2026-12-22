# Pillow

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://pillow.readthedocs.io/en/stable/reference/ImageChops.html)

逐通道计算像素差并定位差异外接框。

## 适用范围

- 用途　对比自有静态图像并输出差异边界。
- 边界　多帧动图、ICC 和透明度需分开核对。

## 安装与入口

Python 虚拟环境安装 python -m pip install Pillow。

- 入口类型　Python 包，参考文件 `__init__.py`
- 登记后在工具库目录运行 `python3 tools.py check 62`，再用 `python3 tools.py path 62` 取得本机位置。
- 使用安装此包的虚拟环境解释器导入，登记包文件用于识别安装位置。

## 调用与核验

将同尺寸图转为 RGB，调用 ImageChops.difference(a,b).getbbox()。

- 预期结果　相同 RGB 图返回 None。单个改动落在返回框内。
- 交叉检查　FFmpeg 提供待比对帧。
- 失败处理　若解码失败，记录截断文件，使用完好副本。透明度另比较 A 通道。

## 开发和验收

将差异矩形对应到导出图或界面控件。

**历史范围 · 有盲测产物**　核过 Pillow 13.0.0 解释器及多图样本记录。静态截图结论不覆盖所有动图。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
