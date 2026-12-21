"""Quick offline check for the extracted web package. Requires its Python dependencies."""
import contextlib
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
from http.client import HTTPConnection

ROOT = Path(__file__).resolve().parents[1]

@contextlib.contextmanager
def service(home,port):
    env = dict(HOME=home, PATH=os.defpath, LANG="en_US.UTF-8")
    proc = subprocess.Popen([sys.executable, "start.py", "--no-browser", "--port", str(port)],
                            cwd=ROOT, env=env, stdout=subprocess.PIPE, text=True)
    try:
        for line in proc.stdout:
            if line.startswith(f"http://127.0.0.1:{port}/#access="):
                yield line.strip().split("#access=",1)[1]
                return
        raise RuntimeError("未读到启动链接，请检查端口与依赖")
    finally:
        if proc.poll() is None:
            proc.send_signal(signal.SIGINT)
        proc.wait(timeout=10)
        proc.stdout.close()

def request(port, key, action="list", expected=200, **options):
    conn = HTTPConnection("127.0.0.1",port,timeout=10)
    try:
        conn.request("POST","/api",json.dumps(dict(action=action,**options)),
                     {"Authorization":"Bearer "+key,"Content-Type":"application/json"})
        response=conn.getresponse()
        if response.status!=expected:
            raise RuntimeError(f"{action} 预期 {expected}，实得 {response.status}")
        return json.loads(response.read())
    finally:
        conn.close()

def main():
    with tempfile.TemporaryDirectory() as tmp:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
        with service(tmp,port) as key:
            request(port,"",expected=403)
            first=request(port,key,windowSession=True)
            request(port,key,expected=403,windowSession=True)
            token=first["browserAccess"]
            if first["projects"]:
                raise RuntimeError("临时作品库应为空")
        with service(tmp,port):
            current=request(port,token,windowSession=True)
            other=request(port,token,windowSession=True)
            request(port,current["windowAccess"],"logout")
            request(port,current["windowAccess"],expected=403)
            request(port,token,expected=403,windowSession=True)
            request(port,other["windowAccess"])
    print("通过。空库启动、链接失效、重启、退出与其他窗口正常。")

if __name__=="__main__":
    main()
