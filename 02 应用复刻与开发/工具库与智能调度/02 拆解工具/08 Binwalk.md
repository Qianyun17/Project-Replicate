# Binwalk

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://github.com/ReFirmLabs/binwalk) · [版本或接口参考](https://raw.githubusercontent.com/ReFirmLabs/binwalk/v3.1.0/src/cliparser.rs)

扫描已知文件标记，列出候选格式及其字节偏移。

## 适用范围

- 用途　从本方格式样本中定位已知压缩段
- 边界　文件头检测不能证明内容完整，特殊头可能漏识

## 安装与入口

从 ReFirmLabs/binwalk 的 v3.1.0 发布说明选择已有容器环境或按该标签的构建说明准备 Rust 与系统库。

- 入口类型　命令，参考文件 `binwalk`
- 登记后在工具库目录运行 `python3 tools.py check 8`，再用 `python3 tools.py path 8` 取得本机位置。
- 使用已核对的本机命令，例中的命令名可换成 path 返回的绝对路径。

## 调用与核验

binwalk --log binwalk.json plain.gz，其中 plain.gz 为本地生成的单段 gzip。

- 预期结果　记录显示预期格式及起始偏移 0，gzip 校验成功。
- 交叉检查　用 gzip -t plain.gz 独立检查压缩数据。
- 失败处理　未识别时按本方格式定义用标准 gzip 读取

## 开发和验收

对照本方生成器保存的段表，复核偏移及长度差异。用实际解码另验完整性。

**历史范围 · 场景已核**　历史测试中识别报价 gzip 文件名、偏移及大小。特殊头部未识别。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
