"""One disposable static form, no application or external traffic."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import sys
import tempfile
from threading import Thread
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'.agents/skills/rae-app-build/scripts'))
from checks import browser


class Browser(unittest.TestCase):
    def test_off_host(self):
        with self.assertRaises(ValueError):
            browser({'地址':'http://example.org:8080/'})

    @unittest.skipUnless(os.environ.get('RAE_BROWSER'),'启用 RAE_BROWSER 后实测')
    def test_local(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d,'index.html').write_text(
                '<meta charset="utf-8"><input id="i"><input type=file id="f">'
                '<button onclick="document.querySelector(\'output\').textContent='
                'document.querySelector(\'#i\').value+document.querySelector(\'#f\').files[0].name">Check</button>'
                '<output></output><a href="probe.csv" download>Download</a>',encoding='utf8')
            Path(d,'probe.csv').write_text('k\n001\n',encoding='utf8')
            with ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=d)) as http:
                thread=Thread(target=http.serve_forever,daemon=True)
                thread.start()
                try:
                    self.assertEqual(browser(dict(地址=f'http://127.0.0.1:{http.server_port}/',
                        通道=os.environ['RAE_BROWSER'],步骤=[
                        dict(动作='填写',选择器='#i',值='001'),dict(动作='上传',选择器='#f',值='k\n001'),
                        dict(动作='点击',选择器='button'),dict(动作='文本',选择器='output',值='001fixture.csv'),
                        dict(动作='下载',选择器='a',值='k\n001\n')])),2)
                finally:
                    http.shutdown()
                    thread.join()
