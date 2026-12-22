"""Create app folders and render Markdown from a single feature register."""
import argparse
import sys
import subprocess
from coordination import dependencies, metric_line, views, trend
import json
import re
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "00 工作台/系统配置"))

BASE = "04 复刻项目总站"
BOARD = "00 工作台/README.md"
DATA = "01 产品需求/功能清单.json"
STATUS = "00 项目管理/当前进度.md"
HAND = "00 项目管理/AI接手说明.md"
DOCS = {
    "README.md": ["本方名称与版本", "用途与本方范围", "参考链接", "样例与预期结果"],
    HAND: ["更新日期与负责人", "分支与最近可复现版本", "已完成", "未完成及限制", "下一步命令与预期"],
    "01 产品需求/范围与流程.md": ["目标用户与交付物", "保留、调整和排除", "首次、复用与异常"],
    "02 技术设计/开发方案.md": ["架构与数据流", "依赖及许可", "风险与备用方案", "执行顺序与成本"],
    "04 程序源码/README.md": ["代码入口与目录", "配置变量名称"],
    "05 测试与验收/验收记录.md": ["样本和环境", "逐功能预期与实得", "原版对照范围", "异常与重测", "独立复验及证据路径"],
    "06 部署与运行/使用说明.md": ["环境与安装", "启动命令", "测试命令"],
    "07 成品与交付/版本记录.md": ["本方版本和交付入口", "结论与未验证项"],
}
RULES = {"开发": ("待开始","进行中","阻塞","完成"), "验收": ("未验证","部分通过","未通过","通过"),
         "方式": ("复用","配置","自研","待定")}
FIELDS = "名称 用途 操作 实现 依赖 验法 方式 开发 验收 人工 证据".split()


def check_new_name(name):
    # Other invalid Windows characters are already excluded by folder().
    if re.fullmatch(r"CON|PRN|AUX|NUL|(?:COM|LPT)[1-9]", name, re.I):
        raise ValueError(f"Windows 保留设备名 {name}，请改用项目编号加名称后重新查重")


def folder(name):
    if not re.fullmatch(r"[A-Za-z0-9\u4e00-\u9fff][ A-Za-z0-9_\u4e00-\u9fff-]{0,70}", name) or name.endswith(" "):
        raise ValueError("请使用编号、中文、英文、数字、空格或短横线")
    path = Path(BASE) / name
    safe(path)
    return path


def safe(path):
    if any(x.is_symlink() for x in (path, *path.parents)):
        raise ValueError(f"不使用链接路径 {path}")


def write(path, text, generated=False):
    safe(path)
    if path.exists() and not generated:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if generated:
        text = text.rstrip()+"\n"
    path.write_text(text, encoding="utf8", newline="\n")


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"重复编号或字段 {key}")
        result[key] = value
    return result


def read(path):
    safe(path)
    return parse(path.read_text(encoding="utf8"))


def parse(text):
    rows = json.loads(text, object_pairs_hook=unique)
    if not isinstance(rows, dict):
        raise ValueError("清单须为编号到功能的映射")
    for key, row in rows.items():
        if not re.fullmatch(r"F[0-9]{3,}", key) or not isinstance(row, dict):
            raise ValueError(f"功能格式错误 {key}")
        for field in FIELDS:
            v = row.get(field)
            if not isinstance(v, str) or (not v.strip() and field not in ("人工","证据")):
                raise ValueError(f"{key} 缺少 {field}")
            if field in RULES and v not in RULES[field]:
                raise ValueError(f"{key} 请检查 {field}")
        if row["验收"] == "通过" and (not row["证据"].strip() or row["开发"] != "完成"):
            raise ValueError(f"{key} 通过须已完成开发并附证据")
    dependencies(rows)
    return rows


def display_stats(p, rows, files=None):
    """Use the completed on-disk chain, never enrich the locked register itself."""
    import stage
    import verified
    import intake

    if files is None:
        if not (p / verified.TARGET).exists() and not (p / stage.STATE).exists():
            return None
        files = stage.snapshot(p)
    try:
        if not verified.is_current(files):
            return None
        holds = Path(stage.BOARD_HOLDS)
        safe(holds)
        if (stage.held(files) or intake.withdrawal(files)
                or (holds.exists() and stage.paused(p.name, stage.paused_projects(holds.read_bytes())))):
            return {"未统计": "暂停或撤回待核"}
        if verified.target(files)["名称"] != p.name or parse(files[DATA]) != rows:
            return {"未统计": "目标或清单变化，请重新核对"}
        return verified.template_stats(files, verified.verdict(files))
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return {"未统计": "阶段记录或验收依据待核"}


def summary(rows, stats=None):
    n = len(rows)
    done = sum(r["开发"] == "完成" for r in rows.values())
    passed = sum(r["验收"] == "通过" for r in rows.values())
    pending = sum(bool(r["人工"].strip()) for r in rows.values())
    return f"共 {n} 项 · 开发完成 {done} · 程序验收通过 {passed} · 待人工 {pending} · {metric_line(rows, stats)}"


def card_text(field, value):
    """Keep significant whitespace visible without introducing Markdown lines."""
    if not value:
        return "—"
    if field not in ("用途", "验法") or (
        value == value.strip() and "\t" not in value and value.splitlines() == [value]
    ):
        return value
    raw = json.dumps(value, ensure_ascii=False)
    for sep in ("\x85", "\u2028", "\u2029"):
        raw = raw.replace(sep, f"\\u{ord(sep):04x}")
    fence = "`" * (1 + max(map(len, re.findall("`+", raw)), default=0))
    return f"原文（JSON） {fence}{raw}{fence}"


def render(p, rows, phase="", pending=(), *, files=None):
    if pending:
        phase += " · 整体未通过 · " + " · ".join(dict.fromkeys(x.split()[0] for x in pending))
    stats = display_stats(p, rows, files)
    overview = summary(rows, stats)
    head = f"# {p.name}{(' '+phase) if phase else ''}\n\n{overview}\n\n正式逐项独审请查当次受托结果，此页只汇总程序对照。\n\n"
    table = ["| 功能 | 方式 | 开发 | 程序对照 |","| --- | --- | --- | --- |"]
    cards, human, todo = [], [], ["- " + item for item in pending]
    for key, r in sorted(rows.items()):
        name = key + " " + r["名称"].replace("|","｜").replace("\n"," ")
        table.append(f'| {name} | {r["方式"]} | {r["开发"]} | {r["验收"]} |')
        if r["人工"].strip():
            human.append(f'- {name} · {r["人工"]}')
        if r["验收"] != "通过":
            todo.append(f'- {name} · {r["开发"]} · {r["验收"]}')
        cards.append("## " + name + "\n\n" + "\n".join(f'- **{"程序对照" if f == "验收" else f}** {card_text(f, r[f])}' for f in FIELDS[1:]))
    write(p/STATUS, head+"[接手说明](AI接手说明.md) · [功能卡](../03%20功能开发/功能卡.md)\n\n"+"\n".join(table)+"\n", True)
    write(p/"03 功能开发/功能卡.md", head+"\n\n".join(cards)+"\n", True)
    for name, lines in [("待办事项",todo),("人工介入事项",human)]:
        write(p/f"00 项目管理/{name}.md", f"# {name}\n\n"+"\n".join(lines or ["暂无"])+"\n", True)
    for file, body in views(rows, stats).items():
        write(p/file, body, True)
    index = Path(BOARD)
    safe(index)
    prefix = f"- [{p.name}](../"
    previous = index.read_text(encoding="utf8").splitlines() if index.exists() else []
    entries = [line for line in previous if not line.startswith(prefix)]
    entries.append(f"{prefix}{quote((p/STATUS).as_posix())}) · {phase} {overview}")
    board = ["# Project Replicate · 当前分支", "", "[操作说明](../.agents/skills/rae-app-build/references/tools.md)", ""]
    write(index, "\n".join((entries if previous else board+entries))+"\n", True)


def run(action, name):
    if action == "next":
        ids = [int(m[1]) for x in Path(BASE).glob("*") if (m := re.match(r"^P(\d+)\b", x.name))]
        print(f"P{max(ids, default=0)+1:03d}")
        return
    if not name:
        raise ValueError("请指定项目名")
    p = folder(name)
    if action == "init" and re.fullmatch(r"P[0-9]+", name.split()[0]):
        for other in p.parent.glob("P*"):
            if other != p and other.name.split()[0] == name.split()[0]:
                raise ValueError(f"项目编号已使用 {other.name}")
    if action == "init":
        check_new_name(name)
        for file, sections in DOCS.items():
            write(p/file, f"# {name} · {Path(file).stem}\n"+"".join(f"\n## {s}\n\n待填写\n" for s in sections))
        write(p/DATA, "{}\n")
    rows = read(p/DATA)
    if action == "trend":
        # Read immutable committed snapshots, never change the checkout.
        output = subprocess.check_output(["git", "log", "-2", "--format=%H", "--", str(p/DATA)], text=True)
        history = []
        for sha in output.splitlines():
            snapshot = subprocess.check_output(["git", "show", f"{sha}:{(p/DATA).as_posix()}"])
            history.append(parse(snapshot.decode("utf8")))
        if history and history[0] != rows:
            history.insert(0, rows)
        if len(history) < 2:
            print("暂无可比基线")
        else:
            print(trend(history[1], history[0]))
        return
    if (p/"00 项目管理/执行/目标.json").exists():
        import stage,verified
        files=stage.snapshot(p)
        result=verified.verdict(files)
        if action=="check":
            stage.require(verified.complete(result),"尚未完整验收")
        else:
            verified.validate(files)
            render(p,parse(files[DATA]),"· 阶段 "+str(result["有效阶段"])+"/7",verified.outstanding(result), files=files)
        import intake
        print(intake.display(files, result))
        return
    if action == "check":
        issues = [] if rows else ["尚无功能"]
        for file, sections in DOCS.items():
            safe(p/file)
            parts = re.split(r"^## (.+)$", (p/file).read_text(encoding="utf8"), flags=re.M)
            values = dict(zip(parts[1::2], parts[2::2]))
            for s in sections:
                v = values.get(s,"").strip()
                if not v or "待填写" in v:
                    issues.append(f"{file} · {s}")
        if issues:
            raise ValueError("\n".join(issues))
    else:
        render(p, rows)
    print(summary(rows), "· 不替代业务验收")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["trend","next","init","refresh","check"])
    parser.add_argument("name", nargs="?")
    args = parser.parse_args()
    try:
        run(args.action, args.name)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(str(exc))
