"""Project Replicate tool dispatch for the current trusted operator."""
import argparse
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BUILD = ROOT / ".agents/skills/rae-app-build/scripts"
CONFIG = ROOT / "00 工作台/系统配置"
sys.path.insert(0, str(HERE))

from dispatch import flow


def scope_for(project_name, phase, inputs):
    """Re-use official setup, stop, project identity, and current phase checks."""
    sys.path[:0] = [str(CONFIG), str(BUILD)]
    import intake
    import project
    import rae
    import stage
    import verified

    method = rae.release()
    installed, generation = rae.installation_state()
    if installed.get("方法") != method or generation != installed.get("安装代号"):
        raise flow.Denied("current_setup_required")
    project_root = ROOT / project.folder(project_name)
    if not project_root.is_dir():
        raise flow.Denied("active_project_required")

    def optional(name):
        try:
            return flow.read_file(project_root, name, 512000)
        except FileNotFoundError:
            return b""

    def inspect():
        if rae.release() != method or rae.installation_state()[0] != installed:
            raise flow.Denied("installation_changed")
        holds = stage.paused_projects(flow.read_file(ROOT, stage.BOARD_HOLDS, 512000))
        if stage.paused(project_name, holds):
            raise flow.Denied("paused")
        note = optional(intake.NOTE).decode("utf-8")
        hold = project_root / stage.HOLD
        flow.safe(hold)
        if hold.exists() or stage.held({intake.NOTE: note}) or intake.withdrawal({intake.NOTE: note}):
            raise flow.Denied("stop_review_required")
        target = verified.target({verified.TARGET: flow.read_file(project_root, verified.TARGET, 512000)})
        if target["名称"] != project_name:
            raise flow.Denied("target_mismatch")
        state = optional(stage.STATE)
        records = json.loads(state).get("完成") if state else []
        if (type(records) is not list or len(records) > 7
                or any(row["阶段"] != number or not re.fullmatch(r"[a-f0-9]{64}", row["摘要"])
                       for number, row in enumerate(records, 1))):
            raise flow.Denied("invalid_stage_record")
        snapshot_pin = flow.sha(state)
        if phase is not None:
            with rae.single_writer(readonly=True):
                files = stage.snapshot(project_root)
                effective, _ = verified.judge(files)
            if (stage.raw(files.get(stage.STATE, b"")) != state
                    or verified.target(files) != target
                    or stage.held(files) or intake.withdrawal(files)
                    or effective != records):
                raise flow.Denied("effective_stage_changed")
            snapshot_pin = stage.digest(files)
        level = len(records)
        if ((phase == "research" and level > 2)
                or (phase == "development" and level < 4)
                or (phase == "acceptance" and level < 5)):
            raise flow.Denied("stage_mismatch")
        return (flow.sha(flow.encode([str(project_root), method, generation, target])), snapshot_pin)

    identity, state = inspect()
    evidence = ROOT / ".local/tool-flow" / identity
    allowed = frozenset(inputs)

    def current():
        checked, later = inspect()
        if later != state:
            raise flow.Denied("stage_changed")
        return checked

    return flow.Scope(project_root, identity, evidence, allowed,
                      stage_pin=state if phase is not None else "", phase=phase), current


def emit(record):
    print(json.dumps(record, ensure_ascii=False, allow_nan=False))
    successful = {"planned", "inventory", "no_match", "verified_result",
                  "reference_verified", "observation_ready", "observations_ready"}
    if record["status"] == "verified_difference":
        return 1
    return 0 if record["status"] in successful else 2


def unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise flow.Denied("duplicate_task_field")
        value[key] = item
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("inventory", "plan", "run", "verify-use",
                                           "read-observation", "observe-features"))
    parser.add_argument("project", nargs="?")
    parser.add_argument("--allow-read", action="append", default=[])
    parser.add_argument("--expect-plan")
    parser.add_argument("--expect-snapshot")
    parser.add_argument("--node", nargs=2, metavar=("ABSOLUTE_PATH", "SHA256"))
    parser.add_argument("--chrome", nargs=2, metavar=("ABSOLUTE_PATH", "SHA256"))
    parser.add_argument("--loopback-url")
    parser.add_argument("--receipt")
    parser.add_argument("--receipt-sha256")
    parser.add_argument("--phase", choices=flow.PHASES)
    parser.add_argument("--feature")
    parser.add_argument("--field", action="append", default=[])
    parser.add_argument("--downstream")
    args = parser.parse_args()
    if args.action == "inventory":
        return emit(dict(status="inventory", inventory=flow.inventory(), attempted=False))

    os.chdir(ROOT)
    try:
        if args.action == "verify-use":
            scope, current = scope_for(args.project, None, args.allow_read)
            return emit(flow.verify_use(scope, args.receipt, args.downstream, args.field,
                                        authorize=lambda binding, *_: current() == binding))
        if args.action == "read-observation":
            scope, current = scope_for(args.project, args.phase, args.allow_read)
            return emit(flow.read_observation(
                scope, args.receipt, phase=args.phase, feature=args.feature,
                receipt_sha256=args.receipt_sha256, authorize=lambda binding, *_: current() == binding,
            ))
        request_bytes = sys.stdin.buffer.read(64001)
        if len(request_bytes) > 64000:
            raise flow.Denied("task_too_large")
        request = json.loads(request_bytes, object_pairs_hook=unique)
        observing = args.action == "observe-features"
        if observing and (args.phase is None or not re.fullmatch("[a-f0-9]{64}", args.expect_snapshot or "")):
            raise flow.Denied("verified_stage_required")
        scope, current = scope_for(args.project, args.phase if observing else request["phase"], args.allow_read)
        if observing and scope.stage_pin != args.expect_snapshot:
            raise flow.Denied("stage_changed")
        if args.action == "plan":
            return emit(flow.plan(scope, request, loopback_url=args.loopback_url))

        def authorize(binding, action, tool, pins):
            # The trusted operator invokes run using the pinned plan and independently
            # supplied exact input paths. The request has no grant or executable fields.
            if observing and action == "read_observation":
                return current() == binding
            has_pin = observing or re.fullmatch("[a-f0-9]{64}", args.expect_plan or "")
            return bool(has_pin and action in flow.ACTIONS
                        and tool not in flow.RESTRICTED and current() == binding)

        def authorize_loopback(binding, pin, url):
            approved_plan = (bool(re.fullmatch("[a-f0-9]{64}", pin)) if observing else pin == args.expect_plan)
            return binding == scope.binding and approved_plan and url == args.loopback_url

        for entry in (args.node, args.chrome):
            if entry and Path(entry[0]).resolve().is_relative_to(ROOT):
                raise flow.Denied("repository_runtime")
        if observing:
            return emit(flow.observe_features(scope, request, current=current, authorize=authorize,
                                              node=args.node, chrome=args.chrome, loopback_url=args.loopback_url,
                                              authorize_loopback=authorize_loopback))
        report = flow.run(scope, request, expected=args.expect_plan, current=current,
                          authorize=authorize, node=args.node, chrome=args.chrome,
                          loopback_url=args.loopback_url, authorize_loopback=authorize_loopback)
        if report["attempted"] and "receipt_sha256" in report:
            report["reference"] = "tool-flow:" + report["receipt_sha256"]
        return emit(report)
    except flow.Denied as exc:
        return emit(dict(status="denied", attempted=False, reason=str(exc)))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
        return emit(dict(status="scope_or_input_unverified", attempted=False, error=type(exc).__name__))


if __name__ == "__main__":
    sys.exit(main())
