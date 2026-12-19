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
        ROOT / "issue_workflow.py",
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


def grok_diagnostics(info):
    def here(path, expected):
        return (
            bool(path)
            and Path(path).is_absolute()
            and expected.exists()
            and expected.resolve().is_relative_to(ROOT)
            and Path(path).exists()
            and Path(path).samefile(expected)
        )

    trusted = info.get("projectTrusted") is True
    correct = all(here(info.get(k), ROOT) for k in ("cwd", "projectRoot"))
    instructions = any(
        row.get("scope") == "project"
        and row.get("fileType") == "agents_md"
        and here(row.get("path"), ROOT / "AGENTS.md")
        for row in info.get("projectInstructions", [])
    )
    names = {
        "rae-app-build",
        "rae-app-teardown",
        "rae-business-analysis",
        "rae-project-discovery",
        "rae-project-orchestrator",
    }
    found = set()
    for skill in info.get("skills", []):
        source = skill.get("source") or {}
        name = skill.get("name")
        if (
            name in names
            and source.get("type") == "project"
            and here(source.get("path"), ROOT / ".agents/skills" / name / "SKILL.md")
        ):
            found.add(name)
    ready = trusted and correct and instructions and found == names
    return dict(
        客户端="Grok Build",
        就绪=ready,
        目录一致=correct,
        原生信任=trusted,
        项目指令=instructions,
        浏览器操作="未验证。必须在当前客户端用指定配置实际操作，已加载技能不等于具有浏览器连接。",
        项目技能=sorted(found),
        缺失=sorted(names - found),
        下一步="在本目录新开会话发目标链接并验证实际调用"
        if ready
        else "核对目录、来源、技能路径和原生信任提示。只有用户同意才在原生界面信任该目录。重跑 setup --client grok。",
    )


def client_report(client):
    if not client:
        return dict(
            就绪=False,
            结论="未验证。Grok Build 使用 setup --client grok。其他客户端另验项目指令、技能和新会话。",
        )
    binary = Path.home() / ".grok/bin" / ("grok.exe" if os.name == "nt" else "grok")
    if not binary.is_file() or binary.resolve().is_relative_to(ROOT):
        return dict(就绪=False, 结论="未找到本机官方 Grok Build，未验证客户端")
    try:
        raw = subprocess.run(
            [str(binary), "inspect", "--json"],
            cwd=ROOT,
            timeout=30,
            capture_output=True,
            check=True,
            stdin=subprocess.DEVNULL,
        )
        return grok_diagnostics(json.loads(raw.stdout))
    except (
        subprocess.SubprocessError,
        OSError,
        ValueError,
        KeyError,
        AttributeError,
        TypeError,
    ):
        return dict(
            就绪=False, 结论="客户端检查失败，核对 Grok Build 版本与 inspect 支持后重试"
        )


def ui_tools():
    # PATH is a hint, never an instruction to run an unreviewed executable.
    candidates = []
    for name in ("cua-driver", "browser-use", "playwright-cli"):
        location = shutil.which(name)
        if location and not Path(location).resolve().is_relative_to(ROOT):
            candidates.append(name)
    return dict(
        候选=candidates,
        实操="未验证。查当前宿主原生浏览器和 Computer Use。只在用户允许的个人资料和测试页验证输入、提交与读回。",
        限制="命令可见不代表有权限。核对来源、窗口归属和工具回执，保留原生拒绝，不复制会话或改用其他个人资料。",
    )


def environment():
    def git(*args):
        if not shutil.which("git"):
            return ""
        result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True)
        return result.stdout.decode(errors="replace").strip() if not result.returncode else ""

    local = git("rev-parse", "--show-toplevel")
    here = bool(local) and Path(local).resolve() == ROOT
    official = here and git("remote", "get-url", "origin") == "https://github.com/Qianyun17/Project-Replicate.git"
    return dict(Python=sys.version.split()[0], Git=git("--version"),
                提交=git("rev-parse", "HEAD") if here else "",
                来源="官方地址，远端提交另核" if official else "待核",
                宿主自动加载="待新会话实测")


def record_install(snapshot, browser, passed, count, skipped, failed, client=None):
    project.safe(INSTALL)
    previous = json.loads(INSTALL.read_bytes()) if INSTALL.exists() else {}
    previous = previous.get("上次浏览器记录", previous)
    report = {"结论": "未验证"}
    if previous.get("快照") == snapshot:
        report = previous.get("浏览器", report)
    if browser:
        status = "失败" if not passed else "通过"
        if failed and not BROWSER_TESTS.intersection(failed):
            status = "未验证"
        report = {"通道": browser, "结论": status, "时间": time.time_ns()}
    data = dict(
        版本="6.3.0",
        状态="方法自检通过" if passed else "自检失败",
        环境=environment(),
        快照=snapshot,
        方法=snapshot if passed else None,
        本机自检通过=count,
        跳过=skipped,
        失败=failed,
        浏览器=report,
        界面工具=ui_tools(),
        能力核对=dict(必需="当前目录读写、Git、Python 和方法加载见自检结果",
                      交互产品="仅在获准的 Chrome 个人资料与测试窗口实操，先核身份再输入合成数据并读回",
                      按需="GitHub、Notion、模型与登录按任务单独核权，未核实不计通过，继续独立项"),
        客户端检查=client_report(client),
        新会话="待实际触发验证",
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


def setup(client=None):
    project.safe(INSTALL)
    previous = json.loads(INSTALL.read_bytes()) if INSTALL.exists() else {}
    pending = {"版本": "6.3.0", "方法": None, "状态": "自检未完成"}
    previous = previous.get("上次浏览器记录", previous)
    if previous.get("快照") and previous.get("浏览器"):
        pending["上次浏览器记录"] = {"快照": previous["快照"], "浏览器": previous["浏览器"]}
    write(INSTALL, pending)
    try:
        return run_setup(client)
    except Exception as error:
        # Retain detailed test failures if the suite already wrote its report.
        if json.loads(INSTALL.read_bytes()) == pending:
            failed = {**pending, "状态": "自检失败", "原因": str(error)}
            write(INSTALL, failed)
            write(INSTALL.parent / "rae-history" / (str(time.time_ns()) + ".json"), failed)
        raise


def run_setup(client):
    s.require(sys.version_info >= (3, 11),
              "需要 Python 3.11+ 运行自检。打开 https://www.python.org/downloads/ "
              "选择本机系统安装。重开 Codex，在原文件夹发送「继续安装」，由 AI 复查版本和自检。")
    s.require(shutil.which("git"),
              "需要 Git 核对仓库来源和版本。请打开 https://git-scm.com/downloads "
              "选择本机系统并按官方说明安装，无需开通仓库写权限。重开 Codex，在原文件夹发送「继续安装」，"
              "由 AI 复查 Git 和仓库来源，再运行自检。")
    with tempfile.TemporaryFile(dir=ROOT) as probe:
        probe.write(b"rae")
        probe.seek(0)
        s.require(probe.read() == b"rae", "目录读写失败")
    snapshot = installation()
    release(snapshot)
    import issue_workflow
    issue_workflow.setup(ROOT)
    for mode in ["product", "both", "build"]:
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
            ["rae-project-orchestrator", "rae-app-build"] if mode == "build" else
            ["rae-project-discovery", "rae-business-analysis"] if mode == "both" else []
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
    data = record_install(snapshot, browser, passed, count, skipped, failed, client)
    s.require(passed, "自检未通过，请查看 .local/rae-setup.json，修复后重试")
    return data


def start(p, url, request):
    u = urlsplit(url)
    if u.hostname in ("github.com", "www.github.com"):
        repo = u.path.strip("/").casefold().split("/")[:2]
        s.require(repo not in (["qianyun17", "project-replicate"], ["qianyun17", "project-replicate.git"]),
                  "这是方法安装链接，请按 README 配置，不创建复刻项目")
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
    target = dict(版本=6, 恢复核验=3, 补证锁=1, 逐触发=1, 逐操作=1, 逐例依据=1, 界面核验=1, 范围核验=1, 逐项核验=1, 顺序核验=1,
                  名称=p.name, 链接=url, 请求=request or "复刻 " + url)
    v.target({v.TARGET: dump(target)})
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
    write(p / v.TARGET, target)
    for name in (s.CODE, "05 测试与验收", "02 技术设计", "01 产品需求"):
        (p / name).mkdir(exist_ok=True)


def control_read(path, files, skip=False):
    with tempfile.TemporaryDirectory(prefix="rae-control-") as tmp:
        base = Path(tmp)
        for name, body in files.items():
            dest = base / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(s.raw(body))
        try:
            negative = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", path],
                cwd=base, capture_output=True, timeout=30, stdin=subprocess.DEVNULL,
                env=dict(os.environ, RAE_SKIP_RECOVERY="1" if skip else "0"),
            )
            got = json.loads(negative.stdout, object_pairs_hook=project.unique)
            return negative.returncode, got if isinstance(got, dict) else {}
        except subprocess.TimeoutExpired:
            return None, {}
        except (UnicodeError, ValueError):
            return negative.returncode, {}


def negative_control(path, wanted, files):
    code, got = control_read(path, files)
    if code is None:
        return "对照运行超时"
    surviving = [k for k, result in wanted.items() if got.get(k) == result]
    if surviving:
        return "仍通过，检查是否真正运行本方产品 " + ", ".join(surviving)
    return "不能通过"


def checks(p, f, n, prior, repair):
    stamp = v.material(f, n, prior)
    path = v.SCRIPTS[n]
    runs = v.read(f, v.history(n)) if v.history(n) in f else []
    if runs and not runs[-1]["通过"]:
        s.filled(repair, "请用 --fix 说明上次失败的原因、修改和重测")
        s.require(repair.strip() != "填写实际原因、修改和复测范围", "请替换 --fix 示例")
    dependencies = v.probe_files(f) if n == 4 else {}
    source = {k: body for k, body in f.items() if k.startswith(s.CODE) and not k.endswith("README.md")}
    basis = s.digest([f[path], dependencies, source if n >= 5 else sorted(s.sources(f)),
                      v.environment(f, n).get("原生记录摘要")])
    if runs and not runs[-1]["通过"]:
        s.require(runs[-1].get("执行依据") != basis,
                  "执行依据未变，先修复实现或测试脚本，保留原样本再 run --fix")
    samples = v.check_samples(f, n, runs)
    first_probe = n == 4 and not any(r["通过"] is True for r in runs)
    if first_probe and s.sources(f):
        early = sorted(s.sources(f))
        reason = "隔离探针通过之前已有正式源码。保留原件，将本轮过早写入的实现移至本项目 02 技术设计/原型，复核后独立验证，使用 run --fix 重试。"
        record = dict(
            版本=stamp,
            执行依据=basis,
            退出码=None,
            日志摘要=s.digest([reason, early]),
            实得=None,
            通过=False,
            撤除成品="未运行",
            时间=time.time_ns(),
            修复=repair,
            复测自=s.digest(runs[-1]) if runs else "",
            过早源码=early,
            原因=reason,
        )
        write(p / v.history(n), runs + [record])
        print(reason, file=sys.stderr)
        return False
    wanted = v.expected(f, n)
    control = "不适用"
    with tempfile.TemporaryDirectory(prefix="rae-verify-") as tmp:
        base = Path(tmp)
        for name, body in f.items():
            if name == path or name in dependencies or (n >= 5 and name in source):
                dst = base / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(s.raw(body))
        # No expected results, private data, previous state or shell command from a card.
        try:
            r = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", path],
                cwd=base,
                capture_output=True,
                timeout=180,
                env=dict(os.environ, RAE_SKIP_RECOVERY="0") if n == 5 else None,
                stdin=subprocess.DEVNULL,
            )
            code, stdout, stderr = r.returncode, r.stdout, r.stderr
        except subprocess.TimeoutExpired as e:
            code, stdout, stderr = 124, e.stdout or b"", e.stderr or b""
    entry_control = "不适用"
    entry = v.interface_entry(f, n)
    if n >= 5 and code == 0:
        control = negative_control(path, wanted, {path: f[path]})
        if entry:
            reduced = {
                k: val for k, val in f.items()
                if k == path or (k.startswith(s.CODE) and k != entry and not k.endswith("README.md"))
            }
            entry_control = negative_control(path, wanted, reduced)
            if entry_control != "不能通过":
                print("撤除界面入口", entry_control, "须验证真实交付入口，不可只运行另一套实现。", file=sys.stderr)
    contrast = None
    if n == 5 and code == 0 and v.target(f).get("恢复核验") and any("异常恢复" in row for row in wanted.values()):
        rc, actual = control_read(path, {path: f[path], **source}, skip=True)
        contrast = dict(退出码=rc, 实得=actual)
    current = s.snapshot(p)
    s.require(
        not s.held(current)
        and (not first_probe or not s.sources(current))
        and v.judge(current, n - 1)[0] == v.judge(f, n - 1)[0]
        and current.get(v.history(n)) == f.get(v.history(n))
        and v.material(current, n, prior) == stamp,
        "运行时内容改变，丢弃陈旧结果后复核",
    )
    try:
        got = json.loads(stdout, object_pairs_hook=project.unique)
    except (UnicodeError, ValueError):
        got = None
    ok = (
        code == 0 and got == wanted
        and (n == 4 or control == "不能通过")
        and (not entry or entry_control == "不能通过")
    )
    record = dict(
        版本=stamp,
        执行依据=basis,
        样本锁=samples,
        退出码=code,
        日志摘要=hashlib.sha256(stdout + b"\x00" + stderr).hexdigest(),
        实得=got if isinstance(got, dict) else None,
        通过=ok,
        撤除成品=control,
        时间=time.time_ns(),
        修复=repair,
        复测自=s.digest(runs[-1]) if runs else "",
    )
    if contrast is not None:
        record["省略恢复"] = contrast
    if entry:
        record["撤除界面入口"] = entry_control
    if n == 4:
        record["过早源码"] = []
    write(p / v.history(n), runs + [record])
    if not ok:
        print(f"第 {n} 阶段未通过。修复 {path} 或实现后必须单独 run --fix 全量复测，其他命令成功不能替代。", file=sys.stderr)
        print(control, file=sys.stderr)
        print("先修复再运行同一测试，禁止修改期望以迎合实现。", file=sys.stderr)
        if code or not isinstance(got, dict):
            print("检查驱动退出码和 JSON 格式。为保护隐私，不回显原始输出。", file=sys.stderr)
    return ok


def render(p, f, records):
    n = len(records)
    write(p / s.STATE, dict(版本=6, 完成=records))
    report = v.evidence(f, n)
    rows = v.feature_rows(f, n, report)
    pending = v.outstanding(report)
    if n >= 6:
        runs = [v.read(f, v.history(i))[-1] for i in (5, 6)]
        lines = [
            "# 复验摘要",
            "## 样本和环境",
            "独立临时副本，运行记录见 " + v.BASE,
            "## 逐功能预期与实得",
            json.dumps([r["实得"] for r in runs], ensure_ascii=False),
            "## 原版对照范围",
            "\n".join(pending) or "按记录逐项完成",
            "## 异常与重测",
            json.dumps(report["异常恢复核对"], ensure_ascii=False) if "异常恢复核对" in report
            else "按功能检查异常恢复，历次回执见 5-runs 和 6-runs",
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
                actual = runs[1]["实得"][k] if new else runs[0]["实得"][k].get(kind)
                if (new or kind == "正常") and v.triggers(f):
                    actual = actual[sample["触发"]]
                if kind == "异常恢复" and "异常恢复核对" in report:
                    if k in report["异常恢复核对"]["待核"]:
                        groups[k][kind] = {"待核": report["异常恢复核对"]["待核"][k]}
                        continue
                    if v.target(f)["恢复核验"] == 3:
                        actual = actual["恢复后"][sample["观察对象"]]
                    else:
                        actual = actual["实得" if v.target(f)["恢复核验"] == 2 else "恢复后"]
                groups[k][kind] = dict(
                    输入=sample["输入"],
                    预期=sample["预期"],
                    实得=actual,
                    摘要=stamps[k],
                    证据=s.TEST,
                    证据摘要=s.digest(body),
                )
        write(p / audit.CASES, groups)
    write(p / s.DATA, rows)
    project.render(p, rows, f"· 阶段 {n}/7", pending)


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
            write(p / v.review(n), v.approval(f, n, stamp))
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
    if n <= 4 and v.target(f).get("顺序核验"):
        ans["顺序要求"] = (
            "前三阶段只做核实、拆解与设计，不写任何产品实现，含项目外、临时文件、脚本内嵌代码。第3阶段通过后，只在 02 技术设计 内独立验证核心风险。第4阶段通过后才开始正式实现。"
        )
        prior = v.read(f, v.history(4)) if v.history(4) in f else []
        if not any(item.get("通过") is True for item in prior) and s.sources(f):
            ans["提前出现的源码"] = sorted(s.sources(f))
            ans["顺序要求"] = (
                "将本轮过早写入的源码保留为 02 技术设计/原型，单独验证技术风险。不要删除已有工作或失败回执。"
            )
    if n == 1 or (n in (2, 5, 6) and v.kind(f) in v.VISUAL):
        ans["界面工具"] = ui_tools()
    if n in v.SCRIPTS:
        ans["输出格式"] = {
            4: "按 P0 编号输出实得字符串对象，探针依赖放 02 技术设计/探针依赖/",
            5: "每个 F 编号对应正常、异常恢复、保存重开三个实得字符串",
            6: "每个 F 编号对应新样本实得字符串，界面操作记录另存",
            7: "重开字段对应实得字符串",
        }[n] + "。标准输出仅一个 UTF-8 JSON 对象，只用脱敏数据。"
    if n == 5 and v.target(f).get("恢复核验") == 1:
        ans["输出格式"] = ("每个 F 编号下正常、保存重开为实得字符串。异常恢复为对象，键为前置、触发后、恢复后，"
                           "同一实例同一读数口径，实际触发并重做该入口操作。待核项仅省略异常恢复键。"
                           "必须支持环境变量 RAE_SKIP_RECOVERY=1 时仅跳过恢复动作，仍照常独立读回全部字段。其他值正常运行。不能把 0 当真。标准输出仅一个 JSON 对象，禁抄预期或复用正常读数。")
    if n == 5 and v.target(f).get("恢复核验") == 3:
        normal = "正常单键对象和保存重开字符串" if v.triggers(f) else "正常、保存重开字符串"
        ans["输出格式"] = (f"每个 F 编号输出{normal}。待核项省略异常恢复键。其余异常恢复为对象，"
                         "前置、触发后、恢复后三键的值各为单键对象，键用锁定的观察对象名，值为实际原始字符串。"
                         "先完成全部准备，再在同一实例按同一函数取三次值，不能混入其他操作、草稿或历史标记。"
                         "事件为恢复步骤处理器实际命中的单项名称数组。RAE_SKIP_RECOVERY=1 只省略恢复动作，"
                         "事件应为空数组，恢复后仍按原函数读取，应与触发后完全相同。只输出一个 JSON 对象。")
    if n == 5 and v.target(f).get("恢复核验") == 2:
        ans["输出格式"] = ("每个 F 编号输出正常和保存重开实得字符串。待核项省略异常恢复键。其余异常恢复输出对象："
                         "前置、触发后、恢复后均填满足或不满足（同一函数读同一对象，对照正常预期）；实得填最后一次原始结果字符串；"
                         "事件为仅恢复步骤实际命中的动作事件名称数组，从处理器或调用观察器取，不得按开关填。"
                         "RAE_SKIP_RECOVERY=1 只省略恢复动作，事件应为空数组，仍按原函数读回。正常执行事件应为单项数组。"
                         "仅输出一个 JSON 对象。旁置测试文件不随驱动复制，驱动须自包含。")
    if n in (1, 2, 3, 5, 6, 7):
        ans["范围边界"] = "按原版与明确用户指令实施。保存重开指重启后核对原版行为，原版重置就验证重置，不加保存按钮。修改或新增须有用户指令。"
    if n == 2:
        ans["查漏要求"] = "深拆依据逐项写可追溯来源，按帮助和下游结果独立倒查，逐功能填写倒查的结果、依据、入口。新增发现返回第1卡，受限项记录恢复条件。"
    if n == 2 and v.kind(f) in v.VISUAL:
        ans["范围要求"] = (
            "逐类填写依据、入口编号数组、受限数组。受限项逐项记录功能、原因、恢复条件。已知入口但结果无据的，受限项加入口编号（字段入口），同范围保留该编号，先做有据项，不得删改已锁样本。对照帮助目录和实操，若漏列入口回第1卡补齐。"
        )
    if n in (5, 6) and v.triggers(f):
        if n == 6:
            ans["输出格式"] = "每个 F 编号对应一个单键对象。只输出一个 JSON 对象。"
        ans["输出格式"] += ("单键对象以该项实际执行的第2卡触发方式为键、读回字符串为值。"
                         "从交付入口独立触发，不混用能得到同一结果的其他路径。核对驱动实际动作，标签不能证明操作。")
    if n in (2, 5, 6) and v.kind(f) == "网页":
        ans["导航要求"] = (
            "第2卡导航核对填依据与相关功能编号数组，没有导航写依据并留空数组。"
            "第6卡导航实操须真实触发入口，对照地址变化、后退和前进，直接改状态不能代替点击。"
            "优先核对本会话指定浏览器连接。出现异常先定位工具与窗口，不可为规避异常删掉原版行为。"
        )
    if n == 5 and v.kind(f) == "网页":
        ans["界面要求"] = (
            "第5至7阶段实测实际交付入口。拿掉页面后仍通过须修复。不可只查页面存在或搜索文字。页面文件填 04 程序源码 下的 HTML 相对路径，动态渲染可用 05 测试与验收/渲染页面.html 脱敏快照。逐功能核对用户入口、控件、事件、调用和实际结果。缺项就补齐。搜索控件文字、只测内部方法、两端都拒绝或只记录待办不能通过业务验收。"
        )
    if n == 6 and v.kind(f) in v.VISUAL:
        ans["界面要求"] = (
            "逐个功能在两端使用同一正常样本，覆盖所有优先级。仅在原版支持时验证导出、撤销和对象隔离。按全流程执行页留存双端操作记录。新样本还要逐项从本方真实界面操作并填写新样本实操，模拟页面不计。按第2卡正常预期的口径记录操作前、操作后、重开结果。不能操作留空，严禁代填实测。继续其他独立验证。"
        )
    if n == 7 and v.kind(f) in v.VISUAL:
        ans["界面要求"] = "在真实交付入口重新打开并操作读回，填写交付重开。脚本或模拟环境结果不算界面实测。"
    if n == 8 and ans["有效阶段"] == 7:
        v.validate(f)
        ans["启动"] = v.read(f, v.card(5))["入口文件"]
    if n == 8 and ans["有效阶段"] < 7:
        ans["操作"] = "核查汇总后用 next 重新生成"
    if n == 8 and not v.complete(ans):
        ok = False
    return guide(f, records, ans, p.name), ok


def guide(f, records, ans, name):
    import shlex

    n = len(records) + 1
    cmd = "python3 -B rae.py "
    target = " " + shlex.quote(name)
    action = "next"
    details = {}
    step = ans["下一步"]
    if n == 2 and v.target(f).get("恢复核验") == 1:
        details["异常核对"] = ("异常恢复填前置（状态读数）、输入（异常触发）、触发后读数，再按第1卡行为、输入、预期填恢复操作、恢复输入、预期。"
                              "同一前置和触发后读数的各项共用填全部相关 F 编号数组，独用填 []。逐项断言恢复结果。"
                              "无依据或读数不能区分，输入、预期、依据等级均填待核，依据写原因，填恢复条件，其他样本继续。")
    if n == 2 and v.target(f).get("恢复核验") == 3:
        details["异常核对"] = ("异常恢复填触发输入、观察对象（含具体读数口径）、判据、动作事件名。全部准备就绪才读前置，"
                            "触发后立刻读第二次，恢复操作、恢复输入、预期沿用第1卡。三次均为同一实例同一对象原始字符串，可相等。"
                            "原版实测另记原版读回数组，依次三项各为以观察对象名为键、原始字符串为值的单键对象，依据写轨迹出处。"
                            "相同触发输入共用填全部相关 F 编号，独用填 []。无可比依据或事件时输入、预期、依据等级填待核，"
                            "依据写原因并填恢复条件，正常和重开继续。脚本对照不能证明业务恢复。"
                            "补证保留原依据，另起一行追加实测出处后再改等级。重新审核并全量回归。")
    if n == 2 and v.target(f).get("恢复核验") == 2:
        details["异常核对"] = ("异常恢复的输入填异常触发，填观察对象、判据（同一对象是否符合第1卡预期）、动作事件（可从真实调用观察到的一个处理事件名）。"
                            "前置、触发后只填满足或不满足。拒绝、取消后可保持满足。恢复操作、恢复输入、预期沿用第1卡。"
                            "输入相同则共用填全部相关 F 编号，独用填 []。缺输入、依据或事件无法观察时，输入、预期、依据等级填待核，"
                            "依据写原因并填恢复条件。其他样本继续。锁定前核对，不用不同措辞或草稿变化代替结果。")
    if n in (1, 2) and v.target(f).get("逐操作"):
        details["操作追溯"] = ("按原版控件、快捷键和事件逐一倒查独立用户结果。同一路径下不同结果分入口，"
                              "同一路径的连续步骤可合并。每项填具体输入和可观察预期，原样对应第2卡正常样本，"
                              "各自验证，不能只验最后状态。受限入口两项填待核，列入范围受限并写恢复条件。")
    if v.target(f).get("逐触发") and n in (1, 2, 5, 6):
        details["触发核对"] = ("有界面时逐项写触发（用户做什么才生效）与触发依据（原版具体出处）。独立可用的方式即使结果相同也分别列入口，"
                             "连续步骤才可合并。不凭习惯猜触发，不限定实现。正常样本、倒查、新样本均填第1卡触发原文。"
                             "真实界面对照和新样本实操的操作也用此原文，未实操留空。")
    if n in (1, 2, 6, 7) and v.target(f).get("逐例依据"):
        details["依据核对"] = ("每项行为及各样本按实际来源填依据等级：实测、源码、文档；记录具体依据。"
                            "第7卡填重开依据和依据等级。无据标待核，保留假设，获准后重核，不凭惯例定预期。")
    if n in (5, 6, 7):
        details["继续执行"] = (f"本步 {v.SCRIPTS[n]}，{ans['输出格式']} "
                             "浏览器受限仍从真实交付入口运行可测逻辑，依次做原样本、新样本、重开和复盘。"
                             "界面实操缺项单列，模拟不能填实操。回读各次回执，未通过不得称完成。")
    if n in v.SCRIPTS:
        runs = v.read(f, v.history(n)) if v.history(n) in f else []
        failed = runs and not runs[-1]["通过"]
        action = "run"
        if failed:
            last = runs[-1]
            details["环境恢复"] = f"重新授权须本人操作，实测后按全流程执行页保存 {v.BASE}{n}-环境.json。"
            details["上次检查"] = {k: last.get(k) for k in ("退出码", "撤除成品", "撤除界面入口")}
            target += ' --fix "填写实际原因、修改和复测范围"'
            try:
                diff = v.differences(v.expected(f, n), last["实得"])
            except (KeyError, TypeError, AttributeError, ValueError):
                pass
            else:
                details["差异"] = diff
                step = ("上次结果对当前预期，缺失 %d，不符 %d，多余 %d。"
                        % tuple(map(len, diff.values()))) + "修复实现或脚本，保留原样本全量回归。继续不受限项。"
            step = (f"第 {n} 阶段未通过，修复 {v.SCRIPTS[n]} 或实现后单独运行下方复核命令。"
                    "保留失败记录和全部样本，普通命令成功不算恢复。" + step)
    elif n == 8 and ans["有效阶段"] == 7:
        action = "status"
        if v.outstanding(ans):
            step = "继续补可核实项，材料更新后用 next 定位回退阶段。仍受限时答复首句照录状态，列出缺口与恢复条件，不能宣称已复刻或完成。"
            action = "next"
    if n >= 3:
        tasks = v.checklist(f, n - 1, ans)
        if "差异" in details:
            for label, fields in details["差异"].items():
                for field in fields:
                    key = field.split("/")[0]
                    if key in tasks:
                        tasks[key]["待办"].insert(0, label + " " + field)
        details["功能清单"] = tasks
    return {"有效阶段": ans["有效阶段"], "状态": ans["状态"], "下一步": step, "复核命令": cmd + action + target,
            "当前检查": ans["下一步"], **details, **{k: val for k, val in ans.items() if k != "下一步"}}


def main():
    os.chdir(ROOT)
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["update-check", "setup", "begin", "status", "next", "run"])
    parser.add_argument("name", nargs="?")
    parser.add_argument("url", nargs="?")
    parser.add_argument("--client", choices=["grok"])
    parser.add_argument("--request")
    parser.add_argument(
        "--grok-events",
        type=Path,
        help="仅 status 使用。独立审阅者提供的本轮本地 stream-json 记录",
    )
    parser.add_argument("--fix", default="")
    a = parser.parse_args()
    s.require(
        a.action == "status" or a.grok_events is None, "只有 status 可以核对外部会话"
    )
    if a.action == "update-check":
        import update_check
        s.require(a.name in ("before", "ready", "trial", "final", "rollback"), "指定更新检查步骤")
        try:
            result = update_check.check(sys.modules[__name__], a.name, a.url)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            raise ValueError(f"更新检查不确定，保留原目录，仅独立验证。{exc}") from exc
        print(dump(result).decode())
        if result["问题"]:
            sys.exit(1)
        return
    if a.action == "setup":
        try:
            with single_writer():
                data = setup(a.client)
        except PermissionError:
            print("无法完成安装。请核对下方被拒绝的操作。若是项目目录读写受限，"
                  "在 Codex 点「打开文件夹」选择原目录，按原生提示仅允许该目录的必要读写，"
                  "用于保存配置和自检记录。若受管理策略限制，请联系管理员。"
                  "恢复后发送「继续安装」，由 AI 重试失败步骤和自检。", file=sys.stderr)
            raise
        print(dump(data).decode())
        if a.client and not data["客户端检查"]["就绪"]:
            sys.exit(2)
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
        if a.action == "status":
            out["会话顺序"] = "未独立核实。阶段回执不能排除项目外提前实现。"
            if a.grok_events is not None:
                import order_check

                try:
                    report = order_check.report(p, s.snapshot(p), a.grok_events)
                except (
                    OSError,
                    ValueError,
                    TypeError,
                    KeyError,
                    AttributeError,
                    StopIteration,
                    OverflowError,
                    RecursionError,
                    RuntimeError,
                ):
                    out["会话顺序"] = "记录不完整或与本次运行不匹配，顺序未验证"
                    out["状态"] = "独立复核未通过"
                    ok = False
                else:
                    out["会话顺序"] = report
                    if report["需复核"]:
                        out["状态"] = "独立复核未通过"
                        out["下一步"] = (
                            "核对原始事件与文件内容。查明提前实现时，本轮严格顺序失败。保留原件，修复体系后另做全新盲测。"
                        )
                        ok = False
    print(dump(out).decode())
    if not ok or (a.action == "status" and not v.complete(out)):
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
