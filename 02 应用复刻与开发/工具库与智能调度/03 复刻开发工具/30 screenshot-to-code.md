# screenshot-to-code

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://github.com/abi/screenshot-to-code) · [版本或接口参考](https://github.com/projects-poertner/screenshot-to-code)

视觉模型据截图生成页面，再按反馈修改代码。

## 适用范围

- 用途　从本人截图提取可审阅的界面组件初稿。
- 边界　单张截图无法确定隐藏状态。历史 Codex 后端不代表所有后端。

## 安装与入口

按对应提交的 README 安装前端 JS 依赖及 Python 后端依赖。台账指向 projects-poertner 分支，产品上游为 abi/screenshot-to-code。

- 入口类型　脚本，参考文件 `main.py`
- 登记后在工具库目录运行 `python3 tools.py check 30`，再用 `python3 tools.py path 30` 取得本机位置。
- 核对仓库修订、脚本所在目录和配套解释器。

## 调用与核验

从自有截图选择 HTML/CSS 输出。仅在已核免费本地后端存在时生成，否则只核 README 和配置。

- 预期结果　能在生成页面重现截图中的文字及指定交互。离线生成能力待对应分支核实。
- 交叉检查　Playwright 驱动自有生成页面核点击。
- 失败处理　生成失败保留输入与错误，按截图人工列布局约束。禁止执行生成的安装或后端脚本。

## 开发和验收

将布局差异和未经验证的动作拆成独立开发项。

**历史范围 · 场景已核**　历史 Codex 分支截图生成与修改回执已核，两版各实点 5 次并刷新。边框差 640 像素，未验 Claude 分支。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
