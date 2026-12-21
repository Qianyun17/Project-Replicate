"""Narrow preflight for a direct fourth-stage self-launch, not a process sandbox."""
import ast
import os
import posixpath
import subprocess
import sys


def _system_identity():
    # Never run a path or arguments supplied by a probe.
    try:
        result = subprocess.run(
            ["/usr/bin/python3", "-I", "-c", "import sys;print(sys.executable)"],
            cwd="/", stdin=subprocess.DEVNULL, capture_output=True, timeout=4,
        )
        lines = result.stdout.decode("utf-8").splitlines()
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None
    if (result.returncode == 0 and not result.stderr and len(lines) == 1
            and lines[0].startswith("/") and "\x00" not in lines[0]):
        return lines[0]
    return None


def _attribute(expr, module, names):
    return (isinstance(expr, ast.Attribute) and isinstance(expr.value, ast.Name)
            and expr.value.id == module and expr.attr in names)


def _launch(stmt):
    if not isinstance(stmt, ast.Expr):
        return
    call = stmt.value
    if isinstance(call, ast.Call) and _attribute(call.func, "sys", {"exit"}) and len(call.args) == 1 and not call.keywords:
        call = call.args[0]
    if not isinstance(call, ast.Call) or len(call.args) != 1 or call.keywords:
        return
    if not _attribute(call.func, "subprocess", {"run", "call", "Popen", "check_call", "check_output"}):
        return
    argv = call.args[0]
    if not isinstance(argv, (ast.List, ast.Tuple)) or len(argv.elts) < 2:
        return
    program, *flags, script = argv.elts
    if not isinstance(script, ast.Name) or script.id != "__file__":
        return
    isolated = len(flags) == 1 and isinstance(flags[0], ast.Constant) and flags[0].value == "-I"
    if _attribute(program, "sys", {"executable"}):
        if not flags:
            return "current"
        if isolated:
            return "unknown"
    if (sys.platform == "darwin" and isinstance(program, ast.Constant)
            and program.value == "/usr/bin/python3" and isolated):
        return "system"


def check_probe(source):
    try:
        body = ast.parse(source).body
    except (SyntaxError, ValueError, RecursionError):
        return  # Keep existing execution diagnostics for invalid source.
    imports = set()
    for stmt in body:
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
            continue
        if not isinstance(stmt, ast.Import):
            break
        if any(alias.asname for alias in stmt.names):
            return
        imports.update(alias.name for alias in stmt.names)
    else:
        return
    if not {"sys", "subprocess"} <= imports or not isinstance(stmt, ast.If):
        return
    test = stmt.test
    if not isinstance(test, ast.Compare) or len(test.ops) != 1 or not isinstance(test.ops[0], (ast.Eq, ast.NotEq)):
        return
    value, path = test.left, test.comparators[0]
    if isinstance(value, ast.Constant):
        path, value = value, path
    absolute = posixpath.isabs if sys.platform == "darwin" else os.path.isabs
    if not (isinstance(path, ast.Constant) and isinstance(path.value, str) and absolute(path.value)
            and _attribute(value, "sys", {"executable"})):
        return

    def branch(identity):
        return (identity == path.value) == isinstance(test.ops[0], ast.Eq)

    arm = stmt.body if branch(sys.executable) else stmt.orelse
    kind = arm and _launch(arm[0])
    if not kind:
        return
    identity = None
    if kind == "system":
        identity = _system_identity()
    elif kind == "current":
        identity = sys.executable
    if identity and branch(identity) != branch(sys.executable):
        return
    reason = "解释器路径判断可能反复启动自身" if identity else "子解释器身份待核，无法排除重复启动"
    raise ValueError(
        f"第四阶段探针第{arm[0].lineno}行未启动：{reason}。"
        "请以显式子参数区分角色并让子分支直接结束，或改用单独的子脚本。"
    )
