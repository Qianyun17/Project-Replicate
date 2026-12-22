"""Read 03 and 05 for uploads in one published main snapshot."""

import argparse
import importlib
import json
from pathlib import Path
import re

import project
import upload
from stage import git


CHECKS = (("03", "post_assets", {"public_only": True}), ("05", "post_issues", {}))


def inspect_published(before, after):
    root = Path.cwd()
    if not all(re.fullmatch(r"[0-9a-f]{40}", commit) for commit in (before, after)):
        raise ValueError("请提供 main 更新前后的完整提交号")
    if git("rev-parse", "--show-prefix").strip() or git("rev-parse", "HEAD").decode().strip() != after:
        raise ValueError("请在更新后的 main 快照根目录运行")
    if git("--no-optional-locks", "status", "--porcelain=v1", "--untracked-files=all", "--ignored=matching"):
        raise ValueError("请使用干净的 main 快照")
    if git("merge-base", before, after).decode().strip() != before:
        raise ValueError("main 快照缺少线性更新范围")

    note_pattern = f":(glob){project.BASE}/*/{upload.NOTE}"
    changed = git("diff", "--name-only", "-z", "--no-renames", "--diff-filter=AM",
                  before, after, "--", note_pattern).decode("utf-8")
    reports = []
    for name in sorted({Path(path).parent.name for path in changed.split("\0") if path}):
        report = {"project": name, "main": after, "key": f"{after}/{name}", "checks": {}}
        reports.append(report)
        try:
            path = project.folder(name)
            tree = upload.entries(path, after)
            note = upload.read(tree, upload.NOTE).decode("utf-8-sig").replace("\r\n", "\n")
            if not note.startswith(upload.header(path, tree)):
                raise ValueError("上传说明与 main 项目文件不符")
        except (ValueError, KeyError) as error:
            report["error"] = str(error)
            continue

        for section, module, options in CHECKS:
            try:
                result = importlib.import_module(module).inspect_project(root, name, **options)
                if not isinstance(result, dict):
                    raise TypeError("联查接口需返回字典")
                json.dumps(result, allow_nan=False)
            except Exception as error:
                # Keep the other inspector runnable. Avoid printing private paths from exceptions.
                report["checks"][section] = {"status": "error", "error": type(error).__name__}
            else:
                report["checks"][section] = {"status": "read", "result": result}
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", help="更新前的 main 提交号")
    parser.add_argument("after", help="更新后的 main 提交号")
    args = parser.parse_args()
    try:
        reports = inspect_published(args.before, args.after)
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps({"main": args.after, "uploads": reports}, ensure_ascii=False, indent=2))
    return any("error" in report or any(check["status"] == "error" for check in report["checks"].values())
               for report in reports)


if __name__ == "__main__":
    raise SystemExit(main())
