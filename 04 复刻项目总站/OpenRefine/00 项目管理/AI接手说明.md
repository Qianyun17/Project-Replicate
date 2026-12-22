# OpenRefine · AI 接手说明

## 更新日期与负责人
2026-12-19 · 本对话主控

## 分支与最近可复现版本
公开仓库 `Qianyun17/Project-Replicate` 的 **main**：`04 复刻项目总站/OpenRefine/`。  
复刻入口：`04 程序源码/server.py`（默认 `:8765`）。  
原版对照（可选）：本机 OpenRefine 3.10.1（`:3333`）。

## 已完成
- 七阶段执行卡 1–7 均有通过记录（`00 项目管理/执行/`、`阶段.json`）。
- F001–F043 原版/本方对照回执齐套；功能对照表：[原版与复刻版功能对比表](../原版与复刻版功能对比表.md)。
- 用户口径：第三方授权申请不计入缺口 → **计入验收缺口 0**（42 项双方能做；F009 口径外）。
- F009 原版 OAuth 已本机实测；凭据仅在本机 `~/Library/Application Support/OpenRefine/gdata-credentials.env`（勿入库）。

## 接手时须主动核对并提醒用户
1. **环境**：Python 3.11+；仅标准库。缺 Python / 端口占用时说明并协助改端口或结束占用进程。
2. **启动复刻**：在 `04 复刻项目总站/OpenRefine` 下执行 `python3 -B "04 程序源码/server.py"`，用浏览器打开打印的本机地址。
3. **已知产品差异（非阻塞）**：本方 F009 无 Google OAuth / Drive 选择器，仅粘贴文本建项；需要原版 Google 导入时指向 [Google Sheets 接入说明](../06%20部署与运行/GoogleSheets接入说明.md)，并明确凭据不在仓库内、须用户本机自备。
4. **验收口径**：第三方授权申请不计入复刻缺口；勿把「未配 GCP OAuth」写成交付失败，除非用户明确要求本方也做完整 OAuth。
5. **阶段摘要**：改证后 `rae.py status` 可能报摘要失效；以执行卡、对照 JSON、对照表为准，勿手改哈希冒充。

## 限制（非阻塞）
- 本方 F009 仍无 Google OAuth / Drive 选择器，仅粘贴文本。
- 不含对外部署、付费服务开通。

## 启动
```bash
# 复刻（仓库内）
cd "04 复刻项目总站/OpenRefine"
python3 -B "04 程序源码/server.py"

# 原版带 Google（仅本机有凭据时）
~/Library/Application\ Support/OpenRefine/启动带Google.command
```
