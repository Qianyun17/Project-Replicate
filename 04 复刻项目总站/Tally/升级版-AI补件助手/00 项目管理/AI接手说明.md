# Tally-AI-Collector

## 更新日期与负责人
- **更新日期**：2026-12-18
- **当前执行端**：Antigravity（Gemini 4 Neon，主控单写）

## 分支与最近可复现版本
- **工作区路径**：`04 复刻项目总站/Tally-AI-Collector`（独立升级目录，原 `04 复刻项目总站/Tally` 保留未改）
- **交付入口**：`04 程序源码/server.py` + `04 程序源码/index.html`

## 已完成
- 第 1–3 阶段（`1.json`–`3.json`）：完成升级规格入口锁定、深拆 01–12、范围复核、全栈架构设计与七问自审，全部 `rae.py next Tally-AI-Collector` 通过。
- 第 4 阶段（`4.json` + `probe.py`）：6 项 P0 隔离探针一次通过 `rae.py run Tally-AI-Collector`。
- 第 5 阶段（`5.json` + `04 程序源码/` + `check.py`）：完成 Python 全栈后端（SQLite + 附件存储 + HMAC 令牌）与前端双角色界面，真实 Chrome + 双撤除对照一次通过。
- 第 6 阶段（`6.json` + `independent.py` + `F001-本方.json`–`F009-本方.json`）：9 项新样本（含采购与售后双场景）、4 项导航前进/后退实测通过。
- 第 7 阶段（`7.json` + `smoke.py` + 五份说明）：真实重启服务端 + 浏览器重开持久化验证就绪。

## 未完成及限制
- R010 外部大模型非结构化解析与模糊核图保留于 `范围待核`。
- 本升级版无第三方原版 SaaS 对照，`原版未覆盖`、`界面未覆盖`（原版侧）与异常恢复原版三次读回留待核。
- 未执行跨设备换机验证、真实人类体验验收及 Antigravity 下 `load.py` 原生日志核验。

## 下一步命令与预期
- 启动体验：`python3 -B "04 复刻项目总站/Tally-AI-Collector/04 程序源码/server.py" --port 8766`，访问 `http://127.0.0.1:8766/index.html`。
- 核对状态：`python3 -B rae.py status Tally-AI-Collector`。
