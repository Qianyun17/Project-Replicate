"""Bind the formal project stage to the reusable native write host."""

from pathlib import Path
import time

import intake
import project
import receipt
import stage
import verified
import write_host


def run(rae, name, prompt, *, trusted_read, host):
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
                              for k in ("owner", "turn", "order", "workspace", "custody")),
                      "本单的原生委托、停撤或唯一写者待核")
        return grant

    grant = read()
    pin = stage.digest(grant)
    workspace = Path(grant["workspace"])
    stage.require(workspace.is_absolute() and workspace.is_dir() and workspace.resolve(strict=True) == workspace
                  and not workspace.is_relative_to(rae.ROOT) and not rae.ROOT.is_relative_to(workspace),
                  "执行写根须独立于正式安装")
    owner = grant["owner"]
    card = write_host.Card(order=grant["order"], target=name, card_sha256=context["snapshot"],
                           workspace=workspace, task="code", level=grant["level"], prompt=prompt,
                           outputs=tuple(grant["artifacts"]))
    bound = write_host.binding(card)
    custody = Path(grant["custody"])
    stage.require(not (custody / ("order-" + card.order)).exists(), "该原订单已有占位，查原件，不重派")
    stage.require(not any(workspace.iterdir()), "正式派发须使用新空独占写根")

    def confirm():
        return current() == context and stage.digest(read()) == pin

    def authorize(step, request):
        return request["binding"] == bound and request["owner"] == owner and confirm()

    def accept(current_card, assignment, delivery):
        return (current_card == card and assignment["owner"] == owner and confirm()
                and [item["path"] for item in delivery] == list(card.outputs))

    result = write_host.run(card, custody=custody, host=host, owner=owner,
                            authorize=authorize, accept=accept)
    if result["status"] == "returned":
        stage.require(confirm() and write_host.verify_delivery(card, result), "点收前项目或交付文件已变")
    return result
