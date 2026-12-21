"""Verify the account displayed by agy without collecting credentials."""
import os
import pty
import re
import select
import subprocess
import time
import json

def identity(cli, directory, env, settings):
    options = dict(settings, trustedWorkspaces=[str(directory)])
    args = [str(cli), '--settings',json.dumps(options),'--sandbox','--disable-slash-commands']
    master, slave = pty.openpty()
    try:
        with subprocess.Popen(args, cwd=directory, env=env, stdin=slave, stdout=slave,
                              stderr=slave, start_new_session=True) as proc:
            try:
                buf = bytearray()
                until = time.monotonic()+25
                while time.monotonic()<until and len(buf)<262144 and proc.poll() is None:
                    if not select.select([master],[],[],.25)[0]:
                        continue
                    chunk=os.read(master,8192)
                    if not chunk:break
                    buf.extend(chunk)
                    text=re.sub(r'\033\[[0-?]*[ -/]*[@-~]', '',buf.decode(errors='replace'))
                    match=re.search(r'Antigravity CLI[^\n]*\n[^\n]*?([\w.+%-]+@[\w.-]+\.[a-zA-Z]{2,})(?=[^\w.-])', text)
                    if match:return match[1].casefold()
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:proc.kill()
    finally:
        os.close(slave)
        os.close(master)
    return None
