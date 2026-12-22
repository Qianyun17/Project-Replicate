# 文件证据核对

M003 1.0.0，供本机可信工作树的单文件原件及摘要核对。来源是本仓库 e7888006 的 `resources.fingerprint`、`continuity.validate` 与 `issue_workflow.evidence` 所用的文件 SHA-256 依据。提取的接口把范围校验、普通文件检查和固定摘要读回用于项目资产索引。本轮原有调用者继续使用各自实现。

- `fingerprint(root, relative)` 读取指定范围内的普通文件，返回小写 SHA-256。
- `check_reference(root, {"path": relative, "sha256": expected})` 检查固定摘要，返回可序列化的证据引用。缺失、漂移、绝对路径、上级路径和链接路径由调用者标为待核。
- 本仓库自有实现，仅按授权使用。依赖 Python 3.11+ 标准库。对于正在改动的工作树，待文件稳定后用同一次清单与证据复查。摘要仅说明读到的字节，业务事实仍由审阅者核实。
- 根目录复验用 `python3 -B "00 工作台/系统配置/selftest.py" -v -p test_post_assets.py`。两套合成项目覆盖相同和不同内容、证据变更、跨项目链接拒绝，以及入口只读性。本轮在 macOS 使用 Python 3.12.6，实际跨项目采用与 Windows 行为待核。
- 升级或回退时按同版恢复模块、调用者、测试及目录条目，并重跑专项核对。
