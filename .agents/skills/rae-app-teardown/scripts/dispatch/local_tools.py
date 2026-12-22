"""Fixed local operations. Only invoked after the flow has authorized inputs."""
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import os
import stat
import subprocess

from .flow import Denied, EXPORTS, LIMIT, MissingDependency, read_file, safe, sha
from .supervision import check_receipt
from .task import run_task


def dependency(package):
    try:
        return version(package)
    except PackageNotFoundError as exc:
        raise MissingDependency(package) from exc


def executable(entry, scope):
    if entry is None:
        raise MissingDependency("trusted_executable_required")
    path, expected = entry
    path = Path(path)
    if not path.is_absolute():
        raise Denied("absolute_runtime_required")
    safe(path)
    if not path.exists():
        raise MissingDependency("trusted_executable_missing")
    if (path.resolve().is_relative_to(scope.resolve()) or not stat.S_ISREG(path.stat().st_mode)
            or not os.access(path, os.X_OK)):
        raise Denied("runtime_outside_project_required")
    with path.open("rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != expected:
            raise Denied("runtime_changed")
    return str(path)


def compare_exports(tool, request, blobs, report, result):
    package = EXPORTS[tool]
    report["dependency"] = dict(name=package, version=dependency(package))
    names = [Path(item["path"]).name for item in request["inputs"]]
    # Labels only, independent of filesystem paths and equal basenames.
    labels = [f"{index}{Path(name).suffix}" for index, name in enumerate(names)]

    def authorize(chosen, pins):
        allowed = chosen == tool and pins == tuple(report["inputs"])
        if allowed:
            report["attempted"] = True
        return allowed

    observed = run_task(request["question"], authorize=authorize, names=labels,
                        exports=tuple(zip(labels, blobs)))
    if observed["status"] in ("match", "different"):
        return result("verified_result" if observed["status"] == "match" else "verified_difference",
                      detail=observed["result"])
    if observed.get("error") in ("ImportError", "ModuleNotFoundError"):
        report["attempted"] = False
        return result("missing_dependency", reason=package)
    return result("failed", detail=observed)


def check_node(entry, request, blob, run_dir, report, result, *, scope, authorized_now):
    node = executable(entry, scope)
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ}
    probe = subprocess.run([node, "--version"], cwd=run_dir, env=env,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=10, check=False)
    if probe.returncode or not probe.stdout.strip().startswith(b"v"):
        raise MissingDependency("node_version")
    report["dependency"] = dict(name="node", version=probe.stdout[:100].decode("ascii").strip())
    if not authorized_now():
        return result("stale_input")
    script = run_dir / ("script" + Path(request["inputs"][0]["path"]).suffix.lower())
    script.write_bytes(blob)
    stderr = run_dir / "stderr.txt"
    stdout = run_dir / "stdout.txt"
    report["attempted"] = True
    with stderr.open("xb") as error, stdout.open("xb") as output:
        observed = subprocess.run([node, "--check", script.name], cwd=run_dir, env=env,
                                  stdin=subprocess.DEVNULL, stderr=error, stdout=output,
                                  timeout=10, check=False)
    error = read_file(run_dir, stderr.name) if stderr.stat().st_size else b""
    output = read_file(run_dir, stdout.name) if stdout.stat().st_size else b""
    report["artifacts"] = {stderr.name: sha(error), stdout.name: sha(output)}
    diagnosis = next((line for line in error.decode("utf-8", "replace").splitlines()
                      if line.startswith("SyntaxError:")), "")
    status = {0: "verified_result", 1: "verified_difference" if diagnosis else "failed"}.get(
        observed.returncode, "failed")
    return result(status, exit_code=observed.returncode, diagnostic=diagnosis[:240], scope="syntax only")


def browser_download(entry, args, blob, run_dir, report, result, *, scope, authorized_now):
    if entry is None:
        return result("host_required", reason="no_approved_local_browser")
    chrome = executable(entry, scope)
    report["dependency"] = dict(name="playwright", version=dependency("playwright"))
    from playwright.sync_api import TimeoutError as BrowserTimeout, sync_playwright

    origin = "http://127.0.0.1/approved-local-sample"
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=chrome, headless=True, chromium_sandbox=True,
                                          downloads_path=run_dir, timeout=12000)
        report["browser"] = browser.version
        try:
            context = browser.new_context(offline=True, accept_downloads=True, service_workers="block")

            def route(request):
                if request.request.url == origin and request.request.resource_type == "document":
                    request.fulfill(body=blob, content_type="text/html; charset=utf-8",
                                    headers={"Content-Security-Policy": "default-src 'none'; "
                                             "script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                                             "connect-src 'none'; form-action 'none'"})
                else:
                    request.abort()

            context.route("**/*", route)
            context.set_default_timeout(6000)
            context.tracing.start(screenshots=True, snapshots=True, sources=False)
            trace = run_dir / "trace.zip"
            try:
                if not authorized_now():
                    return result("stale_input")
                report["attempted"] = True
                page = context.new_page()
                page.goto(origin)
                field = page.get_by_label(args["field"], exact=True)
                before = field.input_value()
                field.fill(args["value"])
                with page.expect_download() as received:
                    page.get_by_role("button", name=args["button"], exact=True).click()
                after = field.input_value()
                saved = run_dir / "download.txt"
                source = received.value.path()
                if source.stat().st_size > LIMIT:
                    raise ValueError("download_too_large")
                received.value.save_as(saved)
                downloaded = read_file(run_dir, saved.name, 512000)
                page.close()
                reopened = context.new_page()
                reopened.goto(origin)
                reloaded = reopened.get_by_label(args["field"], exact=True).input_value()
                receipt = dict(before=before, after=after, input=args["value"], reloaded=reloaded,
                               download=downloaded.decode("utf-8"), matches=1)
                raw = json.dumps(receipt, ensure_ascii=False).encode("utf-8")
                artifact = run_dir / "browser.json"
                artifact.write_bytes(raw)
            except BrowserTimeout as exc:
                raise TimeoutError("browser_outcome") from exc
            finally:
                try:
                    context.tracing.stop(path=trace)
                finally:
                    context.close()
            report["artifacts"] = {item.name: sha(read_file(run_dir, item.name, 48 * 1024 * 1024))
                                   for item in (saved, artifact, trace)}
            try:
                detail = check_receipt(53, raw)
            except ValueError:
                return result("invalid_result", reason="browser_readback_differs")
            return result("verified_result", detail=detail, scope="approved local HTML only",
                          next_step="independently_check_trace_and_download")
        finally:
            browser.close()
