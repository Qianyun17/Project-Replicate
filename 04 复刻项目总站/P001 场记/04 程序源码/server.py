"""Serve only the local writing desk. No remote inference or third-party dependencies."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess, shutil, sys, threading, webbrowser

ROOT = Path(__file__).resolve().parent
LOCK = threading.Lock()
class Desk(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body, kind="text/plain"):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", kind+"; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") != address or self.path not in ("/","/index.html","/app.js","/desk.css"):
            return self.send_error(404)
        name = self.path[1:] or "index.html"
        self.reply(200,(ROOT/name).read_text(encoding="utf8"),{"html":"text/html","css":"text/css","js":"text/javascript"}[name.split(".")[-1]])

    def do_POST(self):
        if (self.path!="/assist" or self.headers.get("Host")!=address or
            self.headers.get("Origin")!="http://"+address or self.headers.get("X-Desk")!="local"):
            return self.send_error(403)
        size=self.headers.get("Content-Length","")
        if not size.isdecimal() or not 0<int(size)<=25000:
            return self.reply(413,"请缩短选段")
        if sys.platform!="darwin" or not shutil.which("swift"):
            return self.reply(503,"本机助手需要支持 Apple 智能的 Mac 和 Swift。可复制任务到编剧对话。")
        prompt=self.rfile.read(int(size))
        if not LOCK.acquire(False):
            return self.reply(409,"另一个任务进行中")
        try:
            proc=subprocess.run(["swift",str(ROOT/"assistant.swift")],input=prompt,capture_output=True,timeout=100)
            self.reply(200 if proc.returncode==0 else 503,proc.stdout.decode().strip() or "请检查本机 Swift 与 Apple 智能。")
        except (OSError, subprocess.TimeoutExpired):
            self.reply(503,"本机推理超时或不可用")
        finally:
            LOCK.release()

if __name__=="__main__":
    port=int(sys.argv[1]) if len(sys.argv)>1 else 8764
    address=f"127.0.0.1:{port}"
    server=ThreadingHTTPServer(("127.0.0.1",port),Desk)
    print("http://"+address,flush=True)
    if len(sys.argv)==1:
        webbrowser.open("http://"+address)
    server.serve_forever()
