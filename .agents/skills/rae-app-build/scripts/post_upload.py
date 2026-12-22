"""Inspect 03 and 05 and prepare a read-only Notion handoff for published uploads."""

import argparse
import importlib
import json
from pathlib import Path
import re
from urllib.parse import quote

import comparison
import project
import upload
from stage import git


PUBLISHED_PROJECTS = ("Laper", "OpenRefine", "Tally")
CHECKS = (("03", "post_assets", {"public_only": True}), ("05", "post_issues", {}))


def inspect_published(before, after):
    root = Path.cwd()
    commits = (after,) if before is None else (before, after)
    if not all(re.fullmatch(r"[0-9a-f]{40}", commit) for commit in commits):
        raise ValueError("请提供 main 更新前后的完整提交号")
    if git("rev-parse", "--show-prefix").strip() or git("rev-parse", "HEAD").decode().strip() != after:
        raise ValueError("请在更新后的 main 快照根目录运行")
    if git("--no-optional-locks", "status", "--porcelain=v1", "--untracked-files=all", "--ignored=matching"):
        raise ValueError("请使用干净的 main 快照")
    names = PUBLISHED_PROJECTS
    if before is not None:
        if git("merge-base", before, after).decode().strip() != before:
            raise ValueError("main 快照缺少线性更新范围")
        note_pattern = f":(glob){project.BASE}/*/{upload.NOTE}"
        changed = git("diff", "--name-only", "-z", "--no-renames", "--diff-filter=AM",
                      before, after, "--", note_pattern).decode("utf-8")
        names = sorted({Path(path).parent.name for path in changed.split("\0") if path})

    reports = []
    for name in names:
        report = {"project": name, "main": after, "key": f"{after}/{name}", "checks": {}}
        reports.append(report)
        try:
            path = project.folder(name)
            if before is None:
                if not git("ls-tree", "-z", after, "--", path.as_posix()).startswith(b"040000 tree "):
                    raise ValueError("main 上缺少指定公开项目")
            else:
                tree = upload.entries(path, after)
                note = upload.read(tree, upload.NOTE).decode("utf-8-sig").replace("\r\n", "\n")
                if not note.startswith(upload.header(path, tree)):
                    raise ValueError("上传说明与 main 项目文件不符")
        except (ValueError, KeyError) as error:
            report["error"] = str(error)
            continue

        if before is not None:
            # Paths are relative to the verified repository, never a local remote URL.
            directory = quote(path.as_posix())
            snapshot = f"blob/{after}/{directory}"
            report["notion"] = {
                "status": "待核",
                "action": "主控按《正式交付》核对授权和发布代码，只在「已复刻项目」下维护独立成品子页，禁止改写原拆解页。读回子页和父级导航",
                "project": f"tree/main/{directory}",
                "acceptance": f"{snapshot}/{quote(upload.NOTE)}",
                "comparison": f"{snapshot}/{quote(comparison.NAME)}" if comparison.NAME in tree else None,
            }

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
    parser.add_argument("before", nargs="?", help="更新前的 main 提交号")
    parser.add_argument("after", nargs="?", help="更新后的 main 提交号")
    parser.add_argument("--published-projects", metavar="MAIN_SHA", help="只读复查当前公开的三个项目")
    args = parser.parse_args()
    if args.published_projects and args.before is None:
        after, mode = args.published_projects, "published_projects"
    elif not args.published_projects and args.before and args.after:
        after, mode = args.after, "upload"
    else:
        parser.error("请提供前后两个提交号，或仅用 --published-projects MAIN_SHA")
    try:
        reports = inspect_published(args.before, after)
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps({"main": after, "mode": mode, "uploads": reports}, ensure_ascii=False, indent=2))
    return any("error" in report or any(check["status"] == "error" for check in report["checks"].values())
               for report in reports)


if __name__ == "__main__":
    raise SystemExit(main())
