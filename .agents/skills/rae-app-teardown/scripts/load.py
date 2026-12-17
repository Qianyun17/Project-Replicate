"""Load complete shared instructions for an explicitly selected RAE task."""
import argparse
from hashlib import sha256
from pathlib import Path

root = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("task", choices=["product", "find", "business", "both", "build"])
task = parser.parse_args().task
names = ["rae-app-teardown"]
if task in {"find", "both"}:
    names.append("rae-project-discovery")
if task in {"business", "both"}:
    names.append("rae-business-analysis")
if task == "build":
    names.extend(["rae-project-orchestrator", "rae-app-build"])
for name in names:
    folder = root / name
    files = [folder / "SKILL.md"]
    if name != names[0]:
        files.append(folder / "references/tools.md")
    for path in files:
        data = path.read_bytes()
        print(f"--- {path.relative_to(root)} {sha256(data).hexdigest()} ---")
        print(data.decode("utf-8"))
if task == "build":
    import sys
    sys.path.insert(0, str(root / 'rae-app-build/scripts'))
    from continuity import brief, GUIDE
    repo = root.parents[1]
    if not (repo / GUIDE).is_file() and (repo / 'Project Replicate' / GUIDE).is_file():
        repo = repo / 'Project Replicate'
    print((repo / GUIDE).read_text(encoding='utf8'))
    entry = repo / '02 应用复刻与开发/新手入口.md'
    if entry.is_file():
        print(entry.read_text(encoding='utf8'))
    execution = repo / '02 应用复刻与开发/复刻执行与交付.md'
    if execution.is_file():
        print(execution.read_text(encoding='utf8'))
    audit_guide = repo / '02 应用复刻与开发/免费复测与接手.md'
    if audit_guide.is_file():
        print(audit_guide.read_text(encoding='utf8'))
    holds = repo / '00 工作台/暂停项目.json'
    if holds.is_file():
        print('暂停项目，缺少明确恢复授权不得继续', holds.read_text(encoding='utf8'))
    else:
        print('暂停清单缺失，须核实授权与暂停记录')
    brief(repo)
print("RAE loaded:", *names)
