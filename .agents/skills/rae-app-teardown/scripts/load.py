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
print("RAE loaded:", *names)
