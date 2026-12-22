# Mango

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://github.com/Ch0pin/medusa/blob/0642cc6/mango.py) · [版本或接口参考](https://raw.githubusercontent.com/Ch0pin/medusa/0642cc6/libraries/lib_guava.py)

Guava 静态组件解析 APK 清单中的应用和组件元数据。

## 适用范围

- 用途　建立本方 APK 的离线版本和包名索引
- 边界　仅静态元数据，设备能力未知

## 安装与入口

核对 Medusa 仓库固定修订 0642cc6 的 mango.py 与 libraries/lib_mango.py。在专用 Python 环境按该修订的依赖表安装。无需寻找独立同名包。

- 入口类型　脚本，参考文件 `mango.py`
- 登记后在工具库目录运行 `python3 tools.py check 16`，再用 `python3 tools.py path 16` 取得本机位置。
- 核对仓库修订、脚本所在目录和配套解释器。

## 调用与核验

在作者指定修订的 libraries/lib_guava.py 文本内查找 class Guava 与 Android 清单命名空间。

- 预期结果　能定位 Guava 类和 Android 清单命名空间。只证明组件来源。
- 交叉检查　用 Android Studio APK Analyzer 检查本方 APK 中的同类元数据。
- 失败处理　坏包不应入库，行数或摘要不符则标为不可用并保留原包

## 开发和验收

独立核对包摘要与包名，再把同次构建的资源和验收结果绑定到这条版本记录。

**历史范围 · 场景已核**　自制 APK 静态入库后重开，包名和摘要一致。设备未验。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
