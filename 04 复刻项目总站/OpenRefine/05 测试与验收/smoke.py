"""Stage-7 smoke: start entry, create project, shut down, reopen from disk."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path("04 程序源码")
if not ROOT.is_dir():
    raise SystemExit("missing 04 程序源码")
sys.path.insert(0, str(ROOT.resolve()))
from app import Workspace  # noqa: E402

REOPEN = "工作区项目文件仍在，启动 server.py 后可再次打开项目网格并导出。"


def main():
    with tempfile.TemporaryDirectory(prefix="or-smoke-", dir=".") as tmp:
        ws = Workspace(Path(tmp) / "workspace")
        ws.install()
        ws.start_ui()
        ws.create_from_file("city,note\nParis,hi\n")
        ws.shutdown()
        data = ws.load_project("file-project")
        if data["name"] != "file-project" or not data["rows"]:
            raise SystemExit("reopen failed")
        ws.start_ui()
        ws.export_format("file-project", Path(tmp) / "out.json")
        ws.shutdown()
    print(json.dumps({"重开": REOPEN}, ensure_ascii=False))


if __name__ == "__main__":
    main()
