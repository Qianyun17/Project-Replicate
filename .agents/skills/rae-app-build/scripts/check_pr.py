"""Read Git objects only. Run this program from the trusted base revision."""
import sys
from pathlib import Path
from continuity import CATALOG, validate
from stage import BOARD_HOLDS, paused_projects, BASE, folder, git, snapshot, transition, require


def check(base,head):
    def blob(path):
        mode = git('ls-tree','-z',head,'--',path)
        require(mode.startswith((b'100644 blob ',b'100755 blob ')), '缺少普通文件 '+path)
        return git('show',head+':'+path)
    if git('ls-tree',base,'--',CATALOG):
        entries = validate(blob(CATALOG), blob)
        print('可供复核的改进', len(entries))
    holds = set()
    for rev in (base,head):
        if git('ls-tree',rev,'--',BOARD_HOLDS):
            holds.update(paused_projects(git('show',rev+':'+BOARD_HOLDS)))
        elif rev == head:
            raise ValueError('缺少暂停清单')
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
        import verified, stage
        if not verified.is_current(new) and old.get(stage.STATE)!=new.get(stage.STATE):
            require(len(stage.progress(new))<len(stage.progress(old)),'新验收必须采用 6.0 证据')
        import local_web, usable
        paused = stage.paused(project.name, holds)
        if usable.RECORD in old or usable.RECORD in new:
            require(local_web.RECORD not in new and local_web.RECORD not in old, '不得混用验收记录')
            import delivery_scope
            delivery_scope.inspect(Path.cwd(), project.name, head, base)
            print(project, usable.validate(project.name, old, new, paused))
        elif local_web.RECORD in old or local_web.RECORD in new:
            print(project, local_web.validate(project.name, old, new, paused))
        else:
            print(project, "已核对阶段", transition(old, new, paused))
    print("Checked projects:",len(projects))


if __name__=="__main__":
    check(*sys.argv[1:])
