"""Read-only local Git scope check before a reviewed, separately authorized delivery."""

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys


PROJECTS = "04 复刻项目总站"
ISSUE_FOLDER = "问题与修复"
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
    if not path.startswith(root):
        raise ValueError("交付范围外文件: " + path)
    if PRIVATE_NAMES.search(path):
        raise ValueError("私件或缓存路径: " + path)
    if path == issue_root.rstrip("/"):
        raise ValueError("公开问题路径须为目录: " + path)
    if path.startswith(issue_root):
        name = path[len(issue_root):]
        if name not in ("README.md", "index.json") and not SNAPSHOT.fullmatch(name):
            raise ValueError("公开问题目录含非规范文件: " + path)


# One already-public document. Require the same move in both the net and per-commit diff.
_OPENREFINE_DIR = f"{PROJECTS}/OpenRefine/06 部署与运行/"
_OLD_GUIDE = _OPENREFINE_DIR + "GoogleSheets凭据说明.md"
_NEW_GUIDE = _OPENREFINE_DIR + "GoogleSheets接入说明.md"
_GUIDE_BLOB = "eab8c9e22d95323dc7967d9ed2aff1e5ba33177e"


def guide_move(root, rows):
    if root != f"{PROJECTS}/OpenRefine/":
        return False
    zero = "0" * 40
    pair = [(path, meta) for path, meta in rows if path in (_OLD_GUIDE, _NEW_GUIDE)]
    return len(pair) == 2 and dict(pair) == {
        _OLD_GUIDE: [":100644", "000000", _GUIDE_BLOB, zero, "D"],
        _NEW_GUIDE: [":000000", "100644", zero, _GUIDE_BLOB, "A"],
    }


def changes(repo, root, issue_root, *revisions):
    raw = git(repo, "diff-tree", "-r", "--root", "--no-commit-id", "--raw", "-z",
              "--no-ext-diff", "--no-textconv", "--no-renames", "--ignore-submodules=none",
              *revisions, "--")
    entries = raw.split(b"\0")
    if entries.pop() or len(entries) % 2:
        raise ValueError("变更列表不完整")
    rows = []
    for i in range(0, len(entries), 2):
        meta = entries[i].decode("ascii").split()
        if len(meta) != 5 or not meta[0].startswith(":") or meta[4] not in ("A", "D", "M", "T"):
            raise ValueError("变更类型未知")
        path = entries[i + 1].decode("utf-8")
        rows.append((path, meta))
    moved = guide_move(root, rows)
    for path, meta in rows:
        if not (moved and path == _OLD_GUIDE):
            check_path(path, root, issue_root)
        if any(mode not in ("000000", "100644", "100755") for mode in (meta[0][1:], meta[1])):
            raise ValueError("链接或非普通文件: " + path)
    return [path for path, _ in rows]


def check_history(repo, root, issue_root, base_id, head_id, inspect_blob=None):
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
            if inspect_blob:
                changed = set(paths)
                for item in git(repo, "ls-tree", "-rz", commit, "--", root).split(b"\0"):
                    if item:
                        meta, name = item.split(b"\t", 1)
                        if name.decode() in changed:
                            inspect_blob(name.decode(), git(repo, "cat-file", "blob", meta.split()[2].decode()))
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


_UNSET = object()


def strict_json(raw):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError
        return obj

    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise ValueError("公开清单或索引格式错误或含重复字段") from None


def expected_snapshots(expected, project):
    if (type(expected) is not dict or set(expected) != {"public_project", "issues"}
            or expected["public_project"] != project or type(expected["issues"]) is not list):
        raise ValueError("拟公开清单格式或项目不符")
    result = {}
    for row in expected["issues"]:
        if (type(row) is not dict or set(row) != {"id", "revision", "sha256"}
                or type(row["id"]) is not str or not re.fullmatch(r"I-[0-9a-f]{12}", row["id"])
                or type(row["revision"]) is not int or row["revision"] < 1
                or type(row["sha256"]) is not str or not re.fullmatch(r"[0-9a-f]{64}", row["sha256"])):
            raise ValueError("拟公开清单条目无效")
        name = f"{row['id']}/{row['revision']}.md"
        if name in result:
            raise ValueError("拟公开清单重复修订")
        result[name] = row["sha256"]
    return result


def inspect(repo, project, head="HEAD", base="refs/remotes/origin/main", *, expected=_UNSET, inspect_blob=None):
    repo = Path(repo).resolve(strict=True)
    if (not project or project in (".", "..") or any(char in project for char in '/\\\0<>:"|?*')
            or project.endswith((" ", ".")) or project.split(".")[0].casefold() in
            {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
             *(f"lpt{i}" for i in range(1, 10))}):
        raise ValueError("项目名必须是单个目录名")
    if PRIVATE_NAMES.search(project):
        raise ValueError("项目名含私件标记")
    batch = None if expected is _UNSET else expected_snapshots(expected, project)
    base_id = git(repo, "rev-parse", "--verify", base + "^{commit}").decode().strip()
    head_id = git(repo, "rev-parse", "--verify", head + "^{commit}").decode().strip()
    if git(repo, "merge-base", base_id, head_id).decode().strip() != base_id:
        raise ValueError("待交付提交未基于本地 origin/main")
    root = f"{PROJECTS}/{project}/"
    issue_root = f"{root}{ISSUE_FOLDER}/"
    changed = changes(repo, root, issue_root, base_id, head_id)
    if not changed or not any(not path.startswith(issue_root) for path in changed):
        raise ValueError("缺少本次项目交付文件")
    touched = check_history(repo, root, issue_root, base_id, head_id, inspect_blob)
    baseline = public_snapshots(repo, base_id, issue_root)
    current = {}
    tree = git(repo, "ls-tree", "-rz", head_id, "--", root)
    project_files = 0
    snapshots = {}
    index = None
    for entry in filter(None, tree.split(b"\0")):
        meta, name = entry.split(b"\t", 1)
        path = name.decode("utf-8", errors="strict")
        check_path(path, root, issue_root)
        if meta.split()[0] not in (b"100644", b"100755"):
            raise ValueError("交付目录存在链接或私件: " + path)
        project_files += not path.startswith(issue_root)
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
        source = Path(__file__).resolve().parents[4] / "00 工作台/系统配置/issue_workflow.py"
        spec = importlib.util.spec_from_file_location("local_issues", source)
        issues = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(issues)
        data = strict_json(index) if batch is not None else json.loads(index.decode("utf-8"))
        issues.check_public_index(data, project, snapshots)
    if not project_files:
        raise ValueError("目标项目已被整项删除")
    result = {"base": base_id, "head": head_id, "project": project, "changed": changed}
    if batch is not None:
        previous = {path[len(issue_root):] for path in baseline}
        if snapshots.keys() != previous | batch.keys():
            raise ValueError("候选提交有遗漏或未列入本批的公开快照")
        if any(snapshots[name] != digest for name, digest in batch.items()):
            raise ValueError("拟公开快照原始内容摘要不符")
        result["expected_checked"] = len(batch)
    review = sorted(touched.intersection(baseline))
    if review:
        result["review"] = review
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("project")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--expected-public", choices=["-"], help="从标准输入核对独立审定的本批公开快照清单")
    args = parser.parse_args()
    try:
        expected = strict_json(sys.stdin.buffer.read()) if args.expected_public else _UNSET
        result = inspect(args.repo, args.project, args.head, expected=expected)
    except ValueError as error:
        parser.exit(1, str(error) + "\n")
    print(f"scope OK: {result['project']} {result['base'][:12]}..{result['head'][:12]} ({len(result['changed'])} files)")
    if "expected_checked" in result:
        print(f"已核本批拟公开快照 {result['expected_checked']} 件，仅限最终提交")
    else:
        print("未提供拟公开清单，本批完整性未核")
    for path in result.get("review", []):
        print("请审阅新增提交涉及的基线公开快照（最终内容相同）: " + path)
