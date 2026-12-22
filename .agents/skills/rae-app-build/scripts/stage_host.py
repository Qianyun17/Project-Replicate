"""Codex host wiring for the formal stage entry points.

The caller supplies trusted native lookups. This module has no command-line
entry that can grant itself authority from arguments or a project file.
"""

from pathlib import Path
import re

import native_route
import project
import stage
import write_host


def dispatch(rae, name, *, workspace, custody, authorize):
    """Read the current native order and run dispatch-write from the project card."""
    stage.require(Path.cwd() == rae.ROOT and callable(authorize), "须从受信宿主办理正式派发")
    root, journal = Path(workspace), Path(custody)
    project.safe(root)
    project.safe(journal)
    stage.require(all(path.is_absolute() and path.is_dir() and path.resolve(strict=True) == path
                      for path in (root, journal))
                  and not any(a.is_relative_to(b) for a, b in (
                      (root, journal), (journal, root), (root, rae.ROOT), (rae.ROOT, root),
                  )), "写根、正式安装和外置保管目录须分别隔离")
    initial = dict(action="open-write-host", project=name, root=str(rae.ROOT),
                   workspace=str(root), custody=str(journal))
    approval = authorize(initial.copy())
    stage.require(type(approval) is dict and approval.get("context") == initial
                  and approval.get("allowed") is True
                  and isinstance(approval.get("order"), str)
                  and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", approval["order"]),
                  "原生派发订单待核，先查原件")
    order = approval["order"]
    stage.require(not (journal / ("order-" + order)).exists(), "该原订单已有占位，查原件，不重派")
    stage.require(not any(root.iterdir()), "正式派发须使用新空独占写根")
    with write_host.connect(root, custody=journal) as host:
        owner = native_route.start(host.call, root)

        def read(context):
            grant = authorize(dict(initial, action="read-write-grant", context=context,
                                   controller=owner, order=order))
            stage.require(type(grant) is dict and grant.get("owner") == owner and grant.get("order") == order
                          and grant.get("workspace") == str(root) and grant.get("custody") == str(journal),
                          "原生写派授权与订单或写根不符")
            return grant

        return rae.main(["dispatch-write", name], read_development=read, development_host=host)


def verify(rae, name, *, authorize_tools, fix=None):
    """Run the formal phase using the host's independently approved tool access."""
    stage.require(callable(authorize_tools), "工具验收须由受信宿主核授权")
    args = ["run", name]
    if fix:
        args.extend(("--fix", fix))
    return rae.main(args, read_tools=authorize_tools)
