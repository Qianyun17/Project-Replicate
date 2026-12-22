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


def browser_download(entry, args, blob, run_dir, report, result, *, scope, authorized_now,
                     legacy=True, loopback_url=None, authorize_loopback=None):
    if entry is None:
        return result("host_required", reason="no_approved_local_browser")
    chrome = executable(entry, scope)
    report["dependency"] = dict(name="playwright", version=dependency("playwright"))
    from playwright.sync_api import Error as BrowserError, TimeoutError as BrowserTimeout, sync_playwright

    page_url = loopback_url or "http://127.0.0.1/approved-local-sample"
    content_policy = ("default-src 'none'; script-src 'unsafe-inline'; "
                      "style-src 'unsafe-inline'; connect-src 'none'; form-action 'none'")
    document_requests = []
    report.update(browser_source="loopback_http" if loopback_url else "offline_document",
                  document_requests=document_requests)
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=chrome, headless=True, chromium_sandbox=True,
                                          downloads_path=run_dir, timeout=12000)
        report["browser"] = browser.version
        try:
            context = browser.new_context(offline=loopback_url is None, accept_downloads=True,
                                          service_workers="block")

            loopback_denial = None

            def route(request):
                nonlocal loopback_denial
                navigation = request.request
                if (navigation.url != page_url or navigation.resource_type != "document"
                        or navigation.method != "GET"):
                    request.abort()
                    return
                if loopback_url:
                    try:
                        approved = authorize_loopback(navigation.url) is True
                    except (Denied, PermissionError):
                        approved = False
                    except Exception:
                        loopback_denial = "loopback_authorization_unverified"
                        approved = False
                    if not approved:
                        loopback_denial = loopback_denial or "loopback_not_authorized"
                        request.abort()
                        return
                    report["attempted"] = True
                    response = request.fetch(max_redirects=0, max_retries=0, timeout=4000)
                    try:
                        headers = response.headers
                        document = response.body()
                        document_requests.append(dict(url=response.url, status=response.status,
                                                      sha256=sha(document)))
                        if (response.status != 200 or document != blob
                                or headers.get("content-type", "").split(";", 1)[0].strip().lower()
                                != "text/html"):
                            request.abort()
                            return
                        request.fulfill(status=response.status, body=document,
                                        content_type=headers["content-type"],
                                        headers={"Content-Security-Policy": content_policy})
                    finally:
                        response.dispose()
                else:
                    request.fulfill(body=blob, content_type="text/html; charset=utf-8",
                                    headers={"Content-Security-Policy": content_policy})

            def open_document(view):
                try:
                    view.goto(page_url)
                except BrowserError:
                    if loopback_denial:
                        raise Denied(loopback_denial) from None
                    raise

            context.route("**/*", route)
            context.set_default_timeout(6000)
            context.tracing.start(screenshots=True, snapshots=True, sources=False)
            trace = run_dir / "trace.zip"
            try:
                if not authorized_now():
                    return result("stale_input")
                if loopback_url is None:
                    report["attempted"] = True
                page = context.new_page()
                open_document(page)
                def output_text(view):
                    return view.get_by_label(args["output"], exact=True).evaluate(
                        "(element) => typeof element.value === 'string' ? element.value : element.textContent"
                    )

                field = page.get_by_label(args["field"], exact=True)
                before = field.input_value()
                display = {}
                if "output" in args:
                    display["output_before"] = output_text(page)
                field.fill(args["value"])
                filled = field.input_value()
                if "convert" in args:
                    page.get_by_role("button", name=args["convert"], exact=True).click()
                with page.expect_download() as received:
                    page.get_by_role("button", name=args["button"], exact=True).click()
                after = field.input_value()
                if "output" in args:
                    display["output_after"] = output_text(page)
                saved = run_dir / "download.txt"
                source = received.value.path()
                if source.stat().st_size > LIMIT:
                    raise ValueError("download_too_large")
                received.value.save_as(saved)
                downloaded = read_file(run_dir, saved.name, 512000, empty=not legacy)
                page.close()
                reopened = context.new_page()
                open_document(reopened)
                reloaded = reopened.get_by_label(args["field"], exact=True).input_value()
                if "output" in args:
                    display["output_reloaded"] = output_text(reopened)
                receipt = dict(before=before, after=after, input=args["value"], reloaded=reloaded)
                text = downloaded.decode("utf-8")
                if legacy:
                    receipt.update(download=text, matches=1)
                else:
                    receipt.update(display, filled=filled, download_name=received.value.suggested_filename,
                                   download_sha256=sha(downloaded), download_bytes=len(downloaded),
                                   browser_source=report["browser_source"], document_requests=document_requests)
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
            report["artifacts"] = {item.name: sha(read_file(run_dir, item.name, 48 * 1024 * 1024, empty=True))
                                   for item in (saved, artifact, trace)}
            if not legacy:
                if filled != args["value"] or report["artifacts"][saved.name] != receipt["download_sha256"]:
                    return result("invalid_result", reason="browser_readback_differs")
                return result("verified_result", observed=receipt, download_artifact=saved.name,
                              scope="approved local HTML and UTF-8 download")
            try:
                detail = check_receipt(53, raw)
            except ValueError:
                return result("invalid_result", reason="browser_readback_differs")
            return result("verified_result", detail=detail, scope="approved local HTML only",
                          next_step="independently_check_trace_and_download")
        finally:
            browser.close()
