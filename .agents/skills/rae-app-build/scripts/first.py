"""Private evidence ledger and offline comparison of approved HTML snapshots."""

import hashlib
import json
import os
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit

TASKS = [
    "授权与暂停核对|主控|许可范围、版本及排除页|账户或范围变化",
    "原版覆盖|分析AI|页面图、功能编号、真实样本与失败路径|原版或样本变化",
    "选型|主控|免费开源候选、许可、依赖锁和取舍|栈或许可变化",
    "技术验证|开发AI|干净安装、关键链路与性能预算|运行环境变化",
    "复用与主动修复|开发AI|模块版本、复现、修复前后回归|代码或模块变化",
    "业务验收|验收AI|同样本功能、截图、性能及异常复测|基线或实现变化",
    "交付|交付AI|原生包、迁移、备份恢复和回退实录|系统或数据结构变化",
    "换机换AI|接手AI|另一个环境独立恢复与输出对照|接手端或方法变化",
    "复盘|主控|首次验收、人工、返工和周期原始记录|统计范围变化",
    "下个项目采用|主控|经验采用前后对比及撤回决定|证据失效或效果倒退",
]


def ledger(home, completed=0, init=False):
    rows = []
    for i, task in enumerate(TASKS, 1):
        title, owner, proof, retry = task.split("|")
        phase = min(i, 7)
        record = dict(
            阶段=phase,
            任务=title,
            负责人=owner,
            证据要求=proof,
            复测条件=retry,
            证据="",
            sha256="",
            状态="未验证",
        )
        path = home / f"{i}.json"
        if init and not path.exists():
            home.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf8") as f:
                json.dump(record, f, ensure_ascii=False, indent=2)
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf8"))
            for k in ("证据", "sha256", "负责人", "状态"):
                record[k] = data[k]
            evidence = (home / data["证据"]).resolve()
            if data["状态"] == "已复核":
                if (
                    not evidence.is_relative_to(home.resolve())
                    or not evidence.is_file()
                    or not evidence.stat().st_size
                    or not data["负责人"].strip()
                    or hashlib.sha256(evidence.read_bytes()).hexdigest()
                    != data["sha256"]
                ):
                    record["状态"] = "证据失效，需复测"
        record["当前"] = phase == min(completed + 1, 7)
        rows.append(record)
    return rows


def transfer(home, project, source=None):
    rows = ledger(home)
    key = hashlib.sha256(project.encode()).hexdigest()
    if source is None:
        return {
            "版本": 1,
            "对象": key,
            "进度": [
                2 if r["状态"] == "已复核" else 0 if r["状态"] == "未验证" else 1
                for r in rows
            ],
        }
    codes = source.get("进度")
    if (
        source.get("版本") != 1
        or source.get("对象") != key
        or not isinstance(codes, list)
        or len(codes) != len(rows)
        or any(type(x) != int or x not in (0, 1, 2) for x in codes)
    ):
        raise ValueError("清单版本、对象或进度不符")
    conflicts = []
    home.mkdir(parents=True, exist_ok=True)
    for i, (row, code) in enumerate(zip(rows, codes), 1):
        if not code:
            continue
        path = home / f"{i}.json"
        if path.exists() and (row["状态"] != "未验证" or row["证据"] or row["sha256"]):
            conflicts.append(i)
            continue
        dest = home / f"{i}.incoming.json" if path.exists() else path
        if dest.exists():
            conflicts.append(i)
            continue
        row["状态"] = "原端已复核，待验证" if code == 2 else "原端进行中，待验证"
        with dest.open("x", encoding="utf8") as f:
            json.dump(row, f, ensure_ascii=False, indent=2)
        if dest != path:
            conflicts.append(i)
    return {"保留本地需核对": conflicts, "清单": ledger(home)}


def stats(events):
    from coordination import reusable

    result = {"复用率": None, "首次通过率": None}
    rows = [e for e in events if e.get("确认") is True]
    if rows and all(type(e.get("确认")) is bool for e in events):
        if all(all(k in e for k in ("方式", "验收", "开发", "人工")) for e in rows):
            result["复用率"] = sum(reusable(e) for e in rows) / len(rows)
        tested = [e for e in rows if e.get("已测试") is True]
        if (
            tested
            and all(type(e.get("已测试")) is bool for e in rows)
            and all(type(e.get("首次通过")) is bool for e in tested)
        ):
            result["首次通过率"] = sum(e["首次通过"] for e in tested) / len(tested)
    for key in ("授权", "业务", "技术", "返工"):
        values = [e.get(key) for e in events]
        valid = values and all(
            isinstance(v, list) and all(type(t) in (float, int) and t >= 0 for t in v)
            for v in values
        )
        result[key] = [sum(map(len, values)), sum(map(sum, values))] if valid else None
    result["周期秒"] = (
        max(e["结束"] for e in events) - min(e["开始"] for e in events)
        if events
        and all("开始" in e and "结束" in e and e["结束"] >= e["开始"] for e in events)
        else None
    )
    return result


def crawl(page, root, allowed, out):
    todo = [allowed[0]]
    seen = {}
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        path = (root / name).resolve()
        if (
            not path.is_relative_to(root.resolve())
            or path.suffix != ".html"
            or not path.is_file()
        ):
            seen[name] = {"缺失": True}
            continue
        start = time.perf_counter()
        page.goto("about:blank")
        page.set_content(path.read_text(encoding="utf8"), timeout=5000)
        ms = round((time.perf_counter() - start) * 1000, 2)
        links = []
        for a in page.locator("a[href]").all():
            url = urlsplit(
                urljoin("https://local.invalid/" + name, a.get_attribute("href"))
            )
            target = url.path.lstrip("/") if url.netloc == "local.invalid" else "范围外"
            links.append(target)
            if target in allowed:
                todo.append(target)
        shot = out / (str(allowed.index(name)) + ".png")
        page.screenshot(path=str(shot), timeout=5000)
        seen[name] = dict(
            链接=links,
            功能=[
                x.get_attribute("data-feature")
                for x in page.locator("[data-feature]").all()
            ],
            静态加载毫秒=ms,
            截图=str(shot),
        )
    return seen


def compare(config, out):
    from PIL import Image, ImageChops
    from playwright.sync_api import sync_playwright

    allowed = config["允许"]
    fixes = []
    out.mkdir(parents=True, exist_ok=False)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, channel=os.getenv("RAE_BROWSER", "chrome"))
        page = browser.new_page(
            java_script_enabled=False, viewport={"width": 1280, "height": 800}
        )
        page.route("**/*", lambda route: route.abort())
        maps = {}
        for side in ("原版", "本方"):
            maps[side] = crawl(page, Path(config[side]), allowed, out / side)
        browser.close()
    for i, name in enumerate(allowed):
        a, b = [m.get(name, {}) for m in maps.values()]
        for side, row in zip(maps, (a, b)):
            if "截图" not in row:
                fixes.append([name, side, "未覆盖"])
        if "截图" not in a or "截图" not in b:
            continue
        for key in ("功能", "链接"):
            if a[key] != b[key]:
                fixes.append([name, key, a[key], b[key]])
        diff = ImageChops.difference(
            *(Image.open(x["截图"]).convert("RGB") for x in (a, b))
        )
        if diff.getbbox():
            diff.save(out / f"diff-{i}.png")
            fixes.append([name, "视觉复核", diff.getbbox()])
        if b["静态加载毫秒"] > config["预算毫秒"]:
            fixes.append([name, "复测加载"])
    return dict(地图=maps, 待修复或复核=fixes)


def plan(config):
    needs = set(config["需求"])
    return sorted(
        [
            dict(
                名称=c["名称"],
                依据=c["依据"],
                许可=c["许可"],
                缺口=sorted(needs - set(c["覆盖"])),
            )
            for c in config["方案"]
            if c.get("免费") is True
            and c.get("开源") is True
            and c.get("许可")
            and c.get("依据")
        ],
        key=lambda x: len(x["缺口"]),
    )


if __name__ == "__main__":
    import sys

    mode, source, *rest = sys.argv[1:]
    data = json.loads(Path(source).read_text(encoding="utf8"))
    result = (
        compare(data, Path(rest[0]))
        if mode == "compare"
        else {"stats": stats, "plan": plan}[mode](data)
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
