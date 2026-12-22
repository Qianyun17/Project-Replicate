"""Trusted host entry for a project-scoped native development order."""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

import intake
import native_route
import project
import readonly_host
import receipt
import stage
import verified


class DevelopmentSession(readonly_host.Session):
    def call(self, method, **params):
        if method == "thread/start":
            params["ephemeral"] = True
        if method == "turn/start":
            params.setdefault("outputSchema", readonly_host.RESULT)
        self.serial += 1
        self.write(dict(id=self.serial, method=method, params=params))
        deadline = time.monotonic() + 45
        while True:
            message = self.next_message(deadline)
            if message.get("id") == self.serial:
                if "error" in message:
                    raise ValueError(f"原生 {method} 未成功，先查回本单")
                return message["result"]
            if message.get("method") in ("item/completed", "turn/completed"):
                self.events.append(message)


@contextmanager
def connect(root, logs, installation):
    binary = shutil.which("codex")
    stage.require(binary and not any(Path(binary).resolve().is_relative_to(p) for p in (root, installation)),
                  "须使用受信原生 Codex")
    with subprocess.Popen(
        [binary, "app-server", "--stdio", "--log-dir", str(logs)], cwd=root,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
    ) as process:
        try:
            yield DevelopmentSession(process)
        finally:
            process.stdin.close()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=5)


def collect_artifacts(workspace, names):
    artifacts = {}
    for name in names:
        rel = Path(name)
        stage.require(not rel.is_absolute() and not rel.anchor and ".." not in rel.parts
                      and all(not part.startswith(".") for part in rel.parts),
                      "产物须为本单允许的相对文件")
        path = workspace / rel
        project.safe(path)
        if path.is_file() and 0 < path.stat().st_size <= 32 * 1024 * 1024:
            artifacts[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return artifacts


def run(rae, name, prompt, *, trusted_read):
    """Request one native isolated write. A return leaves adoption to the controller."""
    stage.require(Path.cwd() == rae.ROOT and isinstance(prompt, str) and 0 < len(prompt) <= 48_000
                  and prompt.strip(), "须在专用安装根提交本单已核的文字任务")
    p = project.folder(name)

    def current():
        with rae.single_writer(readonly=True):
            method = rae.release()
            installed, generation = rae.installation_state()
            stage.require(installed.get("方法") == method and installed.get("安装代号") == generation,
                          "须先核同版正式安装")
            holds = Path(stage.BOARD_HOLDS)
            project.safe(holds)
            files = stage.snapshot(p)
            records, _ = verified.judge(files)
            target = verified.target(files)
            stage.require(len(records) in (4, 5) and target["名称"] == name and not stage.held(files)
                          and not stage.paused(name, stage.paused_projects(holds.read_bytes()))
                          and not intake.withdrawal(files), "本项目的开发阶段、目标或停撤待核")
            return dict(action="workspace-write", project=name, root=str(rae.ROOT),
                        method=method, installation=receipt.installation_id(),
                        snapshot=stage.digest(files), stage=len(records), prompt=stage.digest(prompt))

    context = current()

    def read():
        grant = trusted_read(context.copy())
        stage.require(type(grant) is dict and grant.get("context") == context
                      and grant.get("sole_writer") is True and grant.get("withdrawn") is False
                      and grant.get("in_flight") is False
                      and type(grant.get("expires")) is int and time.time() < grant["expires"]
                      and all(isinstance(grant.get(k), str) and grant[k].strip()
                              for k in ("owner", "turn", "order", "workspace", "custody"))
                      and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", grant["order"]),
                      "本单的原生委托、停撤或唯一写者待核")
        return grant

    grant = read()
    pin = stage.digest(grant)
    workspace = Path(grant["workspace"])
    custody = Path(grant["custody"])
    stage.require(all(path.is_absolute() and path.is_dir() and path.resolve(strict=True) == path
                      for path in (workspace, custody))
                  and not any(a.is_relative_to(b) for a, b in (
                      (workspace, custody), (custody, workspace), (workspace, rae.ROOT), (rae.ROOT, workspace),
                  )), "写根、项目安装与派收保管目录须分别隔离")
    artifacts = grant.get("artifacts")
    stage.require(type(artifacts) is list and artifacts and all(type(item) is str and item for item in artifacts)
                  and len(artifacts) == len(set(artifacts)) and grant.get("level") in native_route.policy.LEVELS,
                  "须明确任务难度与交回文件")
    collect_artifacts(workspace, artifacts)

    def confirm():
        return current() == context and stage.digest(read()) == pin

    stage.require(confirm(), "本单授权或阶段已变化")
    order = grant["order"]
    journal = custody / (order + ".jsonl")
    with journal.open("x", encoding="utf-8") as ledger:
        def log(event, **row):
            ledger.write(json.dumps(dict(event=event, **row), ensure_ascii=False) + "\n")
            ledger.flush()
            os.fsync(ledger.fileno())
            return True

        def reserve(assignment):
            with (custody / (order + ".pending")).open("x", encoding="ascii") as marker:
                marker.write(assignment["promptSha256"] + "\n")
                marker.flush()
                os.fsync(marker.fileno())
            return log("reserved", **assignment)

        def authorize(assignment):
            return assignment["cwd"] == str(workspace) and assignment["owner"] == controller and confirm()

        received = {}

        def receive(assignment):
            log("active", child=assignment["child"], turn=assignment["turn"])
            event, response = host.wait(assignment["child"], assignment["turn"])
            fresh = collect_artifacts(workspace, artifacts)
            ok = bool(response and response.get("status") == "done" and len(fresh) == len(artifacts))
            received.update(fresh)
            log("artifact-receipt", child=assignment["child"], turn=assignment["turn"],
                artifacts=fresh, received=ok)
            return event, ok

        def record(owner, assignment, event):
            log("terminal", receipt=assignment, terminal=event["turn"]["status"])
            return confirm()

        def decide(owner, previous):
            if previous is not None:
                return None
            return "code", grant["level"], (
                "仅在当前独占目录内工作。按本单任务返回 JSON status（done 或 failed）和 answer。\n" + prompt
            )

        log("order", context=context, owner=grant["owner"], turn=grant["turn"], order=order)
        try:
            with connect(workspace, custody / (order + "-native-logs"), rae.ROOT) as host:
                stage.require(confirm(), "建原生会话前授权或阶段已变")
                controller = native_route.start(host.call, workspace)
                result = native_route.run(
                    host.call, workspace, controller, mode=native_route.WORKSPACE_WRITE,
                    authorize=authorize, decide=decide, reserve=reserve, receive=receive, record=record,
                )
        except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
            log("stopped", error=type(error).__name__)
            raise
        return dict(status=result["status"], project=name, order=order, artifacts=received, native=result)
