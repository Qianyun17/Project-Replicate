# OpenRefine · AI 接手说明

## 更新日期与负责人
2026-12-19 · 本对话主控

## 分支与最近可复现版本
本地工作区 Project Replicate · OpenRefine 目录；无上游推送。  
复刻入口：`04 程序源码/server.py`（`:8765`）。  
原版：`/Applications/OpenRefine.app` 3.10.1（`:3333`）。

## 已完成
- 七阶段执行卡 1–7 均有通过记录（`00 项目管理/执行/`、`阶段.json`）。
- F001–F043 原版/本方对照回执齐套；功能对照表：`05 测试与验收/原版与复刻功能对照.md`。
- 用户口径：第三方授权申请不计入缺口 → **计入验收缺口 0**（42 项双方能做；F009 口径外）。
- F009 原版 OAuth 已本机实测；凭据仅在 `~/Library/Application Support/OpenRefine/gdata-credentials.env`（勿入库）。

## 限制（非阻塞）
- 本方 F009 仍无 Google OAuth / Drive 选择器，仅粘贴文本。
- 改证后 `rae.py status` 可能报阶段摘要失效；以执行卡、对照 JSON、对照表为准，勿手改哈希冒充。

## 启动
```bash
# 复刻
python3 -B "04 程序源码/server.py"

# 原版（带 Google）
~/Library/Application\ Support/OpenRefine/启动带Google.command
```
