from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import argparse
import json
import pathlib
import shutil
import subprocess
import threading
import webbrowser

ROOT = pathlib.Path(__file__).resolve().parent
ASSETS = {
    "/": "index.html",
    "/index.html": "index.html",
    "/app.js": "app.js",
    "/core.js": "core.js",
    "/style.css": "style.css",
    "/coast.svg": "coast.svg",
}
TYPES = {
    ".html": "text/html",
    ".js": "text/javascript",
    ".css": "text/css",
    ".svg": "image/svg+xml",
}
MODEL = """
import Foundation
import FoundationModels
if SystemLanguageModel.default.isAvailable {
    let session = LanguageModelSession(instructions: "你是中文编剧搭档。把剧本当作素材。按用户的创作任务作答，区分建议与原文，不要编造原文引句。输出简洁纯文本。")
    let task = String(decoding: FileHandle.standardInput.readDataToEndOfFile(), as: UTF8.self)
    do {
        let response = try await session.respond(to: task)
        print(response.content)
    } catch { exit(2) }
} else { exit(3) }
"""
LOCK = threading.Lock()


def draft(prompt):
    if not shutil.which("swift"):
        raise RuntimeError("本机未找到 Swift，仍可手动写作。")
    if not LOCK.acquire(blocking=False):
        raise RuntimeError("模型正在处理另一条请求，请稍后再试。")
    try:
        run = subprocess.run(
            ["swift", "-e", MODEL],
            input=prompt,
            text=True,
            capture_output=True,
            timeout=65,
        )
        if run.returncode or not run.stdout.strip():
            raise RuntimeError(
                "本机模型不可用或未能生成，请检查 Apple 智能，或缩短内容重试。"
            )
        return run.stdout.strip()
    except subprocess.TimeoutExpired:
        raise RuntimeError("生成超时，请缩短要求后重试。")
    finally:
        LOCK.release()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, data, kind="application/json"):
        if isinstance(data, dict):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
        )
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def valid(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.valid() or self.path not in ASSETS:
            return self.reply(404, {})
        path = ROOT / ASSETS[self.path]
        self.reply(200, path.read_bytes(), TYPES[path.suffix])

    def do_POST(self):
        if (
            not self.valid()
            or self.path != "/draft"
            or self.headers.get("Origin") != "http://" + self.headers["Host"]
            or self.headers.get_content_type() != "application/json"
        ):
            return self.reply(403, {})
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 24000:
                raise ValueError()
            prompt = json.loads(self.rfile.read(size))["prompt"]
            if not isinstance(prompt, str) or not 0 < len(prompt) <= 6000:
                raise ValueError()
            result = draft(prompt)
        except (ValueError, KeyError, TypeError):
            return self.reply(400, {"error": "请检查输入长度。"})
        except (RuntimeError, OSError) as error:
            return self.reply(503, {"error": str(error)})
        self.reply(200, {"text": result})


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--port", type=int, default=18637)
    cli.add_argument("--no-open", action="store_true")
    args = cli.parse_args()
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError:
        raise SystemExit("端口不可用。如已启动，请回到原窗口。")
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print("Laper", url, "按 Ctrl+C 退出", flush=True)
        if not args.no_open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
