"""Sync reviewed text files for one project to a development branch."""
import argparse
from pathlib import Path
import re
import subprocess
from stage import snapshot, transition, BOARD_HOLDS, paused_projects, paused
from coordination import TASKS, IMPROVE
from project import BASE, BOARD, DATA, HAND, STATUS, folder, run, safe

ORIGINS = {"https://github.com/Qianyun17/Project-Replicate.git",
           "git@github.com:Qianyun17/Project-Replicate.git"}
SECRET = re.compile(r"-----BEGIN [^\n]*PRIVATE KEY|gh[pousr]_[\w-]{15,}|github_pat_|sk-[\w-]{18,}|AKIA[A-Z0-9]{16}|(?:password|token|secret|api[_-]?key)\s*[\"']?\s*[:=]\s*[\"']?[^\s]{8,}", re.I)


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def verify(path, project):
    if path != Path(BOARD) and (project not in path.parents or ".." in path.parts):
        raise ValueError("文件超出本项目")
    safe(path)
    if any(re.search(r"^\.env|^\.git$|credentials|secret|^private$|^\.local$|\.pem$|\.key$|\.p12$|\.log$|\.sqlite|\.db$|\.npmrc|^id_rsa", part, re.I) for part in path.parts):
        raise ValueError(f"排除敏感路径 {path}")
    if path.stat().st_size > 2_000_000:
        raise ValueError(f"请单独审核大文件 {path}")
    text = path.read_text(encoding="utf8")
    if "\x00" in text or SECRET.search(text):
        raise ValueError(f"请单独审核内容 {path}")


def sync(action, name, files):
    p = folder(name)
    branch = git("branch","--show-current")
    if branch != "projects/development" and not branch.startswith("projects/"+name.split()[0]+"/"):
        raise ValueError("仅允许项目开发分支")
    if branch == "projects/development" and action != "start" and git("remote","get-url","origin").endswith("Qianyun17/Project-Replicate.git"):
        raise ValueError("受保护分支。请使用 projects/项目编号/任务 分支推送后开 PR")
    for flag in [[],["--push"]]:
        if git("remote","get-url",*flag,"--all","origin") not in ORIGINS:
            raise ValueError("核对远端地址")
    if git("rev-parse","--show-prefix") or git("diff","--cached","--name-only") or git("ls-files","-u"):
        raise ValueError("请从根目录启动并先核对已有暂存和冲突")
    ref = "refs/heads/"+branch
    remote = git("ls-remote","origin",ref).split()
    base = remote[0] if remote else git("ls-remote","origin","refs/heads/projects/development").split()[0]
    git("fetch","origin",base)
    head = git("rev-parse","HEAD")
    if action == "start":
        if git("status","--porcelain"):
            raise ValueError("保留本地修改，先核对再接手")
        git("merge","--ff-only",base)
        print("已核对基线",git("rev-parse","HEAD"))
        return
    if head != base:
        raise ValueError("存在远端变化或未推送提交，先检查差异再续传")
    if not files:
        raise ValueError("请明确指定已审阅的本轮文件")
    paths = {Path(f) for f in files}
    for path in paths:
        verify(path,p)
    run("refresh",name)
    paths.update([Path(BOARD),p/TASKS,p/IMPROVE,p/DATA,p/STATUS,p/"03 功能开发/功能卡.md",
                  p/"00 项目管理/人工介入事项.md",p/"00 项目管理/待办事项.md"])
    if git("status","--porcelain","--",str(p/HAND)) and p/HAND not in paths:
        raise ValueError("请审核并包含接手说明")
    for path in paths:
        verify(path,p)
    before = snapshot(p,"HEAD")
    candidate = before.copy()
    for path in paths:
        if path != Path(BOARD):
            candidate[path.relative_to(p).as_posix()] = path.read_bytes().decode()
    tracked = git('ls-tree','HEAD','--',BOARD_HOLDS)
    holds = paused_projects(git('show','HEAD:'+BOARD_HOLDS)) if tracked else {}
    completed = transition(before,candidate,paused(name,holds))
    if action in ("功能","修复") and completed < 4 and candidate != before:
        raise ValueError("技术验证未完成，请用进度记录当前阶段")
    if action == "交付" and completed != 7:
        raise ValueError("交付须完成七阶段")
    args = sorted(map(str, paths))
    # Never include another project's pending index rows.
    if git("ls-files","--",BOARD):
        lines = git("diff","--unified=0","--",BOARD).splitlines()
        for line in lines:
            if line.startswith(("-- [","+- [")) and not line[1:].startswith(f"- [{name}]("):
                raise ValueError("工作台存在其他项目变更，请先独立同步")
    git("--literal-pathspecs","add","--",*args)
    git("diff","--cached","--check")
    if git("diff","--cached","--name-only"):
        git("--literal-pathspecs","commit","--only","-m",f"{name} · {action}","--",*args)
    current = git("rev-parse","HEAD")
    if current != base or not remote:
        git("push","origin",current+":"+ref)
    if git("ls-remote","origin",ref).split()[0] != current:
        raise ValueError("未核实远端提交")
    print("远端已核实",branch,current)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["start","建档","进度","功能","修复","阻塞","暂停","交付"])
    parser.add_argument("name")
    parser.add_argument("files",nargs="*")
    args=parser.parse_args()
    try:
        sync(args.action,args.name,args.files)
    except (OSError, ValueError, IndexError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"未确认同步，保留现场。{exc}")
