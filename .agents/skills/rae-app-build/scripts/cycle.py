"""Local controller. Only trusted host code supplies capabilities, never a project JSON."""

import ast, hashlib, json, os, re, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
import delivery, continuity
from stage import require
from project import safe


def sha(b):
    return hashlib.sha256(b).hexdigest()


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True).encode()


def save(path, data):
    safe(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    os.replace(f.name, path)
    require(path.read_bytes() == data, "回读失败")


class Controller:
    def __init__(self, home):
        safe(home)
        home.mkdir(parents=True, exist_ok=True)
        safe(home / "cycle.db")
        self.db = sqlite3.connect(home / "cycle.db", isolation_level=None)
        self.db.execute(
            "create table if not exists jobs(id primary key,state,owner,until,attempt,result)"
        )
        self.db.execute(
            "create table if not exists events(kind,id,project,detail,unique(kind,id,project,detail))"
        )

    def event(self, kind, key, project, detail):
        self.db.execute(
            "insert or ignore into events values(?,?,?,?)", (kind, key, project, detail)
        )

    def learn(self, project, log):
        for line in log.splitlines():
            m = re.match(r"\s*[-* ]*(失败|问题|经验|修复|ERROR|FAIL)[:： ]+(.+)", line)
            if m:
                body = " ".join(m[2].split())
                self.event("候选", sha(body.encode()), project, body)
        return self.db.execute(
            "select id,detail from events where kind='候选' and project=?", (project,)
        ).fetchall()

    def adopt(self, root, project):
        active = continuity.catalog(root)
        for key, item in active.items():
            self.event("已加载", key, project, sha(encode(item)))
        return active

    def run(self, key, workers, review, ttl=120, limit=3):
        # A timed out remote call must be reconciled before another worker can claim it.
        db = self.db
        db.execute("insert or ignore into jobs values(?,'ready','',0,0,'')", (key,))
        while True:
            state, owner, end, n, result = db.execute(
                "select state,owner,until,attempt,result from jobs where id=?", (key,)
            ).fetchone()
            if state == "done":
                return json.loads(result)
            if state == "running":
                if end > time.time():
                    return "执行中"
                worker = workers.get(owner)
                if not worker:
                    return "超时，核实原执行端"
                found = worker.recover(key)
                if found is None:
                    return "超时，结果未知"
                self.finish(key, n, found)
                continue
            if n >= limit:
                return "重试上限"
            live = [name for name, w in workers.items() if w.connected()]
            owner = live[n % len(live)] if live else ""
            if not db.execute(
                "update jobs set state='running',owner=?,until=?,attempt=attempt+1 where id=? and state='ready' and attempt=?",
                (owner, time.time() + ttl, key, n),
            ).rowcount:
                continue
            result = workers[owner].execute(key) if owner else review(key)
            self.finish(key, n + 1, result)

    def finish(self, key, n, result):
        require(type(result.get("ok")) is bool, "需要明确回执")
        require(
            self.db.execute(
                "update jobs set state=?,result=? where id=? and attempt=? and state='running'",
                ("done" if result["ok"] else "ready", encode(result), key, n),
            ).rowcount,
            "过期回执",
        )
        self.event("回执", key, str(n), encode(result))
        if not result["ok"]:
            self.learn(key, "失败：" + str(result.get("error", "无详情")))

    def dependencies(self, project, probes, repairs):
        gaps = {}
        for name, probe in probes.items():
            if probe():
                continue
            if name in repairs:
                repairs[name]()
                if probe():
                    continue
            first = self.db.execute(
                "insert or ignore into events values('引导',?,?,'')", (name, project)
            ).rowcount
            gaps[name] = "请在原服务登录或授权后重查" if first else "等待原请求"
        return gaps


def reconcile(base, desired, readers, writers):
    # Each source has its own projection, including version and content.
    require(set(base) == set(desired) == set(readers), "同步范围不一致")
    current = {k: get() for k, get in readers.items()}
    conflicts = {
        k: v
        for k, v in current.items()
        if v != desired[k] and (v != base[k] or k not in writers)
    }
    if conflicts:
        return {"冲突": conflicts}
    for k, v in current.items():
        if v != desired[k]:
            require(readers[k]() == v, "并发修改")
            writers[k](desired[k])
    after = {k: get() for k, get in readers.items()}
    require(after == desired, "同步回读差异")
    return after


def promote(root, key, item, previous, verify_receipt, receipt):
    path = root / continuity.CATALOG
    safe(path)
    raw = path.read_bytes()
    require(sha(raw) == previous and re.fullmatch("I[0-9]{3,}", key), "版本或编号错误")
    rows = json.loads(raw, object_pairs_hook=continuity.unique)
    rows[key] = item

    def get(name):
        safe(root / name)
        return (root / name).read_bytes()

    continuity.validate(encode(rows), get)
    require(
        verify_receipt(receipt, key, previous, sha(encode(item))) is True,
        "缺少对应版本的人类授权",
    )
    require(path.read_bytes() == raw, "改进库已变化")
    save(path, encode(rows) + b"\n")
    return continuity.catalog(root)


def candidates(source):
    tree = ast.parse(source)
    for f in tree.body:
        if (
            isinstance(f, ast.FunctionDef)
            and not f.decorator_list
            and not f.name.startswith("_")
        ):
            yield f.name, ast.get_source_segment(source, f)


def activate(pointer, version, folder, check):
    safe(pointer)
    old = pointer.read_bytes() if pointer.exists() else None
    if old and json.loads(old)["version"] == version:
        require(check(folder) is True, "当前版本损坏")
        return
    require(check(folder) is True, "新版未通过，保留旧版")
    save(
        pointer,
        encode(
            dict(
                version=version,
                path=str(folder),
                previous=json.loads(old) if old else None,
            )
        ),
    )


def rollback(pointer, check):
    safe(pointer)
    prev = json.loads(pointer.read_bytes())["previous"]
    if prev:
        target = Path(prev["path"])
        safe(target)
        require(pointer.parent.resolve() in target.resolve().parents, "版本目录越界")
    require(prev and check(Path(prev["path"])) is True, "旧版不可恢复")
    save(pointer, encode(prev))


def module(home, source, name, license_text, version, tests):
    require(
        license_text
        and license_text.splitlines()[0] in ("MIT", "Apache-2.0", "BSD-3-Clause")
        and len(license_text.splitlines()) > 1,
        "需要许可与归属",
    )
    require(
        re.fullmatch(r"[a-zA-Z]\w*", name) and re.fullmatch(r"\d+\.\d+\.\d+", version),
        "模块或版本无效",
    )
    pointer = home / (name + ".json")
    safe(pointer)
    if pointer.exists():
        old = json.loads(pointer.read_bytes())["version"]
        require(
            old.split(".")[0] == version.split(".")[0]
            and tuple(map(int, old.split("."))) < tuple(map(int, version.split("."))),
            "不兼容或非升级",
        )
    code = dict(candidates(source))[name]
    dest = home / name / version
    safe(dest)
    dest.mkdir(parents=True)
    save(dest / "module.py", code.encode())
    save(dest / "LICENSE", license_text.encode())
    save(dest / "check.py", (code + "\n" + tests).encode())

    def check(p):
        r = subprocess.run(
            [sys.executable, "-I", "check.py"], cwd=p, capture_output=True, timeout=20
        )
        save(p / "result.log", r.stdout + r.stderr)
        return r.returncode == 0

    require(
        tests.strip() and any(isinstance(x, ast.Assert) for x in ast.parse(tests).body),
        "缺断言",
    )
    activate(pointer, version, dest, check)


def release(p, files, config, check):
    pack = delivery.pack(p, files, config)
    h = pack["sha256"]
    archive = delivery.OUT / (h + ".zip")
    folder = delivery.OUT / h
    safe(archive)
    safe(folder)
    if not archive.exists():
        save(archive, Path(pack["包"]).read_bytes())
    delivery.install(archive, h, not folder.exists())
    require(installed(folder), "安装副本已变化，保留数据")
    activate(
        delivery.OUT / (sha(p.name.encode()) + ".json"),
        h,
        folder,
        check,
    )
    return pack


def bundle(p, files, revision, method):
    info = delivery.handoff(p, files, revision, method, "local")
    require(
        re.fullmatch("[0-9a-f]{40}", revision) and re.fullmatch("[0-9a-f]{64}", method),
        "需完整版本摘要",
    )
    rows = json.loads(files[delivery.DATA])
    require(all(re.fullmatch("F[0-9]+", k) for k in rows), "功能编号错误")
    from replicate import guidance

    import verified, audit, intake
    pending = [k for k, v in rows.items() if v.get("验收") != "通过"]
    pending += audit.review_cases(files,rows)[1]
    if verified.is_current(files):
        pending += verified.outstanding(verified.verdict(files))
    else:
        pending.append('旧版未认证，未核对原版与复测')
    return {
        "项目": sha(p.name.encode()),
        "提交": revision,
        "方法": method,
        "进度": info["阶段数"],
        "证据": {k: info[k] for k in ("项目摘要", "功能摘要", "交接摘要")},
        "未解决": pending,
        "复盘问题索引": [
            sha(line.encode())
            for line in files.get(continuity.REPORT, "").splitlines()
            if re.match(r"[-* ]*(失败|问题|ERROR|FAIL)[:： ]", line)
        ],
        "恢复入口": [delivery.HAND, delivery.DATA, continuity.REPORT],
        "阶段证据": [r["摘要"] for r in delivery.progress(files)],
        "下一步": ([intake.CHECK] if verified.is_current(files) and intake.withdrawal(files)
                   else [guidance(files)[1], *pending[:1]]),
        "人工待办": [k for k, v in rows.items() if v.get("人工")],
        "验收证据": {
            k: sha(v["证据"].encode()) for k, v in rows.items() if v.get("证据")
        },
    }


def regression(root):
    runner = "00 工作台/系统配置/selftest.py"
    args = [runner] if (root / runner).is_file() else ["-m", "unittest", "discover", "-s", "tests"]
    r = subprocess.run(
        [sys.executable, "-B", *args],
        cwd=root,
        capture_output=True,
    )
    log = root / ".local" / ("regression-" + str(time.time_ns()) + ".log")
    save(log, r.stdout + r.stderr)
    return {
        "ok": r.returncode == 0 and bool(re.search(rb"Ran [1-9]\d* tests?", r.stderr)),
        "log": str(log),
    }


def upgrade(root, version):
    home = root / ".local"
    db = Controller(home)
    try:
        db.adopt(root, "system")
        env = home / "runtime" / version
        safe(env)
        python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

        def probe():
            return (
                python.exists()
                and subprocess.run(
                    [str(python), "-I", "-c", "import sqlite3,venv,zipfile"],
                    capture_output=True,
                ).returncode
                == 0
            )

        def repair():
            if not env.exists():
                subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-m",
                        "venv",
                        "--copies",
                        "--without-pip",
                        str(env),
                    ],
                    check=True,
                )

        gaps = db.dependencies("system", {"Python": probe}, {"Python": repair})
        require(not gaps, "本地 Python 环境异常，请核对 venv 和已有目录")
        result = regression(root)
        db.learn("system", Path(result["log"]).read_text(errors="replace"))
        if result["ok"]:
            save(home / "tested.json", encode({"method": version, **result}))
        return result
    finally:
        db.db.close()


def inspect_project(db, root, p, files, package, workers=None, repairs=None):
    import checks
    from replicate import guidance

    n, tip = guidance(files)
    lessons = db.adopt(root, p.name)
    issues = db.learn(p.name, files.get(continuity.REPORT, ""))
    env = checks.environment(files)
    probes = {
        name: lambda name=name: checks.environment(files)["工具"][name]
        for name in env["工具"]
    }
    gaps = db.dependencies(p.name, probes, repairs or {})
    # Only read-only inventory work can be automatically reassigned.
    inventory = {}
    for path, body in files.items():
        if not path.startswith(delivery.CODE) or not path.endswith((".py",".js",".ts",".mjs",".tsx",".jsx")):
            continue
        key = sha(encode(["inventory-v2", package, path, body]))

        def local(_, body=body, path=path):
            if not path.endswith(".py"):
                return js_inventory(body)
            try:
                return {
                    "ok": True,
                    "names": [name for name, _ in candidates(body)],
                    "source": "local-ast",
                }
            except SyntaxError as e:
                return {"ok": False, "error": str(e)}

        inventory[path] = db.run(key, workers or {}, local)
    return {
        "环境": checks.environment(files),
        "待处理": {**gaps, **({"验收":package["未解决"]} if package.get("未解决") else {})},
        "已加载": list(lessons),
        "候选": [x[0] for x in issues],
        "函数待审": inventory,
        "下一步": tip,
        "阶段": n,
    }


def effect(db, root, project, key, before, after, evidence):
    active = continuity.catalog(root)
    require(key in active and evidence.strip(), "经验已撤回或缺少证据")
    digest = sha(encode(active[key]))
    require(
        db.db.execute(
            "select 1 from events where kind='已加载' and id=? and project=? and detail=?",
            (key, project, digest),
        ).fetchone(),
        "该项目未加载当前版本",
    )
    record = {"version": digest, "before": before, "after": after, "evidence": evidence}
    db.event("采用反馈", key, project, encode(record))
    return record


def installed(folder):
    from zipfile import ZipFile

    safe(folder)
    archive = folder.parent / (folder.name + ".zip")
    safe(archive)
    if not re.fullmatch("[a-f0-9]{64}", folder.name):
        return False
    if not archive.exists() or sha(archive.read_bytes()) != folder.name:
        return False
    delivery.install(archive, folder.name)
    with ZipFile(archive) as z:
        for name in z.namelist():
            if name == delivery.MANIFEST:
                continue
            target = folder / name
            safe(target)
            if not target.is_file() or target.read_bytes() != z.read(name):
                return False
    return True


def sync_build(
    root, mirrors, base, revision, read_page, write_page, old_section, new_section
):
    """Use already fetched Git objects and a narrowly scoped Notion section."""
    from functools import partial

    require(
        all(re.fullmatch("[0-9a-f]{40}", v) for v in (base, revision)), "需要完整提交号"
    )

    def blob(ref, name):
        return subprocess.check_output(
            ["git", "show", ref + ":.agents/skills/rae-app-build/" + name], cwd=root
        )

    def read(path):
        safe(path)
        return path.read_bytes() if path.exists() else None

    before = {"notion": old_section}
    target = {"notion": new_section}
    readers = {"notion": read_page}
    writers = {"notion": write_page} if write_page else {}
    for name in ["SKILL.md", "scripts/workflow.py", "scripts/cycle.py"]:
        previous = subprocess.check_output(
            ["git", "ls-tree", base, "--", ".agents/skills/rae-app-build/" + name],
            cwd=root,
        )
        old = blob(base, name) if previous else None
        new = blob(revision, name)
        before[name] = target[name] = new
        readers[name] = partial(read, root / ".agents/skills/rae-app-build" / name)
        for mirror in set(m.resolve(strict=True) for m in mirrors):
            path = mirror / name
            before[path] = old
            target[path] = new
            readers[path] = partial(read, path)
            writers[path] = partial(save, path)
    result = reconcile(before, target, readers, writers)
    if "冲突" in result:
        return {"冲突": list(map(str, result["冲突"]))}
    return {"revision": revision, "checked": len(result)}

def js_inventory(source):
    names = re.findall(r"(?m)^export\s+(?:default\s+)?(?:async\s+)?(?:function|class|const)\s+([\w$]+)",source)
    return {"ok":True,"names":names,"source":"js-ts-export-candidates"}
