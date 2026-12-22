"""Local, host-driven replication. No remote writes or executable commands from JSON."""

import argparse
import contextlib
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl

ROOT = Path(__file__).resolve().parents[2]
S = ROOT / ".agents/skills/rae-app-build/scripts"
sys.path.insert(0, str(S))
import project
import project_layout
import stage as s
import verified as v
import audit
import intake
import model_route
import continuity
import reuse
from intake import SHIPPED, unchanged_example, resume_project
import preflight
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
        ROOT / "00 工作台/系统配置/rae.py",
        ROOT / "00 工作台/系统配置/issue_workflow.py",
        ROOT / "00 工作台/系统配置/start.py",
        ROOT / "00 工作台/系统配置/selftest.py",
        ROOT / "AGENTS.md",
        ROOT / ".codex/config.toml",
        ROOT / ".github/copilot-instructions.md",
        ROOT / ".vscode/tasks.json",
        *ROOT.glob("01 */*.md"),
        *ROOT.glob("03 */*.json"),
        *ROOT.glob("03 */项目模板/*.json"),
        *ROOT.glob(".agents/skills/**/*.py"),
        *ROOT.glob(".agents/skills/**/*.md"),
        *ROOT.glob(".agents/skills/**/*.yaml"),
        ROOT / ".agents/skills/rae-app-teardown/scripts/dispatch/contracts.json",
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
                "03 共用资源/通用模块/体系自检/test_verified.py",
            )
        ],
        *ROOT.glob("02 */*.md"),
        *ROOT.glob("03 共用资源/通用模块/体系自检/test*.py"),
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
    expected = (ROOT / "00 工作台/rae-release.sha256").read_text(encoding="ascii").strip()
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
        实操="未验证。默认用 Playwright 驱动独立临时 Chrome Profile 无头实测，禁接个人浏览器和系统剪贴板。",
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


def installation_state():
    project.safe(INSTALL)
    try:
        raw = INSTALL.read_bytes()
    except FileNotFoundError:
        return {}, secrets.token_hex(16)
    invalid = "安装回执格式错误，请保留原件并核对"
    try:
        previous = json.loads(raw, object_pairs_hook=project.unique)
    except (ValueError, RecursionError):
        raise ValueError(invalid) from None
    s.require(isinstance(previous, dict), invalid)
    if "安装代号" not in previous:
        return previous, secrets.token_hex(16)
    generation = previous["安装代号"]
    s.require(isinstance(generation, str) and re.fullmatch("[0-9a-f]{32}", generation), invalid)
    return previous, generation


def record_install(snapshot, browser, passed, count, skipped, failed, client=None, generation=None):
    previous, current = installation_state()
    if generation is not None:
        s.require(previous.get("安装代号") == generation and previous.get("状态") == "自检未完成",
                  "自检期间安装回执已变，请核对原件")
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
        安装代号=current,
        状态="方法自检通过" if passed else "自检失败",
        环境=environment(),
        首用检查=preflight.inspect(ROOT),
        快照=snapshot,
        方法=snapshot if passed else None,
        本机自检通过=count,
        跳过=skipped,
        失败=failed,
        浏览器=report,
        界面工具=ui_tools(),
        能力核对=dict(必需="当前目录读写、Git、Python 和方法加载见自检结果",
                      交互产品="独立临时 Chrome Profile、Headless、Playwright，先核授权再用合成数据读回",
                      按需="GitHub、Notion、模型与登录按任务单独核权，未核实不计通过，继续独立项"),
        客户端检查=client_report(client),
        新会话="待实际触发验证",
        范围="只证明本机方法及夹具。浏览器沿用同一快照最近一次专项结果。新会话、真实业务及其他设备分别实测。",
    )
    write(INSTALL, data)
    write(INSTALL.parent / "rae-history" / (str(time.time_ns()) + ".json"), data)
    return data


@contextlib.contextmanager
def single_writer(readonly=False):
    # Kernel releases the lock after a crash. Keep one persistent inode.
    lock = Path(".local/rae-writer")
    project.safe(lock)
    if readonly:
        s.require(lock.is_file(), "缺少安装锁，先核原工作区与 setup")
    else:
        lock.parent.mkdir(exist_ok=True)
    with lock.open("rb" if readonly else "a+b") as f:
        try:
            if os.name == "nt":
                import ctypes as ct
                import msvcrt
                from ctypes import wintypes as w

                # The CRT read lock is exclusive. Lock byte zero even on an empty file.
                class Overlapped(ct.Structure):
                    _fields_ = [("internal", ct.c_size_t), ("high", ct.c_size_t),
                                ("offset", w.DWORD), ("offset_high", w.DWORD), ("event", w.HANDLE)]

                api = ct.WinDLL("kernel32", use_last_error=True)
                handle = w.HANDLE(msvcrt.get_osfhandle(f.fileno()))
                pos = ct.byref(Overlapped())
                flags = 1 if readonly else 3  # fail immediately, exclusive only for writers
                if not api.LockFileEx(handle, flags, 0, 1, 0, pos):
                    raise ct.WinError(ct.get_last_error())
            else:
                import fcntl

                fcntl.flock(f, (fcntl.LOCK_SH if readonly else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("写锁不可用，核实并发工作") from exc
        try:
            yield
        finally:
            if os.name == "nt" and not api.UnlockFileEx(handle, 0, 1, 0, pos):
                raise ct.WinError(ct.get_last_error())


def setup(client=None):
    previous, generation = installation_state()
    pending = {"版本": "6.3.0", "安装代号": generation, "方法": None, "状态": "自检未完成"}
    previous = previous.get("上次浏览器记录", previous)
    if previous.get("快照") and previous.get("浏览器"):
        pending["上次浏览器记录"] = {"快照": previous["快照"], "浏览器": previous["浏览器"]}
    write(INSTALL, pending)
    try:
        return run_setup(client, generation)
    except Exception as error:
        # Retain detailed test failures if the suite already wrote its report.
        if INSTALL.read_bytes() == dump(pending):
            failed = {**pending, "状态": "自检失败", "原因": str(error)}
            write(INSTALL, failed)
            write(INSTALL.parent / "rae-history" / (str(time.time_ns()) + ".json"), failed)
        raise


def optional_skip(test, reason):
    if test == "test_workflow.Contracts.test_node":
        return not shutil.which("node") and reason == "无需 Node 的主机"
    if test.startswith("test_launch14.LauncherTest.test_windows_cmd_native"):
        return os.name != "nt" and reason == "原生 Windows cmd 在当前系统不可用"
    if test.startswith("test_launch14.LauncherTest.test_python_cli_args"):
        return os.name == "nt" and reason == "POSIX sh 启动器仅在 POSIX 实跑"
    if test in (
        "test_post_assets.PostAssets.test_link_to_other_project_does_not_supply_source",
        "test_tool_flow.ToolFlow.test_rejects_scope_and_does_not_read_symlink_or_invoke_unauthorized_host",
    ):
        return os.name == "nt" and reason == "Windows symlink creation denied (winerror 1314)"
    return (reason == "native symlinks unavailable" or reason.startswith("本机不允许创建测试符号链接:")
            or reason == "本机 Git 将符号链接存为普通文件，无法验证链接对象拒绝")


def run_setup_tests():
    import unittest
    from unittest.mock import patch

    # The launching interpreter's -X flags do not reach the suite's Python subprocesses.
    with patch.dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8"):
        suite = unittest.defaultTestLoader.discover("03 共用资源/通用模块/体系自检")
        with contextlib.redirect_stdout(sys.stderr):
            return unittest.TextTestRunner(stream=sys.stderr).run(suite)


def run_setup(client, generation):
    s.require(preflight.python_ready(),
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
    result = run_setup_tests()
    browser = os.environ.get("RAE_BROWSER", "")
    failed = [test.id() for test, _ in result.errors + result.failures]
    skipped = [test.id() for test, _ in result.skipped]
    count = result.testsRun - len(skipped) - len(failed)
    passed = (
        result.wasSuccessful()
        and count > 0
        and snapshot == installation()
        and {t.id() for t, reason in result.skipped if not optional_skip(t.id(), reason)} == (set() if browser else BROWSER_TESTS)
    )
    data = record_install(snapshot, browser, passed, count, skipped, failed, client, generation)
    s.require(passed, "自检未通过，请查看 .local/rae-setup.json，修复后重试")
    return data


def start(p, url, request, *, layout=False):
    project.check_new_name(p.name)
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
    target = dict(版本=6, 恢复核验=3, 补证锁=1, 逐触发=1, 逐操作=1, 逐例依据=1, 界面核验=1, 范围核验=1, 逐项核验=1, 顺序核验=1, 实现位置核验=1, 清单原文=1,
                  名称=p.name, 链接=url, 请求=request or "复刻 " + url, 请求性质="显式摘要" if request else "缺参生成")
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
            and intake.link_key(json.loads(note.read_text(encoding="utf8"))["链接"]) == intake.link_key(url)
        ):
            raise ValueError("已有项目，请核对 " + other.name)
    p.mkdir()
    write(p / v.TARGET, target)
    if layout:
        readme = "# " + p.name + "\n" + "".join(
            "\n## " + heading + "\n\n待填写\n" for heading in s.DOCS["README.md"]
        )
        project_layout.prepare(p, (), initial_readme=readme, initial=True)
    else:
        for name in (s.CODE, "05 测试与验收", "02 技术设计", "01 产品需求"):
            (p / name).mkdir(exist_ok=True)


def full_run_env(skip=None):
    env = os.environ.copy()
    if skip is not None:
        env["RAE_SKIP_RECOVERY"] = "1" if skip else "0"
    env.pop("RAE_FEATURE", None)
    return env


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
                env=full_run_env(skip),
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


def package_run(driver, body, payload):
    with tempfile.TemporaryDirectory(prefix="rae-delivery-") as tmp:
        base = Path(tmp)
        for name, data in {driver: body, **payload}.items():
            dest = base / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(s.raw(data))
        env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ}
        env.update(HOME=tmp, USERPROFILE=tmp, TMP=tmp, TEMP=tmp, TMPDIR=tmp, PATH=os.defpath)
        try:
            proc = subprocess.run([sys.executable, "-IB", "-X", "utf8", driver],
                                  cwd=base, capture_output=True, stdin=subprocess.DEVNULL,
                                  env=env, timeout=30)
        except subprocess.TimeoutExpired:
            return None, {}, ""
        try:
            data = json.loads(proc.stdout, object_pairs_hook=project.unique)
        except (ValueError, UnicodeError):
            data = {}
        return (proc.returncode, data if isinstance(data, dict) else {},
                hashlib.sha256(proc.stdout + bytes(1) + proc.stderr).hexdigest())


def failure_reference(n, runs):
    """Use the same complete-chain checks as the issue lookup."""
    try:
        rows, _ = intake.failed_attempts({v.history(n): dump(runs).decode()}, n)
        if rows and rows[-1]["轮次"] == len(runs):
            return rows[-1]["标记"]
    except (KeyError, ValueError, TypeError, AttributeError, RecursionError, OverflowError):
        pass
    return f"第 {n} 阶段第 {len(runs)} 轮关联待核，先查原始记录。"


def web_dependencies(paths, features, different):
    """Connected declarations are a lower bound, never permission to edit."""
    import coordination

    owners = {}
    graph = coordination.dependencies(features)
    paths = {k: names | {("依赖", dep) for dep in [k, *graph[k]]} for k, names in paths.items()}
    for key, names in paths.items():
        for name in names:
            owners.setdefault(name, set()).add(key)
    affected = set(different)
    todo = list(different)
    while todo:
        for name in paths[todo.pop()]:
            more = owners.pop(name, set()) - affected
            affected.update(more)
            todo.extend(more)
    shared = {key for group in owners.values() if len(group) > 1 for key in group}
    return sorted(affected - different), sorted(shared), sorted(paths.keys() - affected - shared)


def web_route(files):
    import independent

    if s.held(files) or intake.withdrawal(files):
        return {}

    def same_shape(a, b):
        if type(a) is not type(b):
            return False
        if isinstance(a, dict):
            return a.keys() == b.keys() and all(same_shape(a[k], b[k]) for k in a)
        if isinstance(a, list):
            return len(a) == len(b) and all(same_shape(x, y) for x, y in zip(a, b))
        return True

    try:
        records = v.validate(files)
        s.require(len(records) == 4 and v.kind(files) == "网页" and v.interface_entry(files, 5),
                  "须核当前网页入口和阶段")
        runs = v.read(files, v.history(5))
        last = runs[-1]
        prior = records[-1]["摘要"]
        s.require(v.consecutive_failures(files, 5, prior, runs) > 0
                  and last["版本"] == v.material(files, 5, prior)
                  and last["执行依据"] == execution_basis(files, 5, {}, run_sources(files))
                  and last["样本锁"] == v.sample_lock(files, 5)
                  and last["退出码"] == 0 and last["撤除成品"] == last["撤除界面入口"] == "不能通过",
                  "须核完整末轮")
        wanted, got = v.expected(files, 5), last["实得"]
        s.require(same_shape(wanted, got), "须核完整结果")
        different = {k for k in wanted if got[k] != wanted[k]}
        s.require(different, "未定位到结果差异")
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        return {"待核": "先核阶段链、第五轮次与版本、执行依据、样本锁、双撤除和实得完整性。"}

    matched = sorted(wanted.keys() - different)
    result = dict(本轮相符=matched, 本轮差异=sorted(different),
                  提示="核授权、在办、实际依赖与影响范围后，相符项含共用项均可先做不改源码的独立新样本和界面对照，归集旁证，不必等修复。",
                  范围="仅本轮脚本整行比对。另核原始轨迹、恢复省略对照及真实调用，不能据此独立改动、派单、签收或交付。")
    try:
        task = v.target(files)
        s.require(task.get("实现位置核验") == 1, "旧声明")
        design = v.read(files, v.card(3))["方案"]
        features = v.read(files, v.card(2))["功能"]
        paths = {}
        declared = set()
        for key in wanted:
            names = independent.implementation_paths(task, design[key], key)
            s.require(all(not name.endswith("README.md") and files.get(name, "").strip()
                          for name in names), "依赖不明")
            declared.update(names)
            row = features[key]
            paths[key] = {("文件", name.casefold()) for name in names}
            paths[key].add(("入口", row["入口"]))
            for other in row["样本"]["异常恢复"].get("共用", []):
                paths[key].add(("共用", other))
        linked, shared, separate = web_dependencies(paths, features, different)
        if not run_sources(files).keys() <= declared:
            result["依赖待核"] = matched
            separate = []
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        return dict(result, 依赖待核=matched)
    return dict(result, 关联差异待核=linked, 其他共用待核=shared, 未见关联待实核=separate)


def run_sources(files):
    return {k: body for k, body in files.items() if k.startswith(s.CODE) and not k.endswith("README.md")}


def execution_basis(files, n, dependencies, source):
    return s.digest([files[v.SCRIPTS[n]], dependencies, source if n >= 5 else sorted(s.sources(files)),
                     v.environment(files, n).get("原生记录摘要")])


def checks(p, f, n, prior, repair, *, record_failure=False, download=None, tool_findings=()):
    stamp = v.material(f, n, prior)
    path = v.SCRIPTS[n]
    runs = v.read(f, v.history(n)) if v.history(n) in f else []
    if runs and not runs[-1]["通过"]:
        s.filled(repair, "请用 --fix 说明上次失败的原因、修改和重测")
        s.require(repair.strip() != "填写实际原因、修改和复测范围", "请替换 --fix 示例")
    dependencies = v.probe_files(f) if n == 4 else {}
    source = run_sources(f)
    basis = execution_basis(f, n, dependencies, source)
    entry7, payload = v.delivery(f) if n == 7 else ("", {})
    if entry7:
        basis = s.digest([basis, entry7, payload])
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
    if n == 4:
        from probe_guard import check_probe
        check_probe(s.raw(f[path]))
    wanted = v.expected(f, n)
    control = "不适用"
    if entry7:
        def trial(parts):
            return package_run(path, f[path], parts)

        controls = {}

        def remove(label, parts):
            exit_code, result, digest = trial(parts)
            mismatch = sorted(k for k,t in wanted.items() if result.get(k) != t)
            controls[label] = dict(退出码=exit_code, 日志摘要=digest, 不匹配字段=mismatch)
            if exit_code is None:
                return "对照运行超时"
            return "不能通过" if len(mismatch) == len(wanted) else "仍通过"

        code, got, log = trial(payload)
        code2, again, log2 = trial(payload)
        entry = None
        if code == code2 == 0 and got == again == wanted:
            control = remove("整包", {})
            entry_control = remove("入口", {k:b for k,b in payload.items() if k != entry7})
        else:
            entry_control = "未运行"
    else:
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
                    env=full_run_env(False if n == 5 else None) if n >= 5 else None,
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
    if not entry7:
        try:
            got = json.loads(stdout, object_pairs_hook=project.unique)
        except (UnicodeError, ValueError):
            got = None
        log = hashlib.sha256(stdout + bytes(1) + stderr).hexdigest()
    ok = (
        code == 0 and got == wanted
        and (n == 4 or control == "不能通过")
        and (not (entry or entry7) or entry_control == "不能通过")
        and (download is None or download["符合预期"])
        and all(item["符合预期"] for item in tool_findings)
    )
    record = dict(
        版本=stamp,
        执行依据=basis,
        样本锁=samples,
        退出码=code,
        日志摘要=log,
        实得=got if isinstance(got, dict) else None,
        通过=ok,
        撤除成品=control,
        时间=time.time_ns(),
        修复=repair,
        复测自=s.digest(runs[-1]) if runs else "",
    )
    if entry7:
        record.update(撤除对照=controls, 交付入口=entry7, 撤除交付入口=entry_control,
                      二次重开=dict(退出码=code2, 实得=again), 二次日志摘要=log2)
    if contrast is not None:
        record["省略恢复"] = contrast
    if entry:
        record["撤除界面入口"] = entry_control
    if n == 4:
        record["过早源码"] = []
    if download is not None:
        record["下载工具实测"] = download
    if tool_findings:
        record["逐项工具实测"] = tool_findings
    write(p / v.history(n), runs + [record])
    if not ok:
        print(f"第 {n} 阶段未通过。以本次结果为准，外层成功不能替代。", file=sys.stderr)
        print(failure_reference(n, runs + [record]), file=sys.stderr)
        if intake.withdrawal(f):
            print(intake.CHECK, file=sys.stderr)
            return False
        if record_failure:
            import issue_actions
            try:
                notice = issue_actions.after_run(ROOT, p.name, n, runs, record)
            except Exception:
                # The run receipt is already durable. A lost acknowledgement must not cause a retry.
                notice = "本机问题登记待核，先查历史和索引，不重复写入。"
            if notice:
                print(notice, file=sys.stderr)
        print("先用 \"00 工作台/系统配置/issue_workflow.py\" list --project 查本项目，history 核原号。相符复用，未结进展附证 update。"
              "确实漏记时按失败标记补录，写后 history 回查。", file=sys.stderr)
        print(intake.RETURN_FAILURE, file=sys.stderr)
        print(f"修复 {path} 或实现后必须单独 run --fix 全量复测，其他命令成功不能替代。", file=sys.stderr)
        print(control, file=sys.stderr)
        print("禁止修改期望以迎合实现。登记异常只影响相关项。", file=sys.stderr)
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
        import comparison
        if comparison.NAME not in f and v.card(2) in f:
            project.write(p / comparison.NAME, comparison.template(v.read(f, v.card(2))['功能']))
        if (v.new_layout(f) and (p / comparison.NAME).is_file() and "README.md" in f
                and comparison.LINK not in f["README.md"]):
            (p / "README.md").write_bytes(s.raw(f["README.md"]) + b"\n\n"
                                          + comparison.LINK.encode() + b"\n")
        for name in v.DOCS:
            if name not in f:
                fields = s.FIELDS if name == s.REPORT else s.DOCS[name]
                project.write(
                    p / name,
                    "# "
                    + p.name
                    + ("\n\n" + comparison.LINK + "\n" if name == "README.md" else "")
                    + "\n"
                    + "".join(
                        "## " + k + "\n" + (continuity.report_prompt(k) if name == s.REPORT else "待填写") + "\n"
                        for k in fields
                    ),
                )


def display_runs(files, n):
    if v.history(n) not in files:
        return []
    try:
        runs = v.read(files, v.history(n))
        if isinstance(runs, list) and runs and all(
            isinstance(row, dict) and type(row.get("通过")) is bool for row in runs
        ):
            return runs
    except (ValueError, TypeError):
        pass
    return None


SAMPLE_SELECTION = (
    "逐动作核原委托，保留有效锁和撤回历史。发送、撤回或冲突未明，该项只查原账，不换题、不重派。"
    "首次选样或已撤且获准换锁，prepare 前主控查本单开发、退修和派收记录。已用于开发、退修或已向开发、调试方曝光的输入只算回归，未命中不证明未见，存疑待核。"
    "保留已有预留题中未曝光的输入。独立选题、受托核原版和合法预锁本身不算曝光。主控兼任实现须核是否已用于调试或仍能影响被验代码。"
    "仅缺题时由未参与实现的独审在授权范围内提出能区分两种解释的合法新输入，原生终件逐题留题号、观察点和输入原文或摘要。受托主控核身份、时序、影响及原版依据，用 controller.sample_origins 逐题核来源、版本和已知输入，先固定答案与依据，不给盲执行者答案。"
    "六卡已锁不改，另测未见样本只作旁证。"
)

DISPATCH_GUIDE = (
    "受托主控先核账头、停撤、实际依赖与两角色候命。" + SAMPLE_SELECTION +
    "优先用 controller.run 办 prepare 并回读。"
    "仅双方均未发且获准时取 packet，逐方核实占位、发送并回读原生回合，已发或不明不重发。"
    "收件先核恢复是否解决原任务，冲突退该动作，其余按清单 collect，重开 status 核累计。详见全流程执行「逐项派收」。"
)


def trial_result(trial):
    basis = trial["basis"]
    scope = ("含省略恢复对照，仍须独验。" if "省略恢复" in trial["runs"]
             else "恢复待核，正常与重开可先验，不签恢复。")
    info = dict(功能=basis["feature"], 独占入口=basis["entry"], 本项依赖=list(basis["dependencies"]),
                范围=scope, 下一步="逐样本核本项依赖，齐备时立即携单项预检与独核摘要派收，不等整批第五。"
                + DISPATCH_GUIDE + "缺可信方或条件未齐记原因和接续点，继续无冲突工作。")
    return dict(有效阶段=4, 分项交接=info, 单项预检=trial, 摘要=s.digest(trial),
                范围="仅开发预检。须由受托中控独立核实后预锁，整批仍须全量回归。")


DEPENDENCY_REVIEW = (
    "设计者和独审各自从原样本逐样本反查正常、异常前置/触发/纠正/省略、保存重开和获准新样本的直接与间接调用。"
    "规划说明记依据、例外和待核，不披露盲样。实现位置逐行列文件并集，反查首行被谁调用。"
    "仅按已列路径同名比对，空表不证明独占，另核别名和漏项。命令行独占入口才可按条件预检，共用入口走整批。"
    "规划说明逐项记提前预检或整批的理由。预检成功即核分项派收条件，不等整批。提前预检须第四已过、第五整批未过，"
    "第五卡启动入口真实存在，驱动按 RAE_FEATURE 只返回该项并保留整批模式。"
    "不调序、不占位、不改旧锁。停撤先核，缺可信方不自派自签，条件未齐可按授权走整批。"
    "正式开发后逐样本核实际调用。漏项先退修，重审复验前不沿用受影响结论。"
)


RECOVERY_REVIEW = (
    "正常边界不算异常。退出后另启只证重开，出错后仅能处理下一条只证继续处理。"
    "逐项核原任务如何受阻、同一实例如何纠正并解除原故障、略去纠正有何不同。"
    "不凭退出码、历史诊断或第三次正常输出判恢复。缺证列待核。"
)


WEB_RECOVERY_REVIEW = (
    "共用触发也须逐项核实：原任务如何受阻，同一页面、同一实例内怎样纠正并解除故障，"
    "省略纠正时结果或事件轨迹有何不同。忽略无效输入、正常取消、下一次操作成功或重开本身都不能证明恢复。"
    "三次读数相同或不同均不能单独定性。缺证列待核。"
)


TEMPLATE_DESIGN = "第三卡逐项对照第二卡模板与版本。改选时在方案的选型、取舍和测试位置中注明变更、原因和验证办法，保留原声明。"
TEMPLATE_REVIEW = ("第七卡复盘逐项对照二卡声明、三卡改选与实际组件、版本、实现位置及使用证据。"
                   "按编号列二卡后用户人工增量和依据，中控操作分列。共用须核实后分组，列明编号及例外。"
                   "样本未见调用不推断从未使用。未知写待核，不填零。已锁卡不回填。")


def recovery_review(files, report):
    kind = v.kind(files)
    if kind not in ("命令行", "网页") or v.target(files).get("恢复核验") != 3:
        return
    features = v.read(files, v.card(2))["功能"]
    hint = RECOVERY_REVIEW if kind == "命令行" else WEB_RECOVERY_REVIEW + (
        "登记不等于通过。冲突退回该动作，保留旧锁与原件；误收由受托方核据撤回。"
        "确需改锁，先复核原版，获准后另装同目标同范围重审，不沿用旧签。")
    review = dict(审阅=hint + "设计和独审记依据与异议，未核清不签该动作。",
                  已登记=[], 待核=[])
    for key, feature in features.items():
        pending = feature["样本"]["异常恢复"].get("依据等级", "待核") == "待核"
        review["待核" if pending else "已登记"].append(key)
    report["恢复反查"] = review


def entry_references(task, rows):
    entries, users = {}, {}
    for key, row in rows.items():
        paths = v.implementation_paths(task, row, key)
        entries[key] = paths[0]
        for path in paths:
            users.setdefault(path, []).append(key)
    return {key: [other for other in users[path] if other != key]
            for key, path in entries.items() if len(users[path]) > 1}


def trial_choices(files, references):
    task = v.target(files)
    if v.kind(files) != "命令行" or task.get("恢复核验") != 3 or task.get("实现位置核验") != 1:
        return {}
    choices = {}
    for key, cases in v.development_expected(files).items():
        if key in references:
            choices[key] = "首行共用，走整批"
        else:
            extra = "另做省略恢复" if "异常恢复" in cases else "恢复待核，本次不做省略对照"
            choices[key] = "候选，核实独占且可单撤后测正常（含保存重开）和单撤首行，" + extra
    return choices


def action_report(p, files, out, custody):
    """Enrich the same snapshot after stop handling. Never write or delegate here."""
    import feature_trial
    import issue_actions

    report = intake.handoff(Path.cwd(), p.name, files, out, custody)
    if report.get("停撤待核"):
        return report
    if routes := feature_trial.routes(files, report):
        report["逐项接续"] = routes
    if custody is None:
        report["经验参考"] = reuse.advice(ROOT, files, report["有效阶段"])
    check = report.get("失败登记核对", {})
    if check.get("记录"):
        view = issue_actions.preview(Path.cwd(), p.name, files)
        if view.get("待核"):
            check["登记办理"] = "安装、原件或问题历史待核，先查原号"
        else:
            report["失败登记核对"] = check = view
            check["登记办理"] = "主控先核同单历史和实际差异，退出查询后按标记和现场摘要调用 issue_actions.record，回查原号及修订。"
    stage = report["有效阶段"] + 1
    tool_phase = {1: "research", 2: "research", 3: "research",
                  5: "development", 6: "acceptance", 7: "acceptance"}.get(stage)
    if tool_phase and custody is None:
        report["工具计划"] = {
            "阶段": tool_phase,
            "脚本": ".agents/skills/rae-app-teardown/scripts/tool_flow.py",
            "入口": "仅在当前功能有待判明事实时，按《全流程执行》提交计划。核同版原件后才采用结果或退修。",
        }
    if stage in (2, 3, 4, 5, 6):
        report["执行分派"] = model_route.hint(
            preflight.command_prefix() + '-B -X utf8 "00 工作台/系统配置/rae.py" ')
    if stage in (5, 6) and custody is None:
        report["开发派发"] = "需普通开发或退修时，按本项目和当前阶段由受信宿主调用 dispatch-write；工具计划按事实另选。"
    if stage in v.SCRIPTS and "上次检查" in report:
        rows = [item for item in check.get("记录", []) if item["阶段"] == stage]
        if rows and rows[-1]["轮次"] == len(display_runs(files, stage) or []):
            item = rows[-1]
            report["失败交回"] = dict(阶段=stage, 轮次=item["轮次"], 记录=v.history(stage),
                                  标记=item["标记"], 下一步="先核版本、依赖与样本、目标窗口或进程、实际输入和本次响应。测试未到达或只读到旧结果，保留失败并标待核，不归因产品。执行者附实得、缺口及备选交原中控。先核登记，再由中控审核、调整方法和分派。未明不重派，其他独立事项继续。")
    return report


def advance(p, action, fix="", *, custody=None, status_files=None, record_failure=False, download=None,
            tool_findings=()):
    s.require(status_files is None or action == "status", "仅查回可用已核实快照")
    f = s.snapshot(p) if status_files is None else status_files
    s.require(not s.held(f), "暂停，保留现场")
    s.require(v.target(f)["名称"] == p.name, "目标目录不匹配")
    records, reason = v.judge(f)
    n = len(records) + 1
    ok = True
    if n == 7 and s.STATE in f and len(v.read(f, s.STATE)["完成"]) == 7:
        try:
            six = v.legacy_six(f)
        except (ValueError, KeyError, TypeError, AttributeError, IndexError):
            six = None
        if six is not None:
            if action == "status":
                report = {**v.verdict(f), "下一步": "旧第七回执未绑定交付范围，先 next 仅退回原六阶段"}
                return intake.handoff(Path.cwd(), p.name, f, report, custody), False
            s.require(action == "next", "先 next 保留旧七并退回原六阶段")
            raw = s.raw(f[s.STATE])
            backup = Path(".local/rae-history/交付回退") / (hashlib.sha256(raw).hexdigest() + ".json")
            project.safe(backup)
            backup.parent.mkdir(parents=True, exist_ok=True)
            if not backup.exists():
                with backup.open("xb") as dest:
                    dest.write(raw)
            s.require(backup.read_bytes() == raw and s.snapshot(p) == f, "旧阶段表或原件变化")
            s.transition(f, {**f, s.STATE: dump(six).decode()})
            write(p / s.STATE, six)
            restored = s.snapshot(p)
            s.require(s.transition(f, restored) == 6, "退回后核对失败")
            report = {**v.verdict(restored), "旧阶段表": str(backup), "下一步": "核实交付入口与重开脚本后单独 run"}
            return intake.handoff(Path.cwd(), p.name, restored, report), True
    if action == "next" and n <= 3:
        try:
            stamp = v.material(f, n, records[-1]["摘要"] if records else "")
        except (TypeError, ValueError, KeyError, IndexError, AttributeError):
            pass  # judge returns the exact missing requirement below
        else:
            if n == 2:
                import correction
                conflicts = correction.exit_pairs(f)
                s.require(not conflicts, '、'.join(conflicts) +
                          ' 的非零 process_exit 不能直接登记为同实例恢复。核实是否同一进程，另启不是恢复。'
                          '缺同实例证据将异常恢复输入、预期、依据等级列待核并填依据和恢复条件。')
            write(p / v.review(n), v.approval(f, n, stamp))
            f = s.snapshot(p)
            records, reason = v.judge(f)
    if action == "run":
        s.require(n in v.SCRIPTS, "当前无需执行，先用 next")
        s.require(not v.tool_expectations(f, n) or tool_findings,
                  "有工具验收声明，缺受信 read_tools，当前未核；查原回件后再执行正式 run")
        ok = checks(p, f, n, records[-1]["摘要"], fix, record_failure=record_failure,
                    download=download, tool_findings=tool_findings)
        f = s.snapshot(p)
        records, reason = v.judge(f)
    if action != "status":
        prepare(p, f, records)
        render(p, f, records)
        f = s.snapshot(p)
    ans = v.verdict(f)
    if intake.withdrawal(f):
        return intake.handoff(Path.cwd(), p.name, f, ans, custody), False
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
        prior = display_runs(f, 4)
        if prior is not None and not any(item["通过"] for item in prior) and s.sources(f):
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
    if n in (5, 6, 7) and v.kind(f) == "命令行":
        entry = "交付入口" if n == 7 else "本阶段入口"
        ans["驱动启动"] = (
            f"写驱动前按已核使用说明核对{entry}、参数和工作目录。指定 Python 就用对应解释器，不改用 ./。"
            "临时副本不保证保留执行位。要求直接启动时另核原件权限和实物直启，不自动补权。"
            "先核完整运行的业务读数，再同条件撤除。权限错误本身不能证明功能失效。"
        )
    if n in (2, 5, 6) and v.kind(f) == "网页":
        ans["导航要求"] = (
            "第2卡导航核对填依据与相关功能编号数组，没有导航写依据并留空数组。"
            "第6卡导航实操须真实触发入口，直接改状态不能代替点击。地址变化、后退、前进各栏分别写可比的相对地址和可见结果，同址也核视图。刷新结果与时点另记读回依据。"
            "仅使用已获准的独立临时无头 Chrome。出现异常先定位工具与窗口，不可为规避异常删掉原版行为。"
        )
    if n == 5 and v.kind(f) == "网页":
        ans["界面要求"] = (
            "第5至7阶段实测实际交付入口。拿掉页面后仍通过须修复。不可只查页面存在或搜索文字。页面文件填 04 程序源码 下的 HTML 相对路径，动态渲染可用 05 测试与验收/渲染页面.html 脱敏快照。逐功能核对用户入口、控件、事件、调用和实际结果。缺项就补齐。搜索控件文字、只测内部方法、两端都拒绝或只记录待办不能通过业务验收。"
        )
    if n == 6 and v.kind(f) in v.VISUAL:
        ans["界面要求"] = (
            "逐个功能在两端使用同一正常样本，覆盖所有优先级。仅在原版支持时验证导出、撤销和对象隔离。按全流程执行页留存双端操作记录。新样本还要逐项从本方真实界面操作并填写新样本实操，模拟页面不计。按第2卡正常预期的口径记录操作前、操作后、重开结果。不能操作留空，严禁代填实测。继续其他独立验证。"
        )
    if n == 7:
        ans["交付检查"] = ("采用新布局时在第7卡选择源码或成品。有07成品时，第7卡交付入口填项目相对路径，使用说明独立一行写 交付入口 加空格和同一路径。"
                           "先独立审阅 smoke.py，仅在临时目录运行该入口，禁止引用原工作区。两次重开和撤除对照另核。")
    if n == 7 and v.kind(f) == "命令行":
        ans["交付检查"] += ("随附即跑示例按 README 和 06 各自位置逐条核对。用 guide_examples.compare 对照已审命令、目录、"
                           "参数、输入实物及独立实测双流原字节和退出码，保留空行。不从说明自动执行，安装或自备输入另核。")
    if n == 7 and v.kind(f) in v.VISUAL:
        ans["界面要求"] = "在真实交付入口重新打开并操作读回，填写交付重开。脚本或模拟环境结果不算界面实测。"
    if n == 8 and ans["有效阶段"] == 7:
        v.validate(f)
        ans["启动"] = v.release_entry(f)
    if n == 8 and ans["有效阶段"] < 7:
        ans["操作"] = "核查汇总后用 next 重新生成"
    if n == 8 and not v.complete(ans):
        ok = False
    if action == "status":
        ans["模板统计"] = v.template_stats(f, ans)
    if n == 5 and v.kind(f) == "命令行" and v.target(f).get("实现位置核验") == 1:
        ans["分项独验"] = ("已完成可独立撤除的功能时，先按全流程执行「逐项派收」核驱动和原委托，"
                         "单独 run 项目 --feature 功能编号。符合条件立即分项派收，不代替第五至七阶段全量回归。" + DISPATCH_GUIDE)
    if n in (3, 5) and v.target(f).get("实现位置核验") == 1:
        ans["依赖反查"] = DEPENDENCY_REVIEW
    if n == 3:
        ans["模板复核"] = TEMPLATE_DESIGN
    out = guide(f, records, ans, p.name, advancing=action in ("run", "next"))
    if (action == "status" and custody is None and n in (1, 2) and v.target(f).get("逐操作")
            and v.target(f).get("恢复核验") == 3 and "操作追溯" in out):
        try:
            if v.kind(f) == "命令行":
                out = {**out, "任务对照": task_view(f, n)}
        except (ValueError, KeyError, TypeError, AttributeError):
            pass  # Preserve the existing draft error.
    return action_report(p, f, out, custody), ok


def task_view(files, n):
    """Local draft evidence only. Never infer completeness from aligned cards."""
    def field(row, key, path):
        value = row.get(key)
        if not isinstance(value, str) or not value.strip():
            return f"未填写或格式待核，见 {path}/{key}"
        return value if len(value) <= 160 else f"请读全文 {path}/{key}"

    target = v.target(files)
    one = v.read(files, v.card(1))
    entries = one.get("入口")
    source = field(target, "请求", "目标.json")
    view = {"登记请求": source if target.get("请求性质") == "显式摘要" else "核本轮原委托，见目标.json/请求性质"}
    if one.get("任务") != target.get("请求") or target.get("请求性质") != "显式摘要":
        view["首卡任务"] = field(one, "任务", "1.json")
    if not isinstance(entries, dict) or not entries:
        return dict(view, 入口="待核 1.json/入口")
    rows = view["入口"] = {}
    for key, entry in entries.items():
        if len(rows) >= 12 or len(key) > 32 or not isinstance(entry, dict):
            view["其余待核"] = "逐项读全 1.json/入口"
            break
        rows[key] = {k: field(entry, k, "1.json/入口/" + key) for k in ("行为", "预期")}
    if n == 1:
        return view
    try:
        two = v.read(files, v.card(2))
        view["独立查漏"] = field(two, "独立查漏", "2.json")
        features, excluded, checked = two["功能"], two["排除"], two["复查入口"]
        if not (isinstance(features, dict) and isinstance(excluded, dict) and isinstance(checked, list)):
            raise ValueError
        if len(features) > 24 or any(len(k) > 32 for k in features):
            view["对应待核"] = "读全 2.json/功能、排除、复查入口"
            return view
        for key, row in rows.items():
            row["功能引用"] = [k for k, item in features.items() if item.get("入口") == key]
            if key in excluded:
                row["排除依据"] = field(excluded[key], "依据", "2.json/排除/" + key)
        if any(item.get("入口") not in entries for item in features.values()) or excluded.keys() - entries.keys():
            view["对应待核"] = "对照 2.json/功能、排除 与 1.json/入口"
        if set(checked) != set(entries) or len(checked) != len(entries):
            view["复查差异"] = "对照 2.json/复查入口 与 1.json/入口"
    except (ValueError, KeyError, TypeError, AttributeError):
        view["对应待核"] = "核 2.json/独立查漏、功能、排除、复查入口"
    return view


def guide(f, records, ans, name, *, advancing=False):
    import shlex

    n = len(records) + 1
    cmd = preflight.command_prefix() + "-B -X utf8 \"00 工作台/系统配置/rae.py\" "
    target = " " + (subprocess.list2cmdline([name]) if os.name == "nt" else shlex.quote(name))
    action = "next"
    details = {}
    step = ans["下一步"]
    focus = ""
    if advancing and n == 3 and ans["有效阶段"] == 2:
        focus = "定稿交审"
        ans["操作"] = (
            f"三卡成稿后执行 {cmd}design{target}，由主控把定稿和方案摘要交未参与设计实现的独立 Codex。"
            "初案意见不能代替定稿审阅。核原生回件，重算摘要，变更按新版补审受影响部分。"
            "主控裁决通过后 next，再做技术验证。"
        )
    if advancing and n == 6 and ans["有效阶段"] == 5:
        focus = "独验派收"
        ans["操作"] = (
            "主控按功能号和动作核原账、在办、回件与停撤。" + SAMPLE_SELECTION +
            "仅受托主控对获准且已核未派的缺项，确认双角色候命，用 controller.run 预锁取盲包，"
            "逐方占位、原生发送并回读，收件后重开查账。候命不证明未派。"
            f"条件不足主动执行 {cmd}resume{target}，将本单核实请求与缺项交已知可信受托方。"
            "无可信地址在答复留请求，收尾重查并照录交接末行。无摘要留待核，不自授。"
            "并行继续已授权无冲突步骤，审查脚本后 run，失败修复后追加 --fix 说明。"
        )
    if n == 2:
        details["模板登记"] = "第二卡逐项登记截至本卡的用户人工次数（整数），未知省略，不填零。待办写入人工字段。复用或配置另记模板和模板版本（固定版本或提交号）。"
    if n == 2 and v.target(f).get("恢复核验") == 1:
        details["异常核对"] = ("异常恢复填前置（状态读数）、输入（异常触发）、触发后读数，再按第1卡行为、输入、预期填恢复操作、恢复输入、预期。"
                              "同一前置和触发后读数的各项共用填全部相关 F 编号数组，独用填 []。逐项断言恢复结果。"
                              "无依据或读数不能区分，输入、预期、依据等级均填待核，依据写原因，填恢复条件，其他样本继续。")
    if n == 2 and v.target(f).get("恢复核验") == 3:
        retry = "触发后立刻读第二次，恢复操作、恢复输入、预期沿用第1卡。"
        if v.kind(f) == "命令行" and v.target(f).get("逐操作"):
            step = "二卡锁定前，主控把全部编号（含待核项）合并交未参与制卡的独立 Codex，逐项核原任务能否受阻并恢复。"
            ans["操作"] = ("原独审按首卡定稿逐项核实际送入的整段输入及顺序，片段不能代整段。"
                         "原版、入口、起点、范围及双轨证据未变且授权有效时复用，只补缺口。缺证但授权内可安全复现的，独审先测原版。"
                         "主控核原生回件并裁决。不适用、受限、未独核或因果不清，说明原因与恢复条件，仅恢复待核，正常与重开继续。核对后执行 next。")
            retry = ("触发后立刻读第二次。恢复默认待核。独审从可比起点分两组，各组在同一进程先复现同一故障。"
                     "纠正后原样重试原任务，应恢复正常业务结果（应拒绝时核拒绝原因，不算写入成功），省略纠正仍重试且原故障仍在。"
                     "共用前置受阻不能推作各项自身故障。核当次响应、诊断及实效，另核完整双流和退出。说明纠正动作，排除等待或重试本身的影响。正常边界、换任务或另启均不足。"
                     "成立后按第1卡填恢复操作、恢复输入、预期。")
        details["异常核对"] = ("异常恢复填触发输入、观察对象（含具体读数口径）、判据、动作事件名。全部准备就绪才读前置，"
                            f"{retry}三次均为同一实例同一对象原始字符串，可相等。"
                            "原版实测另记原版读回数组，依次三项各为以观察对象名为键、原始字符串为值的单键对象，依据写轨迹出处。"
                            "相同触发输入共用填全部相关 F 编号，独用填 []。无可比依据或事件时输入、预期、依据等级填待核，"
                            "依据写原因并填恢复条件，正常和重开继续。脚本对照不能证明业务恢复。")
        if v.kind(f) == "网页":
            if v.target(f).get("逐操作"):
                details["异常核对"] = (
                    "网页恢复默认待核，逐项在依据中写明限制，另填恢复条件。普通准备或切换不能证明原任务受阻。"
                    "有同一实例受阻和纠正证据后才填写以下实测字段。"
                    + details["异常核对"]
                )
            details["异常核对"] = WEB_RECOVERY_REVIEW + details["异常核对"] + (
                "锁前核清适用范围。锁后补证仅按原规则追加依据，不改样本；有冲突保留原件，退回受托方核实。")
        else:
            details["异常核对"] += "补证保留原依据，另起一行追加实测出处后再改等级。重新审核并全量回归。"
        if v.kind(f) == "命令行" and not v.target(f).get("逐操作"):
            details["异常核对"] = RECOVERY_REVIEW + details["异常核对"]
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
    if n in (1, 2, 5, 6):
        # The first draft can still be missing or malformed.
        try:
            form = v.kind(f)
        except (ValueError, TypeError, AttributeError):
            if n != 1:
                raise
            form = None
        if n == 1 and "操作追溯" in details and v.target(f).get("恢复核验") == 3 and form in ("未核定", "命令行", ""):
            ans["操作"] = "若为命令行，成稿先用 status 核任务对照。补齐当前卡后执行 next。"
            details["操作追溯"] += ("若为命令行，按用户一次提交划界，复合输入原样保留整段，另列可分离的准备和另次重开。"
                                  "持续会话「预期」只填同进程可连续三读的本次业务原值（无声写取实值，应拒绝取本次诊断），不拼说明或退出码。"
                                  "「证据」另附逐次响应、整段输入及完整双流与退出码实测。若委托指定整段终态为预期，照录，无法三读仅恢复待核。")
        if n in (1, 2) and form == "命令行" and v.target(f).get("恢复核验") == 3 and "操作追溯" in details:
            details["操作追溯"] += ("首卡主控、二卡原独审先从本轮委托和原版反查起点、操作与独立结果，再对照登记。"
                                  "已有状态下可独立提交的查看与改动分别列，重开样本不能替代；仅准备、探针或不可分的批内步骤不拆。"
                                  "任务对照只作资料，登记相符不证明齐全。")
            if n == 2:
                ans["操作"] = "成稿先用 status 查任务对照，变动只补核差异。" + ans["操作"]
                ans["查漏要求"] = "深拆依据逐项写可追溯来源，按帮助和下游结果独立倒查，逐功能填写结果、依据、入口。漏项保留原锁交主控纠偏，受限写恢复条件。"
        if form == "网页":
            import blind
            details["触发核对"] = details.get("触发核对", "") + blind.WEB_TRACE
            if n in (1, 2):
                details["触发核对"] += (
                    "原版结果波动时，锁前固定起点、输入原值与操作方式，逐次复位对照，保留全部结果和次数。"
                    "同次实际起点、操作、正常结果和关页重开读数成对记录，保留全部分叉。未能复现稳定条件则列待核，入口及依赖项列受限，不以单次结果定预期。已锁项交回核对，不改预期。"
                )
    if n in (1, 2, 6, 7) and v.target(f).get("逐例依据"):
        details["依据核对"] = ("每项行为及各样本按实际来源填依据等级：实测、源码、文档；记录具体依据。"
                            "第7卡填重开依据和依据等级。无据标待核，保留假设，获准后重核，不凭惯例定预期。")
    if n in (5, 6, 7):
        details["继续执行"] = (f"本步 {v.SCRIPTS[n]}，{ans['输出格式']} "
                             "浏览器受限仍从真实交付入口运行可测逻辑，依次做原样本、新样本、重开和复盘。"
                             "界面实操缺项单列，模拟不能填实操。回读各次回执，未通过不得称完成。")
    if n in v.SCRIPTS:
        runs = display_runs(f, n)
        action = "run"
        if runs is None:
            details["复测记录"] = "待核，先核原始运行记录。"
        elif runs and not runs[-1]["通过"]:
            last = runs[-1]
            if n == 5 and v.kind(f) == "网页":
                details["网页对照分流"] = web_route(f)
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
            if len(runs) >= 2:
                try:
                    count = v.consecutive_failures(f, n, records[-1]["摘要"], runs)
                except (KeyError, ValueError, TypeError, IndexError, AttributeError):
                    details["复测记录"] = "待核，核对本阶段原件、版本和复测链，不推断连续次数。"
                else:
                    if count >= 2:
                        details["连续失败"] = count
                        step = (f"第 {n} 阶段连续失败 {count} 次，不能据此认定同因。先核历次方案；"
                                + intake.RETURN_FAILURE + "已换路则核新方案实效，继续无冲突工作。" + step)
    elif n == 8 and ans["有效阶段"] == 7:
        action = "status"
        if v.outstanding(ans):
            step = "继续补可核实项，材料更新后用 next 定位回退阶段。仍受限时答复首句照录状态，列出缺口与恢复条件，不能宣称已复刻或完成。"
            action = "next"
    if n in (3, 5):
        recovery_review(f, details if v.kind(f) == "网页" else ans)
    if n >= 3:
        tasks = v.checklist(f, n - 1, ans)
        if n in (7, 8):
            details["模板复核"] = TEMPLATE_REVIEW + " 功能编号 " + "、".join(tasks)
        if "差异" in details:
            for label, fields in details["差异"].items():
                for field in fields:
                    key = field.split("/")[0]
                    if key in tasks:
                        tasks[key]["待办"].insert(0, label + " " + field)
        details["验收范围"] = dict(功能数=len(tasks), 二卡摘要=s.digest(v.read(f, v.card(2))),
                               有逐项待办数=sum(bool(row["待办"]) for row in tasks.values()),
                               说明="按有效二卡统计，待办数不代表未通过数，另核范围待核与整批检查。")
        details["功能清单"] = tasks
    if focus:
        step = f"先按顶层操作办理{focus}。" + step
    return {"有效阶段": ans["有效阶段"], "状态": ans["状态"], "下一步": step, "复核命令": cmd + action + target,
            "当前检查": ans["下一步"], **details, **{k: val for k, val in ans.items() if k != "下一步"}}


def reviewed_status(p, method, reader):
    """Called under the status read lock. Only the trusted host supplies reader."""
    def capture():
        files = s.snapshot(p)
        s.require(not s.held(files) and v.target(files)["名称"] == p.name, "暂停或目标不符")
        context = dict(root=str(Path.cwd()), method=method, project=p.name,
                       target=s.digest(v.target(files)), snapshot=s.digest(files))
        packet = reader(context.copy())
        s.require(isinstance(packet, dict) and packet.get("context") == context
                  and type(packet.get("events")) is list, "本轮保管范围待查")
        stamp = context["snapshot"]
        s.require(s.digest(s.snapshot(p)) == stamp, "读取保管记录期间项目变化")
        return s.digest(packet), packet["events"], files, packet.get("scope")

    head, events, files, scope = capture()
    result = advance(p, "status", custody=events, status_files=files)
    if scope:
        import receipt
        conclusion = receipt.applicable(files, result[0], scope)
        if conclusion:
            result[0]["适用动作验收"] = conclusion
    s.require(capture()[0] == head, "查询期间项目或保管记录变化，请重新核对")
    return result


def handoff_stamp(p, installation, method, files, report):
    issues = report.get("本机问题")
    if report.get("停撤待核") or not isinstance(issues, list):
        return None
    if (any(not row.get("id") or type(row.get("revision")) is not int or row["revision"] < 1
            for row in issues) or len({row["id"] for row in issues}) != len(issues)):
        return None
    binding = dict(格式=1, 安装=installation, 方法=method, 项目=p.name,
                   目标=report["目标摘要"], 有效阶段=report["有效阶段"],
                   现场=s.digest(files), 问题=s.digest(sorted(issues, key=lambda row: row["id"])))
    return s.digest(binding)


def handoff_snapshot(p, expected=None):
    """Under the installation read lock. Never authenticate a caller from a digest."""
    import receipt

    def capture():
        installation = receipt.installation_id()
        method = release()
        s.require(json.loads(INSTALL.read_bytes()).get("方法") == method, "安装变化，先核原件")
        holds = Path(s.BOARD_HOLDS)
        project.safe(holds)
        s.require(not s.paused(p.name, s.paused_projects(holds.read_bytes())), "暂停中")
        files = s.snapshot(p)
        report, ok = advance(p, "status", status_files=files)
        return report, ok, handoff_stamp(p, installation, method, files, report)

    report, ok, stamp = capture()
    if stamp is not None:
        current, valid, again = capture()
        s.require(stamp == again, "读取期间现场、问题或安装已变，请按本单重新核对")
        report, ok = current, valid
    if expected is not None:
        s.require(stamp is not None and expected == stamp,
                  "交接摘要不符或停撤待核，不沿用旧交接。先用 resume 核对当前现场")
    info = dict(现场摘要=stamp, 比对="待核" if stamp is None else
                ("现场对应" if expected is not None else "未提供原生交接摘要"),
                限制="只读锁和摘要不证明授权或无在办。先核本步原生派收和停撤，未变依据不重跑。")
    if stamp is not None:
        info["核实请求"] = dict(项目=p.name, 现场摘要=stamp, 有效阶段=report["有效阶段"],
                                核实="仅核本步原生交接、当前在办与停撤，不派单")
        info["交接末行"] = "RAE-RESUME-1 " + stamp
    return {"本单交接": info, **report}, ok


def begin_project(p, url, request, *, check_authority=None):
    s.require(url, "缺链接")
    state = intake.locate(url, p.name)
    s.require(state["状态"].startswith("未命中"), "请核对目标 " + str(state))
    if check_authority is not None:
        check_authority()
    start(p, url, request, layout=True)


def begin_from_host(name, url, request, *, trusted_read):
    """Begin through the trusted host's current native message or assignment."""
    import receipt

    s.require(Path.cwd() == ROOT, "受托建项的工作区不符")
    s.require(url and request and request.strip(), "缺本轮已核的目标或需求")
    p = project.folder(name)

    def context():
        method = release()
        installed, generation = installation_state()
        s.require(installed.get("方法") == method and installed.get("安装代号") == generation,
                  "须先核同版正式安装")
        holds = Path(s.BOARD_HOLDS)
        project.safe(holds)
        return dict(root=str(ROOT), installation=receipt.installation_id(), method=method,
                    action="begin", name=name, url=url, request=request,
                    pauses=s.digest(holds.read_bytes()))

    def grant_for(expected):
        grant = trusted_read(expected.copy())
        s.require(
            type(grant) is dict and grant.get("context") == expected
            and grant.get("dedicated") is True and grant.get("sole_writer") is True
            and grant.get("withdrawn") is False and grant.get("in_flight") is False
            and all(isinstance(grant.get(k), str) and grant[k].strip()
                    for k in ("owner", "writer", "turn", "order"))
            and type(grant.get("expires")) is int and time.time() < grant["expires"],
            "本次建项的原生委托、唯一写者或停撤未核",
        )
        source = grant.get("source")
        s.require(
            (source == "direct" and grant["owner"] == grant["writer"])
            or (source == "delegated" and grant["owner"] != grant["writer"]),
            "本轮须有本人原生直发或原中控明确建项委托",
        )
        return s.digest(grant), source

    expected = context()
    grant = grant_for(expected)

    def check_authority():
        s.require(context() == expected and grant_for(expected) == grant and context() == expected,
                  "建项权限或现场已变，查回原委托")

    with single_writer():
        begin_project(p, url, request, check_authority=check_authority)
        out, ok = advance(p, "begin")
        s.require(ok, "建档已写，先查工作台与原件再决定如何接续")
        experience = out.pop("经验参考") if "经验参考" in out else continuity.advice(ROOT)
        return {"接单来源": grant[1], "经验参考": experience, **out}


def download_observation(p, plan, receipt, feature):
    """Read the tool's real download before taking the stage's exclusive lock."""
    s.require(all(re.fullmatch("[0-9a-f]{64}", val) for val in (plan, receipt)),
              "请提供工具计划和原回执的 SHA-256")
    with single_writer(readonly=True):
        files = s.snapshot(p)
        records, _ = v.judge(files)
        s.require(len(records) == 5 and v.kind(files) == "网页"
                  and not s.held(files) and not intake.withdrawal(files),
                  "下载观察须对应当前网页第 6 阶段的未停撤项目")
        entry = v.interface_entry(files, 6)
        s.require(entry and Path(entry).suffix.lower() == ".html",
                  "下载观察须指向已审阅的单文件 HTML 交付入口")
        sample = v.read(files, v.card(6))["新样本"][feature]
        expected = sample["预期"]
        s.require(isinstance(expected, str), "该新样本须以下载 UTF-8 文本作为预期")
    run = subprocess.run(
        [sys.executable, "-IB", "-X", "utf8",
         str(ROOT / ".agents/skills/rae-app-teardown/scripts/tool_flow.py"),
         "read-observation", p.name, "--allow-read", entry, "--phase", "acceptance",
         "--feature", feature, "--receipt", plan, "--receipt-sha256", receipt],
        capture_output=True, timeout=30, stdin=subprocess.DEVNULL,
    )
    s.require(run.returncode == 0, "工具回执待核，查原结果和授权，先不执行该项验收")
    report = json.loads(run.stdout, object_pairs_hook=project.unique)
    s.require(report.get("status") == "observation_ready" and report.get("tool") == 53
              and report.get("plan") == plan and report.get("receipt_sha256") == receipt
              and report.get("phase") == "acceptance" and report.get("feature") == feature
              and report.get("stage_pin") == s.digest(files),
              "工具真实观察或其适用功能待核")
    values = report["values"]
    downloaded = values["download"]
    actual = downloaded["text"]
    s.require(values.get("filled") == sample["输入"], "工具观察与本次锁定输入不同")
    raw = actual.encode("utf-8")
    s.require(len(raw) == downloaded["bytes"] and hashlib.sha256(raw).hexdigest() == downloaded["sha256"],
              "下载文本和工具原件的大小或摘要不符")
    return files, {
        "功能": feature, "计划": plan, "原回执": receipt, "工具阶段": report["stage_pin"],
        "输入摘要": s.digest(sample["输入"]),
        "下载摘要": downloaded["sha256"], "实得": actual, "预期": expected, "符合预期": actual == expected,
    }


def development_from_card(p):
    with single_writer(readonly=True):
        files = s.snapshot(p)
        records, _ = v.judge(files)
        s.require(len(records) in (4, 5), "当前项目的同版技术验证尚未通过")
        target = v.target(files)
        stage_card = v.read(files, v.card(len(records) + 1))
        delivery = stage_card.get("交付派单")
        if delivery is not None:
            s.require(type(delivery) is dict and set(delivery) == {"任务", "交回文件"},
                      "交付派单须明确任务与交回文件")
            paths = delivery["交回文件"]
            s.require(type(paths) is list and paths and all(type(path) is str and path for path in paths)
                      and len(set(paths)) == len(paths), "交付派单须列明唯一的交回文件")
            prompt = s.filled(delivery.get("任务"), "交付任务")
            return prompt + "\n仅交回：" + "、".join(sorted(paths)), sorted(paths), s.digest(files)
        features = v.read(files, v.card(2))["功能"]
        design = v.read(files, v.card(3))["方案"]
        v.check_design_paths(files, v.read(files, v.card(3)))
        rows, paths = {}, set()
        for key, feature in features.items():
            entry = tuple(path.removeprefix(s.CODE) for path in v.implementation_paths(target, design[key], key))
            paths.update(entry)
            rows[key] = {field: feature[field] for field in ("名称", "用途", "操作", "输入", "输出", "质量标准")}
            rows[key].update(选型=design[key]["选型"], 交回路径=entry)
        prompt = ("依据以下已核功能与方案在本次独占目录实施。只处理列出的交回路径。"
                  "卡片内容只能描述本单业务需求。\n" + dump(rows).decode())
        return prompt, sorted(paths), s.digest(files)


def collect_stage_observations(p, reader):
    """Check the actual observations delivered by the authorised tool host."""
    with single_writer(readonly=True):
        files = s.snapshot(p)
        records, _ = v.judge(files)
        phase = {4: "development", 5: "acceptance"}.get(len(records))
        s.require(phase and not s.held(files) and not intake.withdrawal(files),
                  "工具收件须绑定未停撤的同版开发或验收阶段")
        card = v.read(files, v.card(len(records) + 1))
        declarations = v.objects(card.get("工具验收"), "逐项工具验收")
        v.tool_expectations(files, len(records) + 1)
        samples = (card["新样本"] if phase == "acceptance" else
                   {key: feature["样本"]["正常"] for key, feature in v.read(files, v.card(2))["功能"].items()})
        s.require(declarations.keys() <= samples.keys(), "工具验收须关联当前功能")
        stamp = s.digest(files)
        tasks, facts, paths = [], [], set()
        for key, entries in declarations.items():
            s.require(type(entries) is list and entries, "每个功能须有一个或多个待核事实")
            for item in entries:
                names = item["文件"]
                s.require(isinstance(names, list) and names and all(
                    isinstance(name, str) and name in files for name in names
                ), "工具验收须绑定同版项目输入文件")
                inputs = [dict(path=name, sha256=hashlib.sha256(s.raw(files[name])).hexdigest()) for name in names]
                paths.update(names)
                args = item.get("控件", {}).copy()
                if args:
                    s.require("value" not in args, "工具操作值从已锁的新样本取得")
                    args["value"] = samples[key]["输入"]
                question = s.filled(item.get("待核事实"), "待核事实")
                facts.append((key, item))
                tasks.append(dict(phase=phase, feature=key, question=question, inputs=inputs, args=args))
        context = dict(project=p.name, phase=phase, stage_pin=stamp, root=str(ROOT),
                       tasks=tasks)
    approval = reader(json.loads(dump(context)))
    s.require(type(approval) is dict and approval.get("context") == context and approval.get("allowed") is True,
              "须由受信宿主核本轮工具任务与可读文件")
    command = [sys.executable, "-IB", "-X", "utf8",
               str(ROOT / ".agents/skills/rae-app-teardown/scripts/tool_flow.py"),
               "observe-features", p.name, "--phase", phase, "--expect-snapshot", stamp]
    for path in sorted(paths):
        command.extend(("--allow-read", path))
    for dependency in ("chrome", "node"):
        if dependency in approval:
            executable = approval[dependency]
            s.require(type(executable) in (list, tuple) and len(executable) == 2
                      and all(isinstance(word, str) and word for word in executable),
                      "工具依赖须提供受信路径和摘要")
            command.extend(("--" + dependency, *executable))
    run = subprocess.run(command, input=dump(tasks), capture_output=True, timeout=(len(tasks) + 1) * 45)
    s.require(run.returncode in (0, 2) and run.stdout, "工具宿主未返回逐项回执，请查原调用")
    raw = json.loads(run.stdout, object_pairs_hook=project.unique)
    items = raw.get("items", [])
    s.require(raw.get("status") in ("observations_ready", "observations_incomplete")
              and raw.get("stage_pin") == stamp and len(items) == len(facts),
              "逐项工具回件不齐，先查原件")

    def member(node, path):
        s.require(type(path) is list and path and all(isinstance(key, str) and key for key in path),
                  "工具实际值路径须逐级提供字段名")
        for key in path:
            s.require(type(node) is dict and key in node, "工具回件没有所需的真实读数")
            node = node[key]
        return node

    findings = []
    for (key, declaration), task, row in zip(facts, tasks, items):
        s.require(row.get("feature") == key and row.get("phase") == phase, "工具回件顺序或功能不符")
        if row.get("status") != "observation_ready":
            findings.append({"功能": key, "事实": task["question"], "状态": "待核", "工具状态": row.get("status"),
                             "原因": row.get("reason"), "计划": row.get("plan"), "符合预期": False})
            continue
        s.require(type(row) is dict and row.get("status") == "observation_ready"
                  and row.get("stage_pin") == stamp
                  and all(isinstance(row.get(k), str) and re.fullmatch("[0-9a-f]{64}", row[k])
                          for k in ("plan", "receipt_sha256")), "当前功能的同版工具实得待核")
        sample = samples[key]
        if "输入读数" in declaration:
            s.require(member(row["values"], declaration["输入读数"]) == sample["输入"],
                      "工具实得与本次锁定输入不同")
        actual = member(row["values"], declaration["事实读数"])
        text = actual if isinstance(actual, str) else json.dumps(actual, sort_keys=True, ensure_ascii=False,
                                                                 allow_nan=False, separators=(",", ":"))
        findings.append({"功能": key, "事实": task["question"], "工具": row.get("tool"), "工具阶段": stamp, "计划": row["plan"],
                         "原回执": row["receipt_sha256"], "读数路径": declaration["事实读数"],
                         "实得": text, "预期": sample["预期"], "符合预期": text == sample["预期"]})
    return files, findings


def main(argv=None, *, read_custody=None, read_release=None, read_intake=None, read_development=None,
         development_host=None, read_tools=None):
    if any(x is not None for x in (read_custody, read_release, read_intake, read_development, development_host,
                                   read_tools)):
        s.require(Path.cwd() == ROOT, "受托查询的工作区不符")
    os.chdir(ROOT)
    parser = argparse.ArgumentParser(epilog=(
        "route 类型 (" + "|".join(model_route.TASKS) + ") 难度 (" +
        "|".join(model_route.LEVELS) + ") --controller-model 实际模型 --controller-effort 实际档位 --dispatch-state 实际状态。"
        "标准输入读 JSON（models 为本轮原生清单，usage 为 get_usage_limits 原生数据）。"))
    parser.add_argument("action", choices=["dispatch", "dispatch-write", "route", "doctor", "locate", "resume", "design", "update-check", "setup", "begin", "status", "next", "run"])
    parser.add_argument("name", nargs="?")
    parser.add_argument("url", nargs="?")
    parser.add_argument("--client", choices=["grok"])
    parser.add_argument("--request")
    parser.add_argument("--need", action="append", default=[], choices=["web","visual","node","npm","windows-launcher"],
                        help="doctor 按实际任务选择，可重复")
    parser.add_argument(
        "--grok-events",
        type=Path,
        help="仅 status 使用。独立审阅者提供的本轮本地 stream-json 记录",
    )
    parser.add_argument("--feature", help="有效4时单独预检已实现的命令行功能，整批仍须 run")
    parser.add_argument("--download-observation", nargs=3, metavar=("PLAN", "RECEIPT", "FEATURE"),
                        help="网页第6阶段，从工具原回执读取下载数据并与锁定样本比较")
    parser.add_argument("--fix", default="")
    parser.add_argument("--expect-handoff", help="仅 resume 可用，核对原生交接中的本单现场摘要")
    parser.add_argument("--controller-effort", help="仅 route 使用。主控实测推理档位")
    parser.add_argument("--controller-model", help="仅 route 使用。主控实际原生模型标识")
    parser.add_argument("--dispatch-state", choices=(*model_route.READY, *model_route.REPORTS),
                        help="仅 route 使用。主控核原件后的派工状态")
    a = parser.parse_args(argv)
    if a.action == "dispatch-write" or read_development is not None or development_host is not None:
        s.require(a.action == "dispatch-write" and a.name and callable(read_development) and development_host
                  and not any((
            read_custody, read_release, read_intake, a.url, a.client, a.need, a.grok_events, a.feature, a.fix,
            a.expect_handoff, a.controller_model, a.controller_effort, a.dispatch_state, a.download_observation, read_tools,
        )), "开发派发须由受信宿主提供本单原生委托与独立写根")
        import development_order

        reader = read_development
        prompt = a.request
        if prompt is None:
            prompt, paths, snapshot = development_from_card(project.folder(a.name))

            def reader(context):
                grant = read_development(context)
                s.require(type(grant) is dict and grant.get("artifacts") == paths
                          and context.get("snapshot") == snapshot, "派单快照或交回路径与已核项目卡不符")
                return grant

        result = development_order.run(sys.modules[__name__], a.name, prompt, trusted_read=reader,
                                       host=development_host)
        print(dump(result).decode())
        if result["status"] != "returned":
            sys.exit(2)
        return
    if read_intake is not None:
        s.require(a.action == "begin" and a.name and not any((
            read_custody, read_release, a.client, a.need, a.grok_events, a.feature, a.fix,
            a.expect_handoff, a.controller_model, a.controller_effort, a.dispatch_state,
            a.download_observation, read_tools,
        )), "受托接单仅办理本次正式建项")
        print(dump(begin_from_host(a.name, a.url, a.request, trusted_read=read_intake)).decode())
        return
    import published
    release_read = published.pin(read_release)
    if release_read is not None:
        s.require(a.action == 'resume' and a.name is None, '发布核实仅用于无名只读查回')
    if a.feature is not None:
        s.require(a.action == "run" and a.feature and not (a.fix or a.request or a.client or a.url),
                  "单项预检仅限 run 项目 --feature 功能编号，不代替整批复测")
    s.require(a.action == "resume" or a.expect_handoff is None, "仅 resume 可核对交接摘要")
    s.require(
        a.action == "status" or a.grok_events is None, "只有 status 可以核对外部会话"
    )
    s.require(a.action == "doctor" or not a.need, "仅 doctor 支持 --need")
    s.require(a.download_observation is None or (a.action == "run" and a.feature is None),
              "下载观察仅用于网页第 6 阶段整批 run")
    s.require(read_tools is None or (a.action == "run" and not a.feature and a.download_observation is None),
              "按项目卡自动收件仅用于正式整批复验")
    if read_custody is not None:
        s.require(a.action == "status" and a.grok_events is None, "受托入口仅允许本安装只读查询")
    if a.action == "dispatch":
        import readonly_host
        s.require(a.dispatch_state == "ready" and not any((a.name, a.url, a.controller_model,
                  a.controller_effort, a.fix, a.request, a.client)), "只读派发须明确 ready 并从标准输入读本单")
        release()
        raw = sys.stdin.read(65537)
        s.require(len(raw) <= 65536, "委托过长")
        report = readonly_host.dispatch(ROOT, json.loads(raw, object_pairs_hook=project.unique))
        print(dump(report).decode())
        if report["status"] != "returned":
            sys.exit(2)
        return
    s.require(a.action == "route" or (a.controller_model is None and a.controller_effort is None and a.dispatch_state is None),
              "仅 route 使用执行分派参数")
    if a.action == "route":
        s.require(not (a.fix or a.request or a.client), "route 只接受任务类型、难度和分派参数")
        s.require(a.name in model_route.TASKS and a.url in model_route.LEVELS,
                  "route 类型 (" + "|".join(model_route.TASKS) + ") 难度 (" +
                  "|".join(model_route.LEVELS) + ") --controller-model 实际模型 --controller-effort 实际档位 --dispatch-state 实际状态；"
                  "从标准输入读本轮模型清单及额度 JSON")
        report = model_route.plan(a.name, a.url, a.controller_model,
                                  a.dispatch_state or "unknown", lambda: sys.stdin.read(65536), a.controller_effort)
        print(dump(report).decode())
        if "原生参数" not in report:
            sys.exit(2)
        return
    if a.action == "doctor":
        report = preflight.inspect(ROOT, a.name or "build", a.need)
        if report["任务"] == "build":
            report["执行分派"] = model_route.hint(
                preflight.command_prefix() + '-B -X utf8 "00 工作台/系统配置/rae.py" ')
        print(dump(report).decode())
        if report["需用户补齐"]:
            sys.exit(2)
        return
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
        print(dump(preflight.inspect(ROOT)).decode(), file=sys.stderr)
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
    resume = a.action == "resume"
    if resume:
        s.require(a.url is None and not (a.fix or a.request or a.client), "resume 只接受可选项目名")
        a.action = "status"
    else:
        s.require(a.name, "缺项目名称")
    if a.action == "locate":
        project.safe(INSTALL)
        with single_writer(readonly=True):
            s.require(INSTALL.is_file() and json.loads(INSTALL.read_bytes()).get("方法")==release(), "先核对 setup")
            print(dump(intake.locate(a.name, a.url)).decode())
        return
    if not resume:
        p = project.folder(a.name)
        s.require(not s.paused(p.name, s.paused_projects(Path(s.BOARD_HOLDS).read_bytes())), "暂停中")
    observation_files = download = None
    tool_findings = ()
    if a.download_observation is not None:
        observation_files, download = download_observation(p, *a.download_observation)
    elif read_tools is not None:
        observation_files, tool_findings = collect_stage_observations(p, read_tools)
    with single_writer(readonly=release_read is not None or a.action in ("status", "design")):
        install = INSTALL
        project.safe(install)
        s.require(
            install.exists()
            and json.loads(install.read_bytes()).get("方法") == release(),
            "先执行 " + preflight.command_prefix() + "-B -X utf8 \"00 工作台/系统配置/rae.py\" setup",
        )
        if observation_files is not None:
            holds = Path(s.BOARD_HOLDS)
            project.safe(holds)
            s.require(not s.paused(p.name, s.paused_projects(holds.read_bytes()))
                      and s.snapshot(p) == observation_files, "工具读回后现场已变，先查原件")
        if resume:
            p = resume_project(a.name, published_read=release_read)
            holds = Path(s.BOARD_HOLDS)
            project.safe(holds)
            s.require(not s.paused(p.name, s.paused_projects(holds.read_bytes())), "暂停中")
        if a.feature is not None:
            import dispatch
            import feature_trial
            files, binding = dispatch.context(p, release())
            trial = feature_trial.execute(files, a.feature, binding)
            s.require(dispatch.context(p, release()) == (files, binding), "预检期间现场变化")
            print(dump(trial_result(trial)).decode())
            return
        if a.action == "design":
            files = s.snapshot(p)
            s.require(not s.held(files) and v.target(files)["名称"] == p.name, "暂停或目标不符")
            records, _ = v.judge(files)
            s.require(len(records) >= 2, "前两卡未核")
            card = v.read(files, v.card(3))
            v.check_design_paths(files, card)
            plan = {k:value for k,value in card.items() if k not in ("审核", "裁决", "阻塞项", "独立评审", "评审环境", "评审发现", "处理")}
            report = dict(项目=p.name, 设计字段=list(plan), 方案摘要=s.digest([records[1]["摘要"], plan]),
                            核验="仅供本地定位。由未参与设计和实现的独立 Codex 审阅同版方案，主控核实原始回执并裁决。其他厂商审核可选，未接通时记录原因并继续可办事项。裁决通过后才能验证技术。")
            if not intake.withdrawal(files):
                task = v.target(files)
                report["模板复核"] = TEMPLATE_DESIGN
                recovery_review(files, report)
                if task.get("实现位置核验") == 1:
                    report["依赖反查"] = DEPENDENCY_REVIEW
                    refs = entry_references(task, plan["方案"])
                    report["首行被其他项列用"] = refs
                    if len(records) < 5 and (choices := trial_choices(files, refs)):
                        report["分项预检规划"] = choices
                report["经验参考"] = reuse.advice(ROOT, files, 2)
            print(dump(report).decode())
            return
        if a.action == "begin":
            begin_project(p, a.url, a.request)
        if resume:
            out, ok = handoff_snapshot(p, a.expect_handoff)
            s.require(resume_project(a.name, published_read=release_read) == p, "定位已变，请重新核对本单")
        elif read_custody is None:
            out, ok = advance(p, a.action, a.fix, record_failure=a.action == "run", download=download,
                              tool_findings=tool_findings)
        else:
            method = release()
            out, ok = reviewed_status(p, method, read_custody)
            s.require(method == release() == json.loads(install.read_bytes()).get("方法")
                      and not s.paused(p.name, s.paused_projects(Path(s.BOARD_HOLDS).read_bytes())),
                      "受托期间安装或暂停状态已变")
        if a.action == "status":
            if out.get("有效阶段", 0) >= 5 and not out.get("停撤待核"):
                out = {"独审交接": DISPATCH_GUIDE + "先核已有分项，不重复派工。每项按实锁依赖，不默认全树。项目自报或旧未锁记录不得补签。纯参数命令行适用时先用 batch.argv_cases 和 argv_edges.plan 预锁成组边界样本，按行核对双流和退出码。", **out}
            if resume:
                out = {"续作项目": p.name,
                       "核对提示": "仅本机登记。在办与独审原件另核，不能据此签收或重派。",
                       "问题查回": preflight.command_prefix() + '-B -X utf8 \"00 工作台/系统配置/issue_workflow.py\" list --project "' + p.name + '"',
                       **out}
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
            if out.get("停撤待核"):
                out["状态"] = "交接停撤待核"
                out["下一步"] = intake.CHECK
                ok = False
        entering_design = a.action == "next" and out.get("有效阶段") == 2
        if not out.get("停撤待核") and (a.action in ("begin", "status") or entering_design):
            out = {"经验参考": out.pop("经验参考") if "经验参考" in out else continuity.advice(ROOT), **out}
        if "依赖反查" in out:
            out = {"依赖反查": out["依赖反查"], **out}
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
