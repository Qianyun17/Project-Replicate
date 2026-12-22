"""Select one task-appropriate operation and retain its evidence for review."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
from urllib.parse import urlsplit

from .selection import select
from .supervision import _export_tool, check_receipt

LIMIT = 12 * 1024 * 1024
RESTRICTED = {18, 26}
EXPORTS = {62: "pillow", 65: "pymupdf", 66: "openpyxl", 67: "python-pptx"}
ACTIONS = {"compare", "node_syntax", "web_download", "host"}
PHASES = ("research", "development", "acceptance")
OBSERVED_RESULTS = ("verified_result", "verified_difference")
RULES = Path(__file__).with_name("contracts.json")


class Denied(ValueError):
    """The current scope cannot authorize this operation."""


class MissingDependency(ValueError):
    """A selected operation has no usable dependency in this environment."""


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")


def safe(path):
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise Denied("symlink")


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def _open_scoped(root, name, flags):
    if os.open not in os.supports_dir_fd or not hasattr(os, "O_NOFOLLOW"):
        return os.open(root / name, flags)
    parts = name.split("/")
    dir_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directory = os.open(root, dir_flags)
    try:
        for part in parts[:-1]:
            child = os.open(part, dir_flags, dir_fd=directory)
            os.close(directory)
            directory = child
        return os.open(parts[-1], flags, dir_fd=directory)
    finally:
        os.close(directory)


def read_file(root, name, limit=LIMIT, *, empty=False):
    """Read a bounded regular file from the current, already scoped root."""
    if (type(name) is not str or not name or "\\" in name or ":" in name
            or any(part in ("", ".", "..") for part in name.split("/"))):
        raise Denied("relative_path_required")
    path = root / name
    safe(path)
    if not path.resolve().is_relative_to(root.resolve()):
        raise Denied("outside_scope")
    before = path.stat()
    if not stat.S_ISREG(before.st_mode) or not (0 if empty else 1) <= before.st_size <= limit:
        raise Denied("file_type_or_size")
    path_identity = _identity(before)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    with os.fdopen(_open_scoped(root, name, flags), "rb") as handle:
        actual = os.fstat(handle.fileno())
        handle_identity = _identity(actual)
        # Windows path and handle ctime can describe different events.
        common = slice(None, -1 if os.name == "nt" else None)
        if actual.st_nlink != 1 or handle_identity[common] != path_identity[common]:
            raise Denied("changing_input")
        data = handle.read(limit + 1)
        if _identity(os.fstat(handle.fileno())) != handle_identity:
            raise Denied("changing_input")
    safe(path)
    if len(data) != before.st_size or _identity(path.stat()) != path_identity:
        raise Denied("changing_input")
    return data


def inventory():
    cards = json.loads(RULES.read_bytes())
    result = {}
    local = {34: "node_syntax", 53: "web_download", **dict.fromkeys(EXPORTS, "compare")}
    for number, card in cards.items():
        key = int(number)
        if key in RESTRICTED:
            capability = "restricted"
        elif key in EXPORTS:
            capability = "compare"
        elif card.get("mode") == "native":
            capability = "native_receipt"
        else:
            capability = "host_required"
        result[key] = dict(name=card["name"], capability=capability, local_action=local.get(key))
    return result


@dataclass(frozen=True)
class Scope:
    root: Path
    binding: str
    evidence: Path
    allowed: frozenset
    stage_pin: str = ""
    phase: str | None = None


@dataclass(frozen=True)
class HostOperation:
    """Callbacks owned by the trusted caller, with a dependency and result check."""
    check: object
    invoke: object
    verify: object


def _infer_action(question, suffixes):
    """Match a requested observation to a supported local operation."""
    if (len(suffixes) == 2 and suffixes[0] == suffixes[1]
            and re.search(r"对照|比对|比较|差异|\b(?:compare|difference)\b", question, re.I)):
        try:
            _export_tool(suffixes[0])
        except KeyError:
            pass
        else:
            return "compare"
    if suffixes in ((".mjs",), (".cjs",)) and re.search(r"语法|\bsyntax\b", question, re.I):
        return "node_syntax"
    if suffixes == (".html",) and re.search(r"下载|\bdownload\b", question, re.I):
        return "web_download"
    return "host"


def plan(scope, request, *, loopback_url=None):
    if (type(request) is not dict
            or set(request) - {"phase", "feature", "question", "action", "inputs", "args", "previous"}
            or request.get("phase") not in PHASES
            or type(request.get("feature")) is not str
            or not re.fullmatch(r"F[0-9]{3,}|入口盘点", request["feature"])
            or type(request.get("question")) is not str
            or not 0 < len(request["question"]) <= 4000
            or ("action" in request and
                (type(request["action"]) is not str or request["action"] not in ACTIONS))
            or type(request.get("inputs")) is not list
            or len(request["inputs"]) > 16
            or type(request.get("args", {})) is not dict):
        raise Denied("invalid_task")
    previous = request.get("previous")
    if previous is not None and (type(previous) is not str or not re.fullmatch("[a-f0-9]{64}", previous)):
        raise Denied("invalid_previous_attempt")

    names = []
    for item in request["inputs"]:
        if (type(item) is not dict or set(item) != {"path", "sha256"}
                or type(item["path"]) is not str or item["path"] not in scope.allowed
                or type(item["sha256"]) is not str or not re.fullmatch("[a-f0-9]{64}", item["sha256"])):
            raise Denied("input_not_authorized")
        names.append(item["path"])
    if len(set(names)) != len(names):
        raise Denied("duplicate_inputs")

    suffixes = tuple(Path(name).suffix.lower() for name in names)
    automatic = "action" not in request
    action = _infer_action(request["question"], suffixes) if automatic else request["action"]
    if loopback_url is not None:
        if action != "web_download" or type(loopback_url) is not str or len(loopback_url) > 1024:
            raise Denied("invalid_loopback_url")
        url = urlsplit(loopback_url)
        if (url.scheme != "http" or not re.fullmatch(r"127\.0\.0\.1:[0-9]{1,5}", url.netloc)
                or url.query or url.fragment or not url.path.startswith("/")
                or not 1 <= int(url.netloc.rsplit(":", 1)[1]) <= 65535
                or any(char.isspace() or ord(char) < 32 or char in "\\?#" for char in loopback_url)):
            raise Denied("invalid_loopback_url")

    args = request.get("args", {})
    if action != "web_download" and args:
        raise Denied("unsupported_arguments")
    browser_fields = {"field", "button", "value"}
    missing_browser_fields = browser_fields - set(args)
    if action == "web_download" and (
        set(args) - browser_fields - {"convert", "output"}
        or any(type(value) is not str or not 0 < len(value) <= 200 for value in args.values())
        or (not automatic and missing_browser_fields)
    ):
        raise Denied("invalid_browser_arguments")

    catalog = inventory()
    # Filename hints alone are suitable for advice. An automatic host call
    # also needs a match to the caller's question.
    selected = select(request["question"], names=() if automatic else names)
    candidates = {row["id"]: row["reason"] for row in selected}
    if action == "compare" and len(names) == 2:
        suffix = Path(names[0]).suffix.lower()
        if suffix == Path(names[1]).suffix.lower():
            try:
                candidates = {_export_tool(suffix): "同格式导出及实际对照需求"}
            except KeyError:
                candidates = {}
        else:
            candidates = {}
    elif action == "node_syntax":
        candidates = ({34: "本方 JavaScript 语法诊断"} if len(names) == 1
                      and Path(names[0]).suffix.lower() in (".mjs", ".cjs") else {})
    elif action == "web_download":
        candidates = ({53: "本方受控 HTML 的点击、下载及重开"} if len(names) == 1
                      and Path(names[0]).suffix.lower() == ".html" else {})
    elif action != "host":
        candidates = {}

    if request["phase"] == "research" and action == "node_syntax":
        candidates = {}
    for row_id, row in catalog.items():
        row["applicable"] = row_id in candidates
        if row_id in candidates:
            row["reason"] = candidates[row_id]
    material = [scope.binding, request, list(candidates)]
    if automatic:
        material.append(action)
    if loopback_url is not None:
        material.append(loopback_url)
    if scope.stage_pin:
        material.append(scope.stage_pin)
    pin = sha(encode(material))
    status = "planned" if candidates else "no_match"
    proposal = dict(status=status, attempted=False, plan=pin, action=action,
                    candidates=list(candidates), inventory=catalog)
    if action == "web_download" and missing_browser_fields:
        proposal.update(status="input_required", missing=sorted(missing_browser_fields))
    if loopback_url is not None:
        proposal["loopback_url"] = loopback_url
    return proposal


def report_file(scope, pin):
    return scope.evidence / pin / "result.json"


@dataclass(frozen=True)
class Replacement:
    binding: str
    previous: str
    previous_receipt_sha256: str
    next_plan: str
    next_tool: int
    inputs: tuple


@dataclass(frozen=True)
class ReplacementDecision:
    """A trusted controller's current decision, backed by an effect-check record."""
    replacement: Replacement
    effect: str
    evidence_sha256: str
    safe_to_replace: bool


def _previous_receipt(scope, previous):
    try:
        return read_file(scope.evidence, f"{previous}/result.json")
    except (OSError, ValueError) as exc:
        raise Denied("previous_attempt_unavailable") from exc


def _predecessor(scope, previous, attempt, review_replacement):
    raw = _previous_receipt(scope, previous)
    try:
        row = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise Denied("previous_attempt_unavailable") from exc
    if (type(row) is not dict or previous != row.get("plan") or row.get("binding") != scope.binding
            or type(row.get("attempted")) is not bool
            or (row.get("tool") == attempt["tool"] and row["attempted"])
            or any(row.get(key) != attempt[key] for key in ("phase", "feature", "question"))):
        raise Denied("previous_attempt_not_eligible")
    status = row.get("status")
    if status == "denied" or row.get("error") == "PermissionError":
        raise Denied("previous_permission_denied")
    if status == "outcome_unknown":
        raise Denied("previous_outcome_needs_original_check")

    digest = sha(raw)
    record = dict(previous=previous, previous_receipt_sha256=digest)
    if not row["attempted"]:
        if status not in ("missing_dependency", "host_required", "failed", "invalid_result"):
            raise Denied("previous_attempt_not_eligible")
        return record
    if status not in ("failed", "invalid_result"):
        raise Denied("previous_attempt_not_eligible")
    if review_replacement is None:
        raise Denied("replacement_review_required")

    expected = Replacement(scope.binding, previous, digest, attempt["plan"], attempt["tool"],
                           tuple(attempt["inputs"]))
    try:
        decision = review_replacement(expected)
    except PermissionError as exc:
        raise Denied("replacement_review_denied") from exc
    except Exception as exc:
        raise Denied("replacement_review_unavailable") from exc
    if (type(decision) is not ReplacementDecision or decision.replacement != expected
            or decision.safe_to_replace is not True or decision.effect not in ("no_effect", "settled")
            or type(decision.evidence_sha256) is not str
            or not re.fullmatch("[a-f0-9]{64}", decision.evidence_sha256)):
        raise Denied("replacement_review_unconfirmed")
    return dict(record, replacement_review=dict(effect=decision.effect,
                                                evidence_sha256=decision.evidence_sha256))


def run(scope, request, *, expected, authorize, current, adapters=None, node=None, chrome=None,
        review_replacement=None, loopback_url=None, authorize_loopback=None):
    """Run once. Real HTTP requires authorize_loopback(binding, plan, url) before each GET."""
    try:
        proposal = plan(scope, request, loopback_url=loopback_url)
    except Denied as exc:
        return dict(status="denied", attempted=False, reason=str(exc))
    pin = proposal["plan"]
    report = dict(plan=pin, binding=scope.binding, phase=request["phase"], question=sha(request["question"].encode("utf-8")),
                  feature=request["feature"], attempted=False, adoption_verified=False,
                  next="controller_review")

    def result(status, **fields):
        return dict(report, status=status, **fields)

    if expected != pin:
        return result("stale_input")
    if proposal["status"] != "planned":
        fields = {"missing": proposal["missing"]} if "missing" in proposal else {}
        return result(proposal["status"], **fields)
    if loopback_url is not None and not callable(authorize_loopback):
        return result("denied", reason="loopback_authorization_required")
    hosts = adapters or {}
    action = proposal["action"]
    candidates = proposal["candidates"]
    if action == "host":
        available = [key for key in candidates if key in hosts]
        if len(available) > 1:
            return result("ambiguous", candidates=available)
        tool = (available or candidates)[0]
    else:
        tool = candidates[0]
    pins = tuple(item["sha256"] for item in request["inputs"])
    report.update(tool=tool, action=action, stage_pin=scope.stage_pin,
                  inputs=list(pins), input_paths=[item["path"] for item in request["inputs"]])

    def previous_current():
        if "previous" not in report:
            return True
        return sha(_previous_receipt(scope, report["previous"])) == report["previous_receipt_sha256"]

    def authorized_now():
        return (current() == scope.binding and authorize(scope.binding, action, tool, pins) is True
                and previous_current())

    def loopback_authorized_now(url):
        return (url == loopback_url and authorized_now()
                and authorize_loopback(scope.binding, pin, url) is True)

    try:
        if current() != scope.binding:
            return result("stale_input")
        if authorize(scope.binding, action, tool, pins) is not True:
            return result("denied")
        if request.get("previous"):
            report.update(_predecessor(scope, request["previous"], report, review_replacement))
        blobs = [read_file(scope.root, item["path"]) for item in request["inputs"]]
        if tuple(map(sha, blobs)) != pins:
            return result("stale_input")
        safe(scope.evidence)
        scope.evidence.mkdir(mode=0o700, parents=True, exist_ok=True)
        run_dir = scope.evidence / pin
        run_dir.mkdir(mode=0o700)
    except FileExistsError:
        return result("existing_attempt", next_step="check_original_result")
    except Denied as exc:
        return result("denied", reason=str(exc))
    except (OSError, ValueError):
        return result("stale_input")

    try:
        from . import local_tools

        if not authorized_now():
            final = result("stale_input")
        elif action == "compare":
            final = local_tools.compare_exports(tool, request, blobs, report, result)
        elif action == "node_syntax":
            final = local_tools.check_node(node, request, blobs[0], run_dir, report, result,
                                           scope=scope.root, authorized_now=authorized_now)
        elif action == "web_download" and (loopback_url is not None or 53 not in hosts):
            final = local_tools.browser_download(chrome, request["args"], blobs[0], run_dir, report,
                                                 result, scope=scope.root, authorized_now=authorized_now,
                                                 legacy=loopback_url is None and "action" in request
                                                 and len(request["args"]) == 3, loopback_url=loopback_url,
                                                 authorize_loopback=loopback_authorized_now)
        elif tool in hosts:
            operation = hosts[tool]
            version = operation.check()
            if type(version) is not str or not version or len(version) > 240:
                raise MissingDependency("host_dependency")
            report["dependency"] = version
            if not authorized_now():
                final = result("stale_input")
            else:
                report["attempted"] = True
                raw = operation.invoke(request, tuple(blobs), run_dir)
                if type(raw) is not bytes or not 0 < len(raw) <= 512000:
                    final = result("invalid_result")
                else:
                    artifact = run_dir / "host-receipt.bin"
                    with artifact.open("xb") as out:
                        out.write(raw)
                    report["artifacts"] = {artifact.name: sha(raw)}
                    detail = check_receipt(tool, raw) if inventory()[tool]["capability"] == "native_receipt" else None
                    origin = operation.verify(request, pins, raw, run_dir)
                    final = result("verified_result", detail=detail, observed=origin) if (
                        type(origin) is dict and origin and len(encode(origin)) <= 512000
                    ) else result("receipt_unverified", detail=detail)
        else:
            final = result("host_required")
        if (current() != scope.binding or not previous_current()
                or tuple(sha(read_file(scope.root, item["path"])) for item in request["inputs"]) != pins):
            final = result("stale_input", next_step="check_original_result")
    except Denied as exc:
        final = result("denied", reason=str(exc))
    except (MissingDependency, ImportError) as exc:
        final = result("missing_dependency", reason=str(exc) if isinstance(exc, MissingDependency) else exc.name)
    except (TimeoutError, subprocess.TimeoutExpired):
        final = result("outcome_unknown" if report["attempted"] else "missing_dependency",
                       next_step="check_original_result")
    except Exception as exc:
        status = ("outcome_unknown" if action in ("host", "web_download") and report["attempted"]
                  else "failed")
        final = result(status, error=type(exc).__name__)
    raw = encode(final) + b"\n"
    with report_file(scope, pin).open("xb") as out:
        out.write(raw)
    return dict(final, receipt_sha256=sha(raw))


def _artifacts_current(scope, pin, row):
    for name, expected in row.get("artifacts", {}).items():
        actual = read_file(scope.evidence, f"{pin}/{name}", 48 * 1024 * 1024, empty=True)
        if sha(actual) != expected:
            return False
    return True


def read_observation(scope, pin, *, feature, phase, receipt_sha256, authorize):
    """Return measured values for this phase and feature after checking live inputs and evidence.

    The caller supplies the digest retained from run and rechecks authority in
    authorize(binding, "read_observation", None, (plan, receipt_sha256)).
    """
    digests = (pin, receipt_sha256)
    if (not all(type(item) is str and re.fullmatch(r"[a-f0-9]{64}", item) for item in digests)
            or phase not in PHASES
            or type(feature) is not str or not re.fullmatch(r"F[0-9]{3,}|入口盘点", feature)):
        raise Denied("invalid_observation_request")

    def allowed():
        return authorize(scope.binding, "read_observation", None, digests) is True

    if not allowed():
        raise Denied("observation_not_authorized")

    try:
        raw = read_file(scope.evidence, f"{pin}/result.json")
        if sha(raw) != receipt_sha256:
            return dict(status="observation_unverified", reason="receipt_changed")
        row = json.loads(raw)
        if (row["binding"] != scope.binding or row["plan"] != pin
                or row["phase"] != phase or row["feature"] != feature
                or (scope.stage_pin and row["stage_pin"] != scope.stage_pin)):
            return dict(status="observation_unverified", reason="scope_mismatch")
        if row["status"] not in OBSERVED_RESULTS or row["attempted"] is not True:
            return dict(status="observation_unverified", reason=row["status"])
        paths = row["input_paths"]
        if (len(paths) != len(row["inputs"]) or not all(path in scope.allowed for path in paths)):
            raise Denied("observation_input_not_authorized")
        for path, expected in zip(paths, row["inputs"]):
            if sha(read_file(scope.root, path)) != expected:
                return dict(status="observation_unverified", reason="input_changed")
        if not _artifacts_current(scope, pin, row):
            return dict(status="observation_unverified", reason="artifact_changed")
        if row["action"] == "node_syntax":
            values = {key: row[key] for key in ("exit_code", "diagnostic", "scope")}
        else:
            values = row.get("observed", row.get("detail"))
        if type(values) is not dict or not values:
            return dict(status="observation_unverified", reason="no_measured_values")
        if row.get("download_artifact"):
            name = row["download_artifact"]
            download = read_file(scope.evidence, f"{pin}/{name}", 512000, empty=True)
            digest = sha(download)
            if digest != row["artifacts"][name]:
                return dict(status="observation_unverified", reason="artifact_changed")
            values = dict(values, download=dict(sha256=digest, bytes=len(download),
                                                text=download.decode("utf-8")))
    except Denied:
        raise
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return dict(status="observation_unverified", reason="evidence_unavailable")

    if not allowed():
        raise Denied("observation_not_authorized")
    return dict(status="observation_ready", result_status=row["status"], plan=pin,
                receipt_sha256=receipt_sha256, phase=phase, feature=feature, tool=row["tool"],
                action=row["action"], stage_pin=row["stage_pin"], inputs=row["inputs"],
                dependency=row["dependency"], scope=row.get("scope", values.get("scope")),
                artifacts=row.get("artifacts", {}), values=values, adoption_verified=False)


def observe_features(scope, tasks, *, current, authorize, node=None, chrome=None,
                     adapters=None, loopback_url=None, authorize_loopback=None,
                     review_replacement=None):
    """Select, run and read back each fact for one verified project stage.

    The host supplies the scope and live authorization. A usable observation
    is evidence for the formal stage to consume. An existing attempt requires
    a check of the original receipt and is never run again here.
    """
    if scope.phase not in PHASES or not re.fullmatch(r"[a-f0-9]{64}", scope.stage_pin):
        raise Denied("verified_stage_required")
    if type(tasks) not in (list, tuple) or not tasks:
        raise Denied("feature_tasks_required")

    items = []
    for request in tasks:
        row = dict(phase=scope.phase, feature=None, attempted=False)
        if type(request) is not dict:
            items.append(dict(row, status="denied", reason="invalid_task"))
            continue
        row["feature"] = request.get("feature") if type(request.get("feature")) is str else None
        if request.get("phase") != scope.phase or "action" in request:
            reason = "task_phase_mismatch" if request.get("phase") != scope.phase else "manual_action"
            items.append(dict(row, status="denied", reason=reason))
            continue

        try:
            if current() != scope.binding:
                raise Denied("stage_changed")
            proposal = plan(scope, request)
            endpoint = loopback_url if proposal["action"] == "web_download" else None
            if endpoint is not None:
                proposal = plan(scope, request, loopback_url=endpoint)
        except Denied as exc:
            items.append(dict(row, status="denied", reason=str(exc)))
            continue
        except OSError as exc:
            items.append(dict(row, status="scope_unverified", error=type(exc).__name__))
            continue

        row.update(plan=proposal["plan"], action=proposal["action"], candidates=proposal["candidates"])
        if proposal["status"] != "planned":
            row["status"] = proposal["status"]
            if "missing" in proposal:
                row["missing"] = proposal["missing"]
            items.append(row)
            continue

        try:
            result = run(scope, request, expected=proposal["plan"], authorize=authorize, current=current,
                         node=node, chrome=chrome, adapters=adapters, loopback_url=endpoint,
                         authorize_loopback=authorize_loopback, review_replacement=review_replacement)
        except OSError as exc:
            items.append(dict(row, status="outcome_unknown", attempted=None, error=type(exc).__name__,
                              next="check_original_result"))
            continue
        fields = ("status", "attempted", "tool", "receipt_sha256", "reason", "error", "next", "next_step")
        row.update({key: result[key] for key in fields if key in result})
        if result["status"] not in OBSERVED_RESULTS:
            items.append(row)
            continue

        def authorize_readback(*args):
            return current() == scope.binding and authorize(*args) is True

        try:
            observation = read_observation(scope, result["plan"], phase=scope.phase,
                                           feature=request["feature"], receipt_sha256=result["receipt_sha256"],
                                           authorize=authorize_readback)
        except Denied as exc:
            observation = dict(status="observation_unverified", reason=str(exc))
        except OSError as exc:
            observation = dict(status="observation_unverified", error=type(exc).__name__)
        items.append({**row, **observation, "run_status": result["status"]})

    ready = all(row["status"] == "observation_ready" for row in items)
    return dict(status="observations_ready" if ready else "observations_incomplete",
                stage_pin=scope.stage_pin, items=items, adoption_verified=False)


def verify_use(scope, pin, downstream, pointer, *, authorize):
    """Check a concrete JSON field and evidence digests, for native independent review."""
    if (type(pin) is not str or not re.fullmatch("[a-f0-9]{64}", pin)
            or downstream not in scope.allowed or not pointer
            or authorize(scope.binding, "verify_use", None, (pin,)) is not True):
        raise Denied("use_not_authorized")
    try:
        raw = read_file(scope.evidence, f"{pin}/result.json")
        row = json.loads(raw)
        field = json.loads(read_file(scope.root, downstream))
        for key in pointer:
            field = field[key]
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return dict(status="use_unverified", adoption_verified=False)
    reference = "tool-flow:" + sha(raw)
    if (row["binding"] != scope.binding or row["plan"] != pin or not row["attempted"]
            or row["status"] not in OBSERVED_RESULTS
            or type(field) is not str or reference not in field.split()):
        return dict(status="use_unverified", adoption_verified=False)
    try:
        if not _artifacts_current(scope, pin, row):
            return dict(status="use_unverified", adoption_verified=False)
    except (OSError, ValueError):
        return dict(status="use_unverified", adoption_verified=False)
    if authorize(scope.binding, "verify_use", None, (pin,)) is not True:
        return dict(status="use_unverified", adoption_verified=False)
    return dict(status="reference_verified", downstream=downstream, pointer=pointer,
                reference=reference, adoption_verified=False, next="independent_behavior_review")
