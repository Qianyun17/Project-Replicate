"""Local, host-driven replication. No remote writes or executable commands from JSON."""

import argparse
import contextlib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl

ROOT = Path(__file__).resolve().parent
S = ROOT / ".agents/skills/rae-app-build/scripts"
sys.path.insert(0, str(S))
import project
import stage as s
import verified as v
import audit
from cycle import save


def dump(x):
    return (
        json.dumps(x, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    ).encode()


def write(p, x):
    project.safe(p)
    save(p, dump(x))


def installation():
    paths = [
        ROOT / "rae.py",
        ROOT / "start.py",
        ROOT / "AGENTS.md",
        ROOT / ".github/copilot-instructions.md",
        ROOT / ".vscode/tasks.json",
        *ROOT.glob("01 */*.md"),
        *ROOT.glob("03 */*.json"),
        *ROOT.glob("03 */项目模板/*.json"),
        *ROOT.glob(".agents/skills/**/*.py"),
        *ROOT.glob(".agents/skills/**/*.md"),
        *ROOT.glob(".agents/skills/**/*.yaml"),
        *ROOT.glob(".cursor/rules/*mdc"),
        *ROOT.glob("03 */Notion/*.md"),
        *[
            ROOT / name
            for name in (
                "README.md",
                "CLAUDE.md",
                "GEMINI.md",
                "Start.ps1",
                "启动.command",
                "03 共用资源/Notion/执行细则.md",
                "02 应用复刻与开发/全流程执行.md",
                "tests/test_verified.py",
            )
        ],
        *ROOT.glob("02 */*.md"),
        *ROOT.glob("tests/test*.py"),
    ]
    return s.digest(
        {
            p.relative_to(ROOT).as_posix(): hashlib.sha256(
                p.read_bytes().replace(b"\r\n", b"\n")
            ).hexdigest()
            for p in paths
        }
    )


def release(snapshot=None):
    expected = (ROOT / "rae-release.sha256").read_text(encoding="ascii").strip()
    actual = snapshot or installation()
    s.require(
        expected == actual,
        "方法文件与发布摘要不一致。核对 Git 改动和缺失文件，保留用户改动，从已核实的分享版本重新配置。",
    )
    return actual


BROWSER_TESTS = {"test_browser_fixture.Browser.test_local", "test_first.First.test_map"}
INSTALL = Path(".local/rae-setup.json")


def record_install(snapshot, browser, passed, count, skipped, failed):
    project.safe(INSTALL)
    previous = json.loads(INSTALL.read_bytes()) if INSTALL.exists() else {}
    report = {"结论": "未验证"}
    if previous.get("快照") == snapshot:
        report = previous.get("浏览器", report)
    if browser:
        status = "失败" if not passed else "通过"
        if failed and not BROWSER_TESTS.intersection(failed):
            status = "未验证"
        report = {"通道": browser, "结论": status, "时间": time.time_ns()}
    data = dict(
        版本="6.0.1",
        快照=snapshot,
        方法=snapshot if passed else None,
        本机自检通过=count,
        跳过=skipped,
        失败=failed,
        浏览器=report,
        范围="只证明本机方法及夹具。浏览器沿用同一快照最近一次专项结果。新会话、真实业务及其他设备分别实测。",
    )
    write(INSTALL, data)
    write(Path(".local/rae-history") / (str(time.time_ns()) + ".json"), data)
    return data


@contextlib.contextmanager
def single_writer():
    # Kernel releases the lock after a crash. Keep one persistent inode.
    lock = Path(".local/rae-writer")
    project.safe(lock)
    lock.parent.mkdir(exist_ok=True)
    with lock.open("a+b") as f:
        try:
            if os.name == "nt":
                import msvcrt

                if f.tell() == 0:
                    f.write(b"0")
                    f.flush()
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("写锁不可用，核实并发工作") from exc
        yield


def setup():
    s.require(sys.version_info >= (3, 11), "需要 Python 3.11+")
    s.require(shutil.which("git"), "需要 Git")
    snapshot = installation()
    project.safe(INSTALL)
    previous = json.loads(INSTALL.read_bytes()) if INSTALL.exists() else {}
    write(INSTALL, {**previous, "方法": None, "状态": "自检未完成"})
    release(snapshot)
    for mode in ["product", "build"]:
        out = subprocess.check_output(
            [
                sys.executable,
                "-B",
                "-X",
                "utf8",
                ".agents/skills/rae-app-teardown/scripts/load.py",
                mode,
            ]
        )
        names = ["rae-app-teardown"] + (
            ["rae-project-orchestrator", "rae-app-build"] if mode == "build" else []
        )
        s.require(
            out.decode().rstrip().endswith("RAE loaded: " + " ".join(names)),
            "加载顺序错误",
        )
        for name in names:
            s.require(
                (ROOT / ".agents/skills" / name / "SKILL.md").read_text(encoding="utf8")
                in out.decode().replace("\r\n", "\n"),
                "技能不完整 " + name,
            )
    import unittest

    suite = unittest.defaultTestLoader.discover("tests")
    result = unittest.TextTestRunner(stream=sys.stderr).run(suite)
    browser = os.environ.get("RAE_BROWSER", "")
    failed = [test.id() for test, _ in result.errors + result.failures]
    skipped = [test.id() for test, _ in result.skipped]
    count = result.testsRun - len(skipped) - len(failed)
    passed = (
        result.wasSuccessful()
        and count > 0
        and snapshot == installation()
        and set(skipped) == (set() if browser else BROWSER_TESTS)
    )
    data = record_install(snapshot, browser, passed, count, skipped, failed)
    s.require(passed, "自检未通过，请查看 .local/rae-setup.json，修复后重试")
    return data


def start(p, url, request):
    u = urlsplit(url)
    s.require(
        u.scheme in ("https", "http", "file")
        and (u.hostname or u.scheme == "file")
        and not u.username
        and not u.password
        and not any(
            key.casefold()
            in {
                "token",
                "access_token",
                "signature",
                "x-amz-signature",
                "api_key",
                "key",
                "password",
                "sig",
            }
            for key, _ in parse_qsl(u.query, keep_blank_values=True)
        ),
        "需可信产品链接，不接受内嵌凭据",
    )
    p.parent.mkdir(exist_ok=True)
    s.require(not p.exists(), "已有同名目录，核对目标后使用 next")
    for other in p.parent.iterdir():
        if other.is_symlink():
            continue
        note = other / v.TARGET
        project.safe(note)
        if other.name.casefold() == p.name.casefold() or (
            note.is_file()
            and json.loads(note.read_text(encoding="utf8"))["链接"] == url
        ):
            raise ValueError("已有项目，请核对 " + other.name)
    p.mkdir()
    write(
        p / v.TARGET, dict(版本=6, 名称=p.name, 链接=url, 请求=request or "复刻 " + url)
    )
    for name in (s.CODE, "05 测试与验收", "02 技术设计", "01 产品需求"):
        (p / name).mkdir(exist_ok=True)


def checks(p, f, n, prior, repair):
    stamp = v.material(f, n, prior)
    path = v.SCRIPTS[n]
    runs = v.read(f, v.history(n)) if v.history(n) in f else []
    if runs and not runs[-1]["通过"]:
        s.filled(repair, "请用 --fix 说明上次失败的原因、修改和重测")
    wanted = v.expected(f, n)
    control = "不适用"
    with tempfile.TemporaryDirectory(prefix="rae-verify-") as tmp:
        base = Path(tmp)
        for name, body in f.items():
            if name == path or (
                n >= 5 and name.startswith(s.CODE) and not name.endswith("README.md")
            ):
                dst = base / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(body.encode())
        # No expected results, private data, previous state or shell command from a card.
        try:
            r = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", path],
                cwd=base,
                capture_output=True,
                timeout=180,
                stdin=subprocess.DEVNULL,
            )
            code, stdout, stderr = r.returncode, r.stdout, r.stderr
        except subprocess.TimeoutExpired as e:
            code, stdout, stderr = 124, e.stdout or b"", e.stderr or b""
    if n >= 5 and code == 0:
        with tempfile.TemporaryDirectory(prefix="rae-control-") as tmp:
            base = Path(tmp)
            dest = base / path
            dest.parent.mkdir(parents=True)
            dest.write_bytes(f[path].encode())
            try:
                negative = subprocess.run(
                    [sys.executable, "-B", "-X", "utf8", path],
                    cwd=base,
                    capture_output=True,
                    timeout=30,
                    stdin=subprocess.DEVNULL,
                )
                control = "不能通过"
                if (
                    negative.returncode == 0
                    and json.loads(negative.stdout, object_pairs_hook=project.unique)
                    == wanted
                ):
                    control = "仍通过，须检查是否真正运行本方产品"
            except subprocess.TimeoutExpired:
                control = "撤除成品后超时"
            except (UnicodeError, ValueError):
                control = "不能通过"
    current = s.snapshot(p)
    s.require(
        not s.held(current)
        and v.judge(current, n - 1)[0] == v.judge(f, n - 1)[0]
        and current.get(v.history(n)) == f.get(v.history(n))
        and v.material(current, n, prior) == stamp,
        "运行时内容改变，丢弃陈旧结果后复核",
    )
    try:
        got = json.loads(stdout, object_pairs_hook=project.unique)
    except (UnicodeError, ValueError):
        got = None
    ok = code == 0 and got == wanted and (n == 4 or control == "不能通过")
    record = dict(
        版本=stamp,
        退出码=code,
        日志摘要=hashlib.sha256(stdout + b"\x00" + stderr).hexdigest(),
        实得=got if isinstance(got, dict) else None,
        通过=ok,
        撤除成品=control,
        时间=time.time_ns(),
        修复=repair,
        复测自=s.digest(runs[-1]) if runs else "",
    )
    write(p / v.history(n), runs + [record])
    if not ok:
        print(control, file=sys.stderr)
        print("先修复再运行同一测试，禁止修改期望以迎合实现。", file=sys.stderr)
        print(
            "实际",
            stdout.decode("utf8", "replace")[-1400:],
            stderr.decode("utf8", "replace")[-1200:],
            file=sys.stderr,
        )
    return ok


def render(p, f, records):
    n = len(records)
    write(p / s.STATE, dict(版本=6, 完成=records))
    rows = v.coverage(v.read(f, v.card(1)), v.read(f, v.card(2))) if n >= 2 else {}
    if n >= 5:
        for row in rows.values():
            row["开发"] = "完成"
    if n >= 6:
        for row in rows.values():
            row.update(验收="通过", 证据=s.TEST)
        runs = [v.read(f, v.history(i))[-1] for i in (5, 6)]
        lines = [
            "# 复验摘要",
            "## 样本和环境",
            "独立临时副本，运行记录见 " + v.BASE,
            "## 逐功能预期与实得",
            json.dumps([r["实得"] for r in runs], ensure_ascii=False),
            "## 原版对照范围",
            "未覆盖 " + str(v.gaps(f)),
            "## 异常与重测",
            "按功能检查异常恢复，历次回执见 5-runs 和 6-runs",
            "## 独立复验及证据路径",
            v.history(6),
        ]
        body = "\n".join(lines) + "\n"
        save(p / s.TEST, body.encode())
        stamps, _ = audit.review_cases({**f, s.TEST: body}, rows)
        groups = {}
        for k, r in rows.items():
            groups[k] = {}
            for kind in (*audit.KINDS, "保存重开"):
                new = kind == "新样本"
                sample = (
                    v.read(f, v.card(6))["新样本"][k]
                    if new
                    else v.read(f, v.card(2))["功能"][k]["样本"][kind]
                )
                groups[k][kind] = dict(
                    输入=sample["输入"],
                    预期=sample["预期"],
                    实得=runs[1]["实得"][k] if new else runs[0]["实得"][k][kind],
                    摘要=stamps[k],
                    证据=s.TEST,
                    证据摘要=s.digest(body),
                )
        write(p / audit.CASES, groups)
    write(p / s.DATA, rows)
    coverage_note = (" · 原版未覆盖 " + str(v.gaps(f))) if n >= 2 and v.gaps(f) else ""
    project.render(p, rows, f"· 阶段 {n}/7" + coverage_note)


def prepare(p, f, records):
    n = len(records) + 1
    if n <= 7 and v.card(n) not in f:
        write(p / v.card(n), v.template(n, f))
    if n == 7:
        for name in v.DOCS:
            if name not in f:
                fields = s.FIELDS if name == s.REPORT else s.DOCS[name]
                project.write(
                    p / name,
                    "# "
                    + p.name
                    + "\n"
                    + "".join("## " + k + "\n待填写\n" for k in fields),
                )


def advance(p, action, fix=""):
    f = s.snapshot(p)
    s.require(not s.held(f), "暂停，保留现场")
    s.require(v.target(f)["名称"] == p.name, "目标目录不匹配")
    records, reason = v.judge(f)
    n = len(records) + 1
    ok = True
    if action == "next" and n <= 3:
        try:
            stamp = v.material(f, n, records[-1]["摘要"] if records else "")
        except (TypeError, ValueError, KeyError, IndexError, AttributeError):
            pass  # judge returns the exact missing requirement below
        else:
            write(p / v.review(n), {"摘要": stamp})
            f = s.snapshot(p)
            records, reason = v.judge(f)
    if action == "run":
        s.require(n in v.SCRIPTS, "当前无需执行，先用 next")
        ok = checks(p, f, n, records[-1]["摘要"], fix)
        f = s.snapshot(p)
        records, reason = v.judge(f)
    if action != "status":
        prepare(p, f, records)
        render(p, f, records)
        f = s.snapshot(p)
    ans = v.verdict(f)
    n = len(records) + 1
    if n <= 7:
        ans["填写"] = v.card(n)
        ans["任务"] = v.STEPS[n - 1]
        ans["操作"] = "补齐当前卡后执行 next，继续下一项"
        if n in v.SCRIPTS:
            ans["脚本"] = v.SCRIPTS[n]
            ans["操作"] = "填写卡并审查脚本后执行 run；失败修复后追加 --fix 说明"
    if n == 8 and ans["有效阶段"] == 7:
        v.validate(f)
        ans["启动"] = v.read(f, v.card(5))["入口文件"]
    if n == 8 and ans["有效阶段"] < 7:
        ans["操作"] = "核查汇总后用 next 重新生成"
    return ans, ok


def main():
    os.chdir(ROOT)
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["setup", "begin", "status", "next", "run"])
    parser.add_argument("name", nargs="?")
    parser.add_argument("url", nargs="?")
    parser.add_argument("--request")
    parser.add_argument("--fix", default="")
    a = parser.parse_args()
    if a.action == "setup":
        with single_writer():
            data = setup()
        print(dump(data).decode())
        return
    s.require(a.name, "缺项目名称")
    p = project.folder(a.name)
    s.require(
        not s.paused(p.name, s.paused_projects(Path(s.BOARD_HOLDS).read_bytes())),
        "暂停中",
    )
    with single_writer():
        install = INSTALL
        project.safe(install)
        s.require(
            install.exists()
            and json.loads(install.read_bytes()).get("方法") == release(),
            "先执行 python3 -B rae.py setup",
        )
        if a.action == "begin":
            s.require(a.url, "缺链接")
            start(p, a.url, a.request)
        out, ok = advance(p, a.action, a.fix)
    print(dump(out).decode())
    if not ok or a.action == "status" and (out["有效阶段"] != 7 or out["原版未覆盖"]):
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        AttributeError,
        subprocess.SubprocessError,
    ) as e:
        raise SystemExit("需处理：" + str(e))
