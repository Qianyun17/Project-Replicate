"""Local evidence only. No network, checkout, merge or automatic recovery."""
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

import project
import stage as s

BASE = Path(".local/updates")
SHARED = "03 共用资源/"
GROUPS = {
    "通用模块": (SHARED + "通用模块", "*"),
    "个人经验": (".local/个人经验", "*"),
    "历史回执": (".local/rae-history", "*.json"),
}


def read(path):
    project.safe(path)
    s.require(path.is_file(), "无法核实文件 " + str(path))
    return path.read_bytes()


def fail(error):
    raise error


def metadata(board):
    count = len(board)
    records = {"项目暂停与接手": {}, "复盘": {}}
    root = Path(project.BASE)
    project.safe(root)
    note = "00 项目管理/接手核对.md"
    for folder in root.iterdir():
        project.safe(folder)
        if not folder.is_dir():
            continue
        files = {}
        for key in (s.HOLD, note, s.REPORT):
            path = folder / key
            project.safe(path)
            try:
                path.stat()
            except FileNotFoundError:
                continue
            data = read(path)
            group = "复盘" if key == s.REPORT else "项目暂停与接手"
            records[group][str(path)] = hashlib.sha256(data).hexdigest()
            if key == s.HOLD:
                files[key] = ""  # The marker alone is sufficient.
            elif key == note:
                try:
                    files[key] = data.decode("utf-8-sig")
                except UnicodeError as exc:
                    raise ValueError("接手核对无法解码，保留原记录") from exc
                s.require(files[key].strip() and "\x00" not in files[key], "接手核对损坏或为空")
        if s.held(files) and not s.paused(folder.name, board):
            count += 1
    return count, records


def inventory():
    groups = {"暂停清单": [Path(s.BOARD_HOLDS)],
              "经验索引": [Path(SHARED + f) for f in ("可复用资产.json", "持续改进.json", "方法索引.md")]}
    for label, (folder, pattern) in GROUPS.items():
        root = Path(folder)
        project.safe(root)
        groups[label] = []
        if not root.exists():
            continue
        s.require(root.is_dir(), "资产目录异常 " + folder)
        for parent, dirs, files in os.walk(root, onerror=fail):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in ("node_modules", "private", "credentials", "secrets")]
            for d in dirs:
                project.safe(Path(parent, d))
            for name in files:
                p = Path(parent, name)
                # These checks were formerly in tests/ and remain covered by the release digest.
                if p.parent == Path("03 共用资源/通用模块/体系自检") and p.match("test*.py"):
                    project.safe(p)
                    continue
                if (p.match(pattern) and not name.startswith(".")
                        and p.suffix.lower() not in (".pem", ".key", ".p12", ".env")
                        and not any(key in name.lower() for key in ("credential", "secret", "token", "password", "凭据", "私钥"))):
                    groups[label].append(p)
    guide = Path(SHARED + "通用模块/README.md")
    if guide in groups["通用模块"]:
        groups["通用模块"].remove(guide)
        groups["经验索引"].append(guide)
    return {k: {str(p): hashlib.sha256(read(p)).hexdigest() for p in sorted(paths)}
            for k, paths in groups.items()}


def changed(old, new):
    # setup appends a receipt. Every previous receipt must survive byte for byte.
    history = "历史回执"
    delta = [k for k in old.keys() | new.keys() if k != history and old.get(k) != new.get(k)]
    # Only the reviewed relocation of the exact original catalog is equivalent.
    if "经验索引" in delta:
        pair = tuple(hashlib.sha256(json.dumps(x.get("经验索引"), sort_keys=True).encode()).hexdigest()
                     for x in (old, new))
        if pair == ("55e85b12441f73bafb1356f2a7e4421e65a3eebae185f262fa963e05d0e8abe4",
                    "fcba3eb2ea60779bc657f926db5da8ffae18b2febed7cd8fc13893ac5270a6f9"):
            delta.remove("经验索引")
    if not old[history].items() <= new[history].items():
        delta.append(history)
    return sorted(delta)


def git(*args):
    return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL).decode().strip()


def check(rae, phase, number):
    with rae.single_writer():
        project.safe(BASE)
        try:
            holds = s.paused_projects(read(Path(s.BOARD_HOLDS)))
        except (json.JSONDecodeError, UnicodeError) as exc:
            raise ValueError("暂停清单损坏，保留原记录") from exc
        paused, records = metadata(holds)
        s.require(git("check-ignore", "--", ".local/updates/test") == ".local/updates/test",
                  "更新记录目录未被 Git 忽略")
        env = rae.environment()
        head = env["提交"]
        branch = git("branch", "--show-current")
        dirty = bool(git("status", "--porcelain", "--untracked-files=all"))
        assets = inventory() | records
        raw = read(rae.INSTALL)
        receipt = json.loads(raw)
        digest = read(Path("00 工作台/rae-release.sha256")).decode().strip()
        problems = []
        if not head or env["来源"] == "待核":
            problems.append("来源或提交不明")
        if branch != ("" if phase == "trial" else "main"):
            problems.append("分支不符")
        if paused:
            problems.append("存在暂停项目")
        if dirty:
            problems.append("本地有改动")
        if (receipt.get("状态") != "方法自检通过" or receipt.get("方法") != digest
                or receipt.get("环境", {}).get("提交") != head or rae.installation() != digest):
            problems.append("回执或方法不匹配")
        if phase == "before":
            number = str(time.time_ns())
        s.require(number and number.isascii() and number.isdigit(), "使用本次更新记录号")
        folder = BASE / number
        project.safe(folder)
        result = dict(记录号=number, 步骤=phase, 来源=env["来源"], 分支=branch or "分离",
                      提交=head, 摘要=digest, 回执状态=receipt.get("状态"), 写入="检查时已取得项目写锁", 总表条目=len(holds), 暂停数=paused,
                      改动=dirty, 分类数量={k: len(v) for k, v in assets.items()}, 问题=problems)
        if phase == "before":
            folder.mkdir(parents=True)
            rae.save(folder / "receipt.json", raw)
        else:
            old = json.loads(read(folder / "before.json"))
            delta = changed(old["清单"], assets)
            result["变化分类"] = delta
            if delta or old["问题"]:
                problems.append("资产变化或初检有问题")
            if phase in ("ready", "rollback") and head != old["提交"]:
                problems.append("未处于原提交")
            if phase == "ready":
                if read(folder / "receipt.json") != raw:
                    problems.append("初检后自检回执变化")
                target = git("rev-parse", "--verify", "refs/remotes/origin/main^{commit}")
                result["目标"] = target
                if target == head or git("merge-base", head, target) != head:
                    problems.append("无可快进更新或已分叉")
            if phase in ("trial", "final"):
                ready = json.loads(read(folder / "ready.json"))
                if ready["问题"] or head != ready["目标"]:
                    problems.append("试切换前核对失败或目标不符")
                if phase == "final":
                    trial = json.loads(read(folder / "trial.json"))
                    if trial["问题"] or trial["提交"] != head or changed(trial["清单"], assets):
                        problems.append("试切换未通过")
        record = folder / (phase + ".json")
        s.require(not record.exists(), "该步骤已有记录，保留原件并重新初检")
        rae.write(record, dict(result, 清单=assets))
        return result
