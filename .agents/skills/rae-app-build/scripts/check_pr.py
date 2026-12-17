"""Read Git objects only. Run this program from the trusted base revision."""
import sys
from pathlib import Path
from stage import BASE, folder, git, snapshot, transition, require


def check(base,head):
    names=git("diff","--no-renames","--name-only","-z",base,head,"--",BASE).decode().split("\0")
    projects=set()
    for name in filter(None,names):
        parts=Path(name).parts
        if name==BASE+"/README.md":
            continue
        require(len(parts)>=3,"请在本方项目目录内提交")
        projects.add(folder(parts[1]))
    for project in sorted(projects):
        modes=git("ls-tree","-r","-z",head,"--",str(project)).split(b"\0")
        require(all(m.startswith((b"100644 ",b"100755 ")) for m in modes if m),"禁止项目内的链接或子模块")
        old=snapshot(project,base)
        new=snapshot(project,head)
        require(new,"整项删除须另行处理")
        print(project, "已核对阶段", transition(old,new))
    print("Checked projects:",len(projects))


if __name__=="__main__":
    check(*sys.argv[1:])
