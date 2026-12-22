"""Host-approved native write orders with external, exclusive custody."""
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import time

import model_route
import native_route
import project
import readonly_host
from verified_return import identity, read_pinned


@dataclass(frozen=True)
class Card:
    order: str
    target: str
    card_sha256: str
    workspace: Path
    task: str
    level: str
    prompt: str
    outputs: tuple[str, ...]


def _directory(path):
    path = Path(path)
    project.safe(path)
    if not path.is_absolute() or path.resolve(strict=True) != path or not path.is_dir():
        raise ValueError("须使用规范的物理目录")
    identity(path, folder=True)
    return path


def _custody(custody, root):
    custody = _directory(custody)
    installation = Path(__file__).resolve().parents[4]
    if any(custody.is_relative_to(path) or path.is_relative_to(custody)
           for path in (root, installation)):
        raise ValueError("订单保管目录须独立于安装和执行工作根")
    return custody


def _order_id(order):
    if not isinstance(order, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", order):
        raise ValueError("须提供稳定的原订单编号")
    return order


def _output_path(value):
    path = PurePosixPath(value)
    if (not value or value != path.as_posix() or path.is_absolute() or
            any(part == ".." or part.endswith((" ", ".")) or PureWindowsPath(part).is_reserved()
                for part in path.parts) or not path.parts or re.search(r'[\\:*?"<>|\x00-\x1f]', value)):
        raise ValueError("交付路径须为工作根下明确的相对文件路径")
    return path


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _sync_directory(path):
    if os.name != "nt":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def binding(card):
    """Give the trusted authorizer a stable digest to pin from the approved card."""
    _order_id(card.order)
    root = Path(card.workspace)
    if (not root.is_absolute() or ".." in root.parts or not re.fullmatch(r"[0-9a-f]{64}", card.card_sha256) or not card.target.strip()
            or card.task not in model_route.TASKS or card.task == "controller"
            or card.level not in model_route.LEVELS or not card.prompt.strip()):
        raise ValueError("须提供完整的已核任务卡及执行指令")
    if (type(card.outputs) is not tuple or not card.outputs
            or len({path.casefold() for path in card.outputs}) != len(card.outputs)):
        raise ValueError("须提供唯一且有序的交付文件清单")
    outputs = [_output_path(name).as_posix() for name in card.outputs]
    data = {"order": card.order, "target": card.target, "card_sha256": card.card_sha256,
            "workspace": str(root), "task": card.task, "level": card.level,
            "prompt_sha256": _sha(card.prompt.encode("utf8")), "outputs": outputs}
    data["order_sha256"] = _sha(json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf8"))
    return data


class WriteSession(readonly_host.Session):
    sandbox_modes = (native_route.READ_ONLY, native_route.WORKSPACE_WRITE)


def connect(workspace, *, custody):
    """Open the supported native transport after the external host has authorized it."""
    root = _directory(workspace)
    logs = _custody(custody, root) / "native-logs"
    project.safe(logs)
    return readonly_host.connect(root, session_type=WriteSession, log_dir=logs)


def _delivery(card):
    files = []
    root = _directory(card.workspace)
    for name in card.outputs:
        path = root / _output_path(name)
        project.safe(path)
        # The platform sandbox bounds the writer; these checks pin the bytes we receive.
        if path.resolve(strict=True) != path:
            raise ValueError("交付路径已变或被重定向")
        for parent in path.parents:
            identity(parent, folder=True)
            if parent == root:
                break
        raw, _ = read_pinned(path)
        files.append({"path": name, "sha256": _sha(raw), "size": len(raw)})
    return files


def verify_delivery(card, receipt):
    """Read the delivered bytes again against the exact order and frozen manifest."""
    if (receipt.get("status") != "returned" or receipt.get("binding") != binding(card)
            or _delivery(card) != receipt.get("delivery")):
        raise ValueError("交付范围或文件已变，核原订单")
    return True


def read_order(custody, card):
    """Inspect the original reservation and events without sending or repairing anything."""
    bound = binding(card)
    folder = _directory(_custody(custody, Path(bound["workspace"])) / ("order-" + card.order))
    raw, _ = read_pinned(folder / "receipts.jsonl")
    rows = [json.loads(line, object_pairs_hook=project.unique) for line in raw.splitlines()]
    if (not raw.endswith(b"\n") or not rows or rows[0].get("event") != "opened"
            or rows[0].get("binding") != bound):
        raise ValueError("原订单账不完整或任务卡已变")
    return rows


def run(card, *, custody, host, owner, authorize, accept, review=None):
    """Dispatch a checked card through native_route and persist the original order.

    authorize(step, request) rechecks the external grant and unique writer for
    the precise binding. accept(card, assignment, delivery) independently
    checks the matched artifacts. review(card, outcome) can explicitly allow a
    retry of the same pinned card after the prior terminal is recorded.
    """
    if not all(map(callable, (authorize, accept))) or not isinstance(owner, str) or not owner.strip():
        raise ValueError("缺受托原中控、授权或独立交付核对入口")
    bound = binding(card)
    root = _directory(bound["workspace"])
    custody = _custody(custody, root)
    root_id = identity(root, folder=True)[:2]
    custody_id = identity(custody, folder=True)[:2]
    folder = custody / ("order-" + card.order)
    try:
        folder.mkdir(mode=0o700)
    except FileExistsError:
        raise ValueError("该原订单已有占位，查原件，不重派") from None

    ledger = folder / "receipts.jsonl"
    with ledger.open("x", encoding="utf8") as stream:
        folder_id = identity(folder, folder=True)[:2]
        ledger_id = identity(ledger, info=os.fstat(stream.fileno()))[:2]
        checks = ((root, root_id), (custody, custody_id), (folder, folder_id))
        _sync_directory(folder)
        _sync_directory(custody)

        def check_paths():
            if (any(identity(path, folder=True)[:2] != expected for path, expected in checks)
                    or identity(ledger)[:2] != ledger_id):
                raise ValueError("工作根或外置保管位置已变，查原单")

        def log(kind, **fields):
            check_paths()
            stream.write(json.dumps({"event": kind, "time_ns": time.time_ns(), **fields},
                                    ensure_ascii=False, allow_nan=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
            return True

        def allowed(step, assignment=None):
            check_paths()
            granted = authorize(step, deepcopy({"owner": owner, "binding": bound,
                                                 "assignment": assignment})) is True
            log("authority", step=step, child=(assignment or {}).get("child"), granted=granted)
            return granted

        def writer_allowed(assignment):
            if assignment["mode"] != native_route.WORKSPACE_WRITE or assignment["cwd"] != str(root):
                raise ValueError("写入范围与任务卡不符")
            return allowed("before-send" if "child" in assignment else "before-writer-start", assignment)

        reserved = set()
        delivered = {}

        def reserve(assignment):
            child = assignment["child"]
            if child in reserved or assignment.get("promptSha256") != bound["prompt_sha256"]:
                raise ValueError("执行会话或发送正文与原任务卡不符")
            log("pending", assignment=assignment)
            reserved.add(child)
            return True

        def decide(original, previous):
            if previous is not None:
                approved = review is not None and review(card, deepcopy(previous)) is True
                log("owner-review", owner=original, turn=previous["turn"], retry=approved)
                if not approved:
                    return None
            return card.task, card.level, card.prompt

        def receive(assignment):
            child, turn = assignment["child"], assignment["turn"]
            log("active", child=child, turn=turn)
            event, response = host.wait(child, turn)
            terminal = event.get("turn", {})
            if (event.get("threadId") != child or terminal.get("id") != turn
                    or terminal.get("status") not in ("completed", "failed")):
                raise ValueError("原生终件未对应本订单，查原单，不重派")
            if terminal["status"] == "failed":
                return event, False
            if terminal.get("error") or not isinstance(response, dict) or response.get("status") not in ("done", "failed"):
                raise ValueError("原生完成回件状态不明，查原单，不重派")
            if response["status"] == "failed":
                return event, False
            try:
                files = _delivery(card)
            except FileNotFoundError:
                log("delivery-missing", child=child, turn=turn)
                return event, False
            accepted = accept(card, deepcopy(assignment), deepcopy(files))
            if type(accepted) is not bool or files != _delivery(card):
                raise ValueError("交付判断不明确或文件已变，查原单，不重派")
            log("delivery", child=child, turn=turn, files=files, accepted=accepted)
            if accepted:
                delivered[turn] = files
            return event, accepted

        def record(original, outcome, event):
            files = delivered.get(outcome["turn"])
            if outcome["status"] == "returned" and (files is None or _delivery(card) != files):
                raise ValueError("回交前交付文件已变，查原单")
            return log("terminal", owner=original, outcome=outcome, delivery=files)

        log("opened", owner=owner, binding=bound)
        try:
            if not allowed("before-order"):
                raise ValueError("现时订单授权未核实")
            result = native_route.run(host.call, root, owner, decide=decide, reserve=reserve, receive=receive,
                                      record=record, mode=native_route.WORKSPACE_WRITE, authorize=writer_allowed)
        except readonly_host.NativeRPCError as error:
            log("native-rpc-error", method=error.method, code=error.code)
            raise
        except readonly_host.NativeStop as error:
            log("native-stopped", reason=error.reason)
            raise
        except (OSError, ValueError) as error:
            log("stopped", error=type(error).__name__)
            raise
        receipt = {"binding": bound, "status": result["status"] if result else "stopped",
                   "outcome": result, "delivery": delivered.get(result["turn"]) if result else None}
        log("completion", receipt=receipt)
        return receipt
