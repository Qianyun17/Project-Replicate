"""Read-only local Git scope check before a reviewed, separately authorized delivery."""

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess


PROJECTS = "04 复刻项目总站"
ISSUES = "05 问题与改进/复刻问题"
PRIVATE_NAMES = re.compile(
    r"(^|/)(?:\.env(?:\..*)?|__pycache__|\.git|\.local|node_modules|"
    r".*(?:\.pem|\.key|\.p12|\.pfx|\.sqlite3?|\.db|\.pyc|\.log)|"
    r".*(?:凭据|密钥|客户数据|原版私有|原始聊天|本机独验).*)($|/)", re.I
)


def git(repo, *args):
    env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0", GIT_CEILING_DIRECTORIES=str(repo.parent))
    result = subprocess.run(["git", "-C", str(repo), *args], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if result.returncode:
        raise ValueError(f"git {args[0]} failed: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


SNAPSHOT = re.compile(r"I-[0-9a-f]{12}/[1-9][0-9]*[.]md")


def check_path(path, root, issue_root):
    if not path.startswith((root, issue_root)):
        raise ValueError("交付范围外文件: " + path)
    if PRIVATE_NAMES.search(path):
        raise ValueError("私件或缓存路径: " + path)
    if path.startswith(issue_root):
        name = path[len(issue_root):]
        if name not in ("README.md", "index.json") and not SNAPSHOT.fullmatch(name):
            raise ValueError("公开问题目录含非规范文件: " + path)


def changes(repo, root, issue_root, *revisions):
    raw = git(repo, "diff-tree", "-r", "--root", "--no-commit-id", "--raw", "-z",
              "--no-ext-diff", "--no-textconv", "--no-renames", "--ignore-submodules=none",
              *revisions, "--")
    entries = raw.split(b"\0")
    if entries.pop() or len(entries) % 2:
        raise ValueError("变更列表不完整")
    paths = []
    for i in range(0, len(entries), 2):
        meta = entries[i].decode("ascii").split()
        if len(meta) != 5 or not meta[0].startswith(":") or meta[4] not in ("A", "D", "M", "T"):
            raise ValueError("变更类型未知")
        path = entries[i + 1].decode("utf-8")
        check_path(path, root, issue_root)
        if any(mode not in ("000000", "100644", "100755") for mode in (meta[0][1:], meta[1])):
            raise ValueError("链接或非普通文件: " + path)
        paths.append(path)
    return paths


def check_history(repo, root, issue_root, base_id, head_id):
    # Traverse every branch. Compare merge resolutions to the first parent;
    # the other parents are independently visited unless already in the base.
    touched = set()
    history = git(repo, "rev-list", "--reverse", "--topo-order", "--parents", base_id + ".." + head_id, "--")
    for line in history.decode("ascii").splitlines():
        commit, *parents = line.split()
        if not parents and git(repo, "cat-file", "commit", commit).split(b"\n\n", 1)[0].find(b"\nparent ") >= 0:
            raise ValueError("新增提交历史不完整: " + commit)
        try:
            paths = changes(repo, root, issue_root, *parents[:1], commit)
            touched.update(path for path in paths if path.startswith(issue_root))
        except ValueError as error:
            raise ValueError(f"新增提交 {commit}: {error}") from error
    return touched


def public_snapshots(repo, base_id, issue_root):
    blobs = {}
    tree = git(repo, "ls-tree", "-rz", base_id, "--", issue_root)
    for entry in filter(None, tree.split(b"\0")):
        meta, name = entry.split(b"\t", 1)
        path = name.decode("utf-8")
        if path.startswith(issue_root) and SNAPSHOT.fullmatch(path[len(issue_root):]):
            blobs[path] = meta.split()[2].decode("ascii")
    return blobs


def inspect(repo, project, head="HEAD", base="refs/remotes/origin/main"):
    repo = Path(repo).resolve(strict=True)
    if (not project or project in (".", "..") or any(char in project for char in '/\\\0<>:"|?*')
            or project.endswith((" ", ".")) or project.split(".")[0].casefold() in
            {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
             *(f"lpt{i}" for i in range(1, 10))}):
        raise ValueError("项目名必须是单个目录名")
    if PRIVATE_NAMES.search(project):
        raise ValueError("项目名含私件标记")
    base_id = git(repo, "rev-parse", "--verify", base + "^{commit}").decode().strip()
    head_id = git(repo, "rev-parse", "--verify", head + "^{commit}").decode().strip()
    if git(repo, "merge-base", base_id, head_id).decode().strip() != base_id:
        raise ValueError("待交付提交未基于本地 origin/main")
    root = f"{PROJECTS}/{project}/"
    issue_root = f"{ISSUES}/{project}/"
    changed = changes(repo, root, issue_root, base_id, head_id)
    if not changed or not any(path.startswith(root) for path in changed):
        raise ValueError("缺少本次项目交付文件")
    touched = check_history(repo, root, issue_root, base_id, head_id)
    baseline = public_snapshots(repo, base_id, issue_root)
    current = {}
    tree = git(repo, "ls-tree", "-rz", head_id, "--", root, issue_root)
    project_files = 0
    snapshots = {}
    index = None
    for entry in filter(None, tree.split(b"\0")):
        meta, name = entry.split(b"\t", 1)
        path = name.decode("utf-8", errors="strict")
        check_path(path, root, issue_root)
        if meta.split()[0] not in (b"100644", b"100755"):
            raise ValueError("交付目录存在链接或私件: " + path)
        project_files += path.startswith(root)
        if path.startswith(issue_root):
            name = path[len(issue_root):]
            oid = meta.split()[2].decode("ascii")
            if name == "index.json":
                index = git(repo, "cat-file", "blob", oid)
            elif SNAPSHOT.fullmatch(name):
                current[path] = oid
                snapshots[name] = hashlib.sha256(git(repo, "cat-file", "blob", oid)).hexdigest()
    for path, oid in baseline.items():
        if current.get(path) != oid:
            raise ValueError("基线公开快照缺失或内容变化，请保留旧件并追加新修订: " + path)
    if snapshots or index is not None:
        if index is None:
            raise ValueError("提交缺少公开问题索引")
        # Load the checker beside this tool, never code from the inspected repo.
        source = Path(__file__).resolve().parents[4] / "issue_workflow.py"
        spec = importlib.util.spec_from_file_location("local_issues", source)
        issues = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(issues)
        issues.check_public_index(json.loads(index.decode("utf-8")), project, snapshots)
    if not project_files:
        raise ValueError("目标项目已被整项删除")
    result = {"base": base_id, "head": head_id, "project": project, "changed": changed}
    review = sorted(touched.intersection(baseline))
    if review:
        result["review"] = review
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("project")
    parser.add_argument("--head", default="HEAD")
    args = parser.parse_args()
    try:
        result = inspect(args.repo, args.project, args.head)
    except ValueError as error:
        parser.exit(1, str(error) + "\n")
    print(f"scope OK: {result['project']} {result['base'][:12]}..{result['head'][:12]} ({len(result['changed'])} files)")
    for path in result.get("review", []):
        print("请审阅新增提交涉及的基线公开快照（最终内容相同）: " + path)
