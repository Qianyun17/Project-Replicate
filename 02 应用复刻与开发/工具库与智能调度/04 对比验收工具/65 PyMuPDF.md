# PyMuPDF

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://pymupdf.readthedocs.io/en/latest/tutorial.html)

读取 PDF 页面及文本层。

## 适用范围

- 用途　用 Python 逐页读取自有 PDF 的文字与渲染图。
- 边界　仅文本匹配会漏图像差异，嵌入附件也需单独验证。

## 安装与入口

在支持的 Python 环境执行 python -m pip install pymupdf。

- 入口类型　Python 包，参考文件 `__init__.py`
- 登记后在工具库目录运行 `python3 tools.py check 65`，再用 `python3 tools.py path 65` 取得本机位置。
- 使用安装此包的虚拟环境解释器导入，登记包文件用于识别安装位置。

## 调用与核验

Python 中用 with pymupdf.open('sample.pdf') as doc 打开自有文字 PDF，读取 doc[0].get_text()。

- 预期结果　返回第一页已知词句。扫描页需另行识别。
- 交叉检查　Poppler 渲染同页核查文字位置。
- 失败处理　损坏文档保留解析异常，换用完好样本。两解析器结果不一时保留两份输出。

## 开发和验收

定位哪个页面、哪块文字或图像与参考输出有差异。

**历史范围 · 有盲测产物**　已核模块版本与附件专项回执。报价两页对照见本地清单。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
