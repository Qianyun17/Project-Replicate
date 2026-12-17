import csv
import io
import json
import os
import threading
import unittest
from unittest.mock import patch
from xml.etree import ElementTree
from playwright.sync_api import sync_playwright
import server


class Workbench(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = "http://127.0.0.1:%d/" % cls.server.server_port
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(channel="chrome")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.page = self.browser.new_page(viewport={"width": 1380, "height": 870})
        self.page.set_default_timeout(4500)
        self.errors = []
        self.page.on("pageerror", lambda err: self.errors.append(str(err)))
        self.page.goto(self.url)
        self.at = self.page.locator

    def tearDown(self):
        self.page.close()
        self.assertEqual(self.errors, [])

    def hit(self, act, idx=None):
        sel = f'[data-act="{act}"]'
        if idx is not None:
            sel += f'[data-id="{idx}"]'
        self.at(sel).first.click()

    def submit(self):
        self.at('dialog [type="submit"]').click()

    def new(self, text):
        self.at("#title").click()
        self.hit("new")
        self.at("#name").fill("留出稿")
        self.at("#source").fill(text)
        self.submit()

    def download(self, ext):
        self.hit("export")
        with self.page.expect_download() as download:
            self.hit("download", ext)
        return download.value.path().read_text(encoding="utf-8-sig")

    def upload(self, name, text):
        self.at("#title").click()
        self.hit("import")
        self.at("#importer").set_input_files(
            {"name": name, "mimeType": "text/plain", "buffer": text.encode()}
        )

    def test_writing(self):
        self.assertEqual(self.at(".scene").count(), 4)
        self.hit("mode", 1)
        self.assertEqual(self.at("#paper .block").count(), 4)
        self.hit("mode", 0)
        self.hit("left", 1)
        self.assertEqual(self.at(".person").count(), 2)
        self.hit("person", 0)
        self.at("#bio").fill("钟表修理师")
        self.submit()
        self.hit("tab", 2)
        self.at("#notes").fill("十月")
        self.page.reload()
        self.hit("tab", 2)
        self.assertIn("钟表修理师", self.at("#panel").inner_text())
        self.assertEqual(self.at("#notes").input_value(), "十月")
        self.hit("append")
        self.at("#editor").fill("海水退去。")
        self.submit()
        self.hit("mode", 1)
        self.hit("go", 0)
        self.assertIn("海水退去。", self.at("#paper").inner_text())

    def test_rewrite(self):
        line = "秦：北风会停吗？"
        original = f"第1集\n第1场 车站\n{line}\n\n第2集\n第1场 城门\n{line}"
        self.new(original)
        self.hit("tab", 1)
        self.at("#query").fill("北风")
        self.assertEqual(self.at("#results .block").count(), 2)
        self.hit("mark", 2)
        self.assertEqual(self.at("#results .pick").count(), 1)
        self.hit("locate", 6)
        self.hit("line", 6)
        self.at("#replacement").fill("秦：风变小了。")
        self.submit()
        changed = original[: -len(line)] + "秦：风变小了。"
        self.assertEqual(self.download("txt"), changed)
        self.hit("undo")
        self.assertEqual(self.download("txt"), original)
        self.hit("redo")
        self.assertEqual(self.download("txt"), changed)
        self.hit("original")
        self.assertEqual(self.at("#editor").input_value(), original)
        self.submit()
        self.assertEqual(self.download("txt"), original)
        self.hit("projects")
        self.hit("open", 0)
        self.assertEqual(self.at("#title").inner_text(), "潮汐来信")

    def test_exchange(self):
        source = "INT. TRAIN - DAY\n秦：A&B\n灯灭。"
        self.new(source)
        self.hit("mode", 2)
        self.hit("build")
        self.hit("shot", 0)
        self.at("#desc").fill('列车驶出,"远景"')
        self.submit()
        self.hit("mode", 0)
        self.hit("write")
        self.at("#editor").fill(source + "雨落。")
        self.submit()
        self.hit("mode", 2)
        self.assertEqual(self.at(".board .warning").count(), 2)
        rows = list(csv.reader(io.StringIO(self.download("csv"))))
        self.assertEqual(rows[1][3:], ['列车驶出,"远景"', "需复核"])
        self.assertEqual(len(rows), 3)
        fdx = self.download("fdx")
        self.assertEqual(
            ElementTree.fromstring(fdx)
            .find(".//Paragraph[@Type='Dialogue']/Text")
            .text,
            "A&B",
        )
        backup = self.download("json")
        self.assertEqual(len(json.loads(backup)["shots"]), 2)
        self.upload("bad.json", '{"wrong":1}')
        self.at("#toast.show").wait_for()
        self.assertEqual(self.at("#title").inner_text(), "留出稿")
        self.upload("safe.json", backup)
        self.page.get_by_text("留出稿 · 副本", exact=True).first.wait_for()
        self.page.reload()
        self.hit("mode", 2)
        self.assertIn('列车驶出,"远景"', self.at("#paper").inner_text())
        self.upload("story.fdx", fdx)
        self.page.get_by_text("story", exact=True).first.wait_for()
        self.assertEqual(self.download("txt"), source + "雨落。")

    def test_model_boundaries(self):
        response = self.page.request.post(self.url + "draft", data={"prompt": "test"})
        self.assertEqual(response.status, 403)
        with patch.object(server.shutil, "which", return_value=None):
            self.hit("generate")
            self.at("#panel .warning").wait_for()
        self.assertIn("Swift", self.at("#panel .warning").inner_text())
        before = self.download("txt")
        with patch.object(server, "draft", return_value="周屿：渡船刚走。"):
            self.hit("line", 6)
            self.hit("improve")
            self.at("#draft").wait_for()
        self.assertEqual(self.download("txt"), before)
        self.hit("rewrite")
        self.submit()
        self.assertIn("周屿：渡船刚走。", self.download("txt"))

    def test_narrow(self):
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.hit("nav")
        self.hit("go", 2)
        self.assertIn("旧值班室", self.at("#paper").inner_text())
        self.hit("side")
        self.hit("tab", 1)
        self.at("#query").fill("铜钥匙")
        self.assertEqual(self.at("#results .block").count(), 2)
        self.hit("locate", 10)
        self.assertIn("铜钥匙", self.at(".chosen").inner_text())
        self.assertLessEqual(self.at("body").bounding_box()["width"], 390)

    def test_real_model_when_requested(self):
        if os.environ.get("LAPER_TEST_MODEL") == "1":
            self.at("#instruction").fill("用一句中文指出本场的悬念。")
            self.hit("generate")
            self.at("#draft").wait_for(timeout=72000)
            self.assertRegex(self.at("#draft").inner_text(), r"[\u4e00-\u9fff]")
            self.assertEqual(self.at(".scene").count(), 4)
        else:
            with patch.object(
                server, "draft", side_effect=RuntimeError("超时，请重试")
            ):
                self.hit("generate")
                self.at("#panel .warning").wait_for()
                self.assertIn("超时", self.at("#panel").inner_text())
