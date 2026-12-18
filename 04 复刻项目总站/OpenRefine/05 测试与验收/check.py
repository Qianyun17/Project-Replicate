"""Stage-5 integration: drive 04 程序源码 entry and emit locked sample results."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path("04 程序源码")
if not ROOT.is_dir():
    raise SystemExit("missing 04 程序源码")
for name in ("app.py", "server.py", "catalog.json"):
    if not (ROOT / name).is_file():
        raise SystemExit("missing " + name)

sys.path.insert(0, str(ROOT.resolve()))
from app import Workspace, run_all_checks  # noqa: E402


def main():
    with tempfile.TemporaryDirectory(prefix="or-check-", dir=".") as tmp:
        ws = Workspace(Path(tmp) / "workspace")
        result = run_all_checks(ws)
    # 待核项无 catalog 异常恢复 → omit；可测项由 app.recovery_block 输出三段读数
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
