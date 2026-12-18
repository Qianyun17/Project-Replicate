# Tally

## 更新日期与负责人
- **更新日期**：2026-12-18
- **当前执行端**：Antigravity（Gemini 4 Neon，主控单写）

## 分支与最近可复现版本
- **工作区路径**：`04 复刻项目总站/Tally`
- **方法版本**：Project Replicate 6.3.0
- **本方交付入口**：`04 程序源码/index.html`

## 已完成
- 第 1 阶段（`1.json`）：核实 Tally 网页形态、套餐边界与 24 个独立入口（R001–R024），通过 `rae.py next Tally`。
- 第 2 阶段（`2.json`）：完成深拆 01–12、范围复核 7 类、导航核对 6 项、19 项可本地实现功能（F001–F019）与 5 项受限入口登记，通过 `rae.py next Tally`。
- 第 3 阶段（`3.json`）：完成零依赖纯前端架构、19 项选型/备选对比与七问自审裁决，通过 `rae.py next Tally`。
- 第 4 阶段（`4.json` + `02 技术设计/probe.py`）：10 项 P0 核心风险在真实无头 Google Chrome（CDP）下全部验证通过，通过 `rae.py run Tally --fix`。
- 第 5 阶段（`5.json` + `04 程序源码/` + `05 测试与验收/check.py`）：完成全部 19 项功能实现与真实 Chrome 全量验证（含撤除全部源码与撤除 `index.html` 双对照），通过 `rae.py run Tally --fix`。
- 第 6 阶段（`6.json` + `05 测试与验收/independent.py` + `F001-本方.json`–`F019-本方.json`）：19 项独立新样本、6 项前进/后退导航与本方界面实操全部通过 `rae.py run Tally`。
- 第 7 阶段（`7.json` + `05 测试与验收/smoke.py` + 五份说明）：干净副本双表单重开验证就绪。

## 未完成及限制
- 原版 Tally 账号登录实测未执行（无登录账号与 Pro/Business 套餐），`原版未覆盖`、`界面未覆盖`（原版侧）及 19 项异常恢复原版三次读回保留待核。
- R020–R024（外部发信、Webhooks/OAuth、Pro Partial Submissions、Pro/Business 协作/域名/CSS/Stripe/Ask AI、REST API）保留于 `范围待核`。
- 未执行跨设备换机验证与真实人类用户体验验收。
- Antigravity 宿主下 `load.py --check` 无法读取 Codex 原生日志，`规则回显` 记为 `未核原生记录`。

## 下一步命令与预期
- 核验状态：`python3 -B rae.py status Tally`（核对 `有效阶段 = 7` 及剩余原版/范围待办）。
- 若后续获准登录原版 Tally 账号与测试套餐，可补测原版操作轨迹、生成 `Fxxx-原版.json` 并在补证后按最早变更阶段重审回归。
