# Unblob

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://unblob.org/guide/)

按格式结构划分输入片段，受支持的格式可写出解包结果和结构报告。

## 适用范围

- 用途　还原本方测试包内的文件和目录
- 边界　自定头部与缺少外部解包器影响提取

## 安装与入口

按 unblob 官方指南选择容器或 Python 包，读取对应格式需要的外部解包器清单。gzip 单格式样本只核所需依赖。

- 入口类型　命令，参考文件 `unblob`
- 登记后在工具库目录运行 `python3 tools.py check 9`，再用 `python3 tools.py path 9` 取得本机位置。
- 使用已核对的本机命令，例中的命令名可换成 path 返回的绝对路径。

## 调用与核验

unblob --process-num 1 --extract-dir out --report report.json sample.gz，在新的工作目录处理一个自制 gzip。

- 预期结果　报告出现 gzip，解包出的正文与独立解压结果逐字节相符。
- 交叉检查　用 Python gzip.decompress 对同一样本独立解压。
- 失败处理　查日志和 --show-external-dependencies，已知 gzip 用标准库复算

## 开发和验收

对照生成时的文件清单和逐文件摘要，把恢复完整的嵌套样本交给导入回归。

**历史范围 · 场景已核**　自制 gzip 提取后与独立解压逐字节相符，特殊头部仍有限制。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
