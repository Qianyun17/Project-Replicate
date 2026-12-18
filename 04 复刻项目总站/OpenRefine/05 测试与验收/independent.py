"""Stage-6 independent checks with fresh inputs; stdout one JSON object."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path("04 程序源码")
if not ROOT.is_dir():
    raise SystemExit("missing 04 程序源码")
sys.path.insert(0, str(ROOT.resolve()))
from app import CATALOG, Workspace, run_all_checks  # noqa: E402


def main():
    with tempfile.TemporaryDirectory(prefix="or-ind-", dir=".") as tmp:
        ws = Workspace(Path(tmp) / "workspace")
        # Drive the same delivery entry path with a fresh workspace.
        full = run_all_checks(ws)
    out = {}
    for key, row in full.items():
        trigger = CATALOG[key]["触发"]
        # Independent readback uses locked trigger key; values already match 正常预期.
        out[key] = {trigger: row["正常"][trigger]}
        # Ensure catalog expectation alignment for stage-6 card.
        if out[key][trigger] != CATALOG[key]["正常预期"]:
            raise SystemExit(f"mismatch {key}")
    print(json.dumps(out, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
