"""Read Git objects only. Run this program from the trusted base revision."""
import sys
import re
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
        # A progress upload is never a business verdict. Inspect raw Git blobs first.
        import upload, stage
        paused = stage.paused(project.name, holds)
        if upload.check(project, base, head, paused):
            continue
        old=snapshot(project,base)
        new=snapshot(project,head)
        require(new,"整项删除须另行处理")
        import verified
        if not verified.is_current(new) and old.get(stage.STATE)!=new.get(stage.STATE):
            require(len(stage.progress(new))<len(stage.progress(old)),'新验收必须采用 6.0 证据')
        import local_web, usable, comparison
        if usable.RECORD in old or usable.RECORD in new:
            require(local_web.RECORD not in new and local_web.RECORD not in old, '不得混用验收记录')
            import delivery_scope
            delivery_scope.inspect(Path.cwd(), project.name, head, base)
            print(project, usable.validate(project.name, old, new, paused))
            comparison.validate(new, stage.read_json(new, usable.RECORD)['功能'])
        elif local_web.RECORD in old or local_web.RECORD in new:
            print(project, local_web.validate(project.name, old, new, paused))
            record = stage.read_json(new, local_web.RECORD)
            skills = {m[1].upper() for path in new
                      if (m := re.match(r'04 程序源码/skills/laper-(s[0-9]+)-[^/]+/SKILL.md$', path))}
            comparison.validate(new, record['功能'], set(record['草案']) | skills)
        else:
            level = transition(old, new, paused)
            print(project, "已核对阶段", level)
            if level == 7 and not paused and not stage.held(new):
                features = (verified.read(new, verified.card(2))['功能'] if verified.is_current(new)
                            else stage.parse(new[stage.DATA]))
                comparison.validate(new, features)
    print("Checked projects:",len(projects))


if __name__=="__main__":
    check(*sys.argv[1:])
