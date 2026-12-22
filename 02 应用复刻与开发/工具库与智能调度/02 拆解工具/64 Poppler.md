# Poppler

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://poppler.freedesktop.org/)

将 PDF 页渲染为位图。

## 适用范围

- 用途　对自有 PDF 独立提取分页图与保留布局的文本。
- 边界　扫描件可能无文本层，文字抽取不能证明版式正确。

## 安装与入口

安装 Poppler 命令行工具（Debian/Ubuntu 包为 poppler-utils）。

- 入口类型　命令，参考文件 `pdftotext`
- 登记后在工具库目录运行 `python3 tools.py check 64`，再用 `python3 tools.py path 64` 取得本机位置。
- 使用已核对的本机命令，例中的命令名可换成 path 返回的绝对路径。

## 调用与核验

pdftoppm -f 1 -l 1 -singlefile -png sample.pdf page1

- 预期结果　生成 page1.png 并能看到第一页预置内容。
- 交叉检查　Pillow 对照同分辨率的预期页面。
- 失败处理　没有文本层时保留页图供人工核对。严重解析错误请求完好 PDF。

## 开发和验收

区分内容丢失、分页差异和视觉布局问题。

**历史范围 · 场景已核**　核过历史 PDF 样本路径及摘要。其他扫描件和字体仍需实测。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
