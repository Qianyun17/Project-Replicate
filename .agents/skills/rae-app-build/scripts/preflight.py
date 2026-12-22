"""Local capability checks. Returns shareable labels without paths or account details."""
import importlib.util
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile


PYTHON_REQUIRED = "Python 3.11+"


def python_ready():
    return sys.version_info >= (3, 11)


def current_python():
    """Never put a private absolute path or a different environment into a handoff."""
    if not sys.executable or not python_ready():
        return None
    active = Path(sys.executable).absolute()
    for name in ("python3", "python%d.%d" % sys.version_info[:2], "python"):
        found = shutil.which(name)
        if not found or not Path(found).is_absolute():
            continue
        candidate = Path(found)
        if candidate == active:
            return name
        # Virtual environments can link to the same base interpreter.
        try:
            if candidate.parent == active.parent and candidate.samefile(active):
                return name
        except OSError:
            continue
    return None


def command_prefix():
    name = current_python()
    if not name:
        return "请用本轮已核实的 Python 解释器执行以下参数（重新开窗先核环境） "
    return name + " "


def installed(module):
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def git_available():
    executable = shutil.which("git")
    if not executable:
        return False
    try:
        run = subprocess.run([executable, "--version"], capture_output=True,
                             stdin=subprocess.DEVNULL, timeout=5, check=False)
        return run.returncode == 0 and run.stdout.startswith(b"git version ")
    except (OSError, subprocess.TimeoutExpired):
        return False


def windows_launcher_python():
    for name, args in (("py", ["-3"]), ("python", [])):
        executable = shutil.which(name)
        if not executable:
            continue
        try:
            result = subprocess.run(
                [executable, *args, "-ISB", "-c", "import sys; sys.exit(sys.version_info < (3, 11))"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=5, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode == 0:
            return name
    return None


def chrome_available(system):
    candidates = []
    if system == "Darwin":
        for base in (Path("/Applications"), Path.home() / "Applications"):
            candidates.append(base / "Google Chrome.app/Contents/MacOS/Google Chrome")
    elif system == "Windows":
        for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            folder = os.environ.get(key)
            if folder:
                candidates.append(Path(folder) / "Google/Chrome/Application/chrome.exe")
    return any(p.is_file() and os.access(p, os.X_OK) for p in candidates) or bool(
        shutil.which("google-chrome") or shutil.which("chrome"))


def vendor_command(cmd, system):
    if shutil.which(cmd):
        return True
    if system == "Windows":
        local = os.environ.get("LOCALAPPDATA")
        native = {"grok": Path.home() / ".grok/bin/grok.exe",
                  "agy": Path(local) / "agy/bin/agy.exe" if local else None}.get(cmd)
    elif system == "Darwin":
        native = {"grok": Path.home() / ".grok/bin/grok",
                  "agy": Path("/Applications/Gemini.app/Contents/Helpers/agy")}.get(cmd)
    else:
        return False
    return native is not None and native.is_file() and os.access(native, os.X_OK)


def directory_access(root, write):
    try:
        with os.scandir(root) as entries:
            next(entries, None)
    except OSError:
        return False, False
    if not write:
        return True, None
    try:
        with tempfile.NamedTemporaryFile(dir=root, prefix=".rae-preflight-", mode="w+b") as probe:
            probe.write(b"rae")
            probe.flush()
            probe.seek(0)
            ok = probe.read() == b"rae"
        return True, ok
    except OSError:
        return True, False


def alternative_environments(root, system):
    """Locate interpreters only. Never spawn an unverified executable."""
    win = system == "Windows"
    suffix = "Scripts/python.exe" if win else "bin/python"
    candidates = [(root / ".venv" / suffix, "项目 .venv")]
    local = os.environ.get("LOCALAPPDATA")
    if win and local and Path(local).is_absolute():
        candidates.append((Path(local) / "ProjectReplicate/tools/venv" / suffix,
                           "当前用户 ProjectReplicate/tools/venv"))
    return [label for path, label in candidates
            if path.is_file() and path.absolute() != Path(sys.executable).absolute()]


def inspect(root, task="build", needs=()):
    if task not in ("build", "teardown", "product"):
        raise ValueError("任务须为 build、teardown 或 product")
    root = Path(root)
    system = platform.system()
    build = task == "build"
    readable, writable = directory_access(root, build)
    node = bool(shutil.which("node"))
    npm = bool(shutil.which("npm"))
    packages = (root / "node_modules" / name
                for name in ("playwright", "@playwright/test", "playwright-core"))
    js_driver = any((package / "package.json").is_file() and
                    any((package / entry).is_file() for entry in ("index.js", "index.cjs", "index.mjs"))
                    for package in packages)
    python_driver = installed("playwright")
    if system == "Windows":
        setup = "先核已有 py -3 或 python 是否可运行 Python 3.11+，均不可用时再补装。Git 可用 Git for Windows。"
    elif system == "Darwin":
        setup = "安装 Python 3.11 或更高版本；Git 可使用 Xcode Command Line Tools。使用已核实版本的命令。"
    else:
        setup = "使用当前系统的软件包管理器配置 Python 3.11 或更高版本和 Git。"
    required = {PYTHON_REQUIRED: python_ready(), "目录可读": readable}
    if build:
        required["项目临时文件写入、读回与清理"] = writable
    git = git_available()
    if build:
        required["Git可启动"] = git
    available_chrome = chrome_available(system)
    pillow = installed("PIL")
    optional = {"web": {"Google Chrome": available_chrome,
                        "Playwright（Python 或项目 JS）": python_driver or js_driver},
                "visual": {"Python Playwright": python_driver, "Pillow": pillow, "Google Chrome": available_chrome},
                "node": {"Node.js": node}, "npm": {"npm": npm}}
    if "windows-launcher" in needs:
        optional["windows-launcher"] = {
            "Windows cmd 与 Python 3.11+ 启动能力":
                system == "Windows" and bool(shutil.which("cmd")) and windows_launcher_python() is not None,
        }
    if js_driver and not python_driver:
        optional["web"]["Node.js"] = node
    for item in needs:
        required.update(optional[item])
    needed = [k for k, ok in required.items() if not ok]
    missing_python = [k for k in needed if "Playwright" in k or k == "Pillow"]
    alternatives = alternative_environments(root, system) if missing_python or not python_ready() else []
    versions = []
    if not python_ready():
        versions = [name for name in ("python3.14", "python3.13", "python3.12", "python3.11", "python")
                    if shutil.which(name)]
        if versions or alternatives:
            setup = "先核实候选解释器来源及 --version，用 3.11+ 重查，确认均不可用后才补装。" + setup
    else:
        setup = command_prefix() + "-B -X utf8 \"00 工作台/系统配置/rae.py\" doctor " + task + "".join(" --need " + item for item in needs)

    return {
        "隔离环境待核": alternatives, "解释器命令待核": versions,
        "缺项范围": "仅当前进程。AI 先核已有环境并在受信环境重查，确需本人操作时再提示。",
        "系统": {"Darwin": "macOS", "Windows": "Windows", "Linux": "Linux"}.get(system, "其他"),
        "任务": task, "Python版本": platform.python_version(),
        "通用必需": required,
        "按需": {"Git可启动": git, "Node命令可定位": node, "npm命令可定位": npm,
                 "Playwright Python包可定位": python_driver, "Playwright项目JS包可定位": js_driver,
                 "Chrome程序可定位": available_chrome, "Pillow包可定位": pillow,
                 "厂商命令可定位": {cmd: vendor_command(cmd, system) for cmd in ("grok", "agy", "claude")}},
        "不阻断替代": ["纯静态拆解与本地资料读取可在无浏览器时办理。",
                    "Git 用于克隆、分支及交付同步。已取得的本地文件可先读取。",
                    "Node/npm、Pillow 仅在样本或测试实际依赖时补齐。"],
        "需用户补齐": needed,
        "本轮依赖":list(needs),
        "补齐建议": {k: ("先核实候选解释器来源与项目范围，再用它重跑同一检查。仅定位文件不能证明可用。"
                        if alternatives and k in missing_python else "在项目隔离环境中配置 Python Playwright 或当前测试语言对应的运行库" if "Playwright" in k
                        else "为当前 Python 隔离环境安装 Pillow" if k=="Pillow"
                        else "安装 Google Chrome，实测用独立临时资料" if "Chrome" in k
                        else "按项目版本配置 Node.js，网页实测也可改用已核实的 Python Playwright" if k == "Node.js" and "node" not in needs
                        else "按项目版本配置 Node.js 与 npm" if k in ("Node.js","npm")
                        else "请仅开放本项目需要的目录权限" if "目录" in k or "临时" in k
                        else "请核实当前 Git 安装和 PATH，使用 Git for Windows 或系统提供的 Git" if k == "Git可启动"
                        else "先核原生 cmd 及 PATH 上的 py -3 或 python；其中一个能运行 Python 3.11+ 即可" if k == "Windows cmd 与 Python 3.11+ 启动能力"
                        else setup) for k in needed},
        "操作指引": [setup, "将项目放在当前账号可读、开发时可写的位置。",
                 "需要网页实测时安装 Google Chrome，并为对应语言环境配置 Playwright。浏览器联通与页面行为另验。"],
        "宿主待核": ["在本次 Codex 客户端核浏览器工具、插件与委派能力；命令定位不证明工具已加载。",
                 "其他厂商审核可选。启用前核指定账号、订阅及本单可送范围。"],
    }
