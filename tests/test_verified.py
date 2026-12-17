"""Black-box checks with a local, deterministic product and independent oracles."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
import unittest.mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".agents/skills/rae-app-build/scripts"))
import stage
import audit
import replicate


class Regressions(unittest.TestCase):
    def test_negative_verdict(self):
        import test_workflow as w

        f = w.through_four()
        prior = stage.progress(f)[2]["摘要"]
        with self.assertRaises(ValueError):
            stage.token(f, 4, prior, "技术验证失败")

    def test_input_drift(self):
        a = json.loads((ROOT / "02 应用复刻与开发/功能模板.json").read_text())
        for key in "来源 输入 输出 异常 恢复".split():
            b = {**a, "F001": {**a["F001"], key: "changed"}}
            self.assertIn("F002", audit.changes(a, b)[1])

    def test_legacy_not_certified(self):
        import test_workflow as w

        self.assertIn("未认证", replicate.guidance(w.through_seven())[1])


sys.path.insert(0, str(ROOT))
import rae
import verified as v
import os
import contextlib
import io


class RealRun(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temp.name)
        self.p = stage.folder("Units")
        rae.start(self.p, "https://example.invalid/units", None)
        self.old = {}
        self.act()

    def act(self, action="next", fix=""):
        with contextlib.redirect_stderr(io.StringIO()):
            return rae.advance(self.p, action, fix)

    def put(self, n, **updates):
        path = self.p / v.card(n)
        a = json.loads(path.read_bytes())
        a.update({k: "fixture " + k for k in v.FIELDS[n].split()})
        a.update(updates)
        rae.write(path, a)

    def check(self, n):
        now = stage.snapshot(self.p)
        self.assertEqual(stage.transition(self.old, now), n)
        self.old = now

    def prepare(self, evidence="实测", visual=False, restricted=False, web=False):
        self.put(
            1,
            产品形态="网页" if web else ("桌面" if visual else "命令行"),
            形态依据="命令行单位换算夹具",
            入口={"R1": dict(路径="/units", 行为="换算", 证据="手动操作")},
        )
        self.act()
        self.check(1)
        feature = {k: "fixture " + k for k in v.spec.FIELDS}
        feature.update(
            来源="原始工具",
            原版版本="1",
            原版依据="演算记录",
            入口="R1",
            优先级="P0",
            证据等级=evidence,
            限制="未获原版操作证据",
            方式="自研",
            决策="保留",
            质量标准="单位准确",
            模型=False,
            样本={
                k: dict(输入=i, 预期=o, 依据="原工具对照")
                for k, i, o in zip(v.CASES, ["2", "x", "3"], ["20", "error", "30"])
            },
        )
        areas = {k: dict(依据="核对菜单", 入口=[], 受限=[]) for k in v.AREAS}
        areas[v.AREAS[0]]["入口"] = ["R1"]
        if restricted:
            areas[v.AREAS[-1]]["受限"] = [dict(功能="批处理", 原因="无权限", 恢复条件="获准后实测")]
        self.put(
            2,
            深拆={k: "依据 " + k for k in v.DEPTH},
            复查入口=["R1"],
            范围复核=areas,
            功能={"F001": feature},
        )
        self.act()
        self.check(2)
        self.put(3, 方案={"F001": {k: "test " + k for k in v.spec.DESIGN}}, 裁决="通过")
        self.act()
        self.check(3)
        self.put(4, 探针={"F001": dict(输入="7", 预期="70")})
        self.script(4, "print({'F001':str(7*10)})")
        self.act("run")
        self.check(4)

    def script(self, n, code):
        (self.p / v.SCRIPTS[n]).write_text(
            "import json,sys\nsys.path.insert(0,'04 程序源码')\nsay=lambda x:print(json.dumps(x,ensure_ascii=False))\n"
            + code.replace("print(", "say("),
            encoding="utf8",
        )

    def finish(self, evidence="实测", visual=False, restricted=False):
        self.prepare(evidence, visual, restricted)
        self.put(5, 入口文件=stage.CODE + "app.py")
        app = self.p / stage.CODE / "app.py"
        app.write_text("def units(x):return str(int(x)*11) if x.isdigit() else 'error'")
        self.script(
            5,
            "from app import units\nprint({'F001':{k:units(i) for k,i in zip(('正常','异常恢复','保存重开'),['2','x','3'])}})",
        )
        self.assertFalse(self.act("run")[1])
        self.assertEqual(self.act("status")[0]["有效阶段"], 4)
        app.write_text(app.read_text().replace("*11", "*10"))
        with self.assertRaises(ValueError):
            self.act("run")
        self.assertTrue(self.act("run", "修正换算倍率，重跑原输入")[1])
        self.check(5)
        ui = {}
        if visual and restricted:
            side = dict(操作前="空", 操作后="20", 重开="20")
            ui["F001"] = dict(输入="2", 操作="换算并重开", 原版=side, 本方=side)
        self.put(6, 新样本={"F001": dict(输入="5", 预期="50", 依据="新例")}, 界面对照=ui)
        self.script(6, "from app import units\nprint({'F001':units('5')})")
        self.act("run")
        self.check(6)
        for path in v.DOCS:
            p = self.p / path
            p.write_text(
                p.read_text(encoding="utf8").replace(
                    "待填写", "fixture 使用说明与依据"
                ),
                encoding="utf8",
            )
        self.put(7, 重开预期="90")
        self.script(7, "from app import units\nprint({'重开':units('9')})")
        self.act("run")
        self.check(7)

    def test_detached_web_implementation_and_retest(self):
        self.prepare(web=True)
        page = stage.CODE + "index.html"
        self.put(5, 入口文件=stage.CODE + "app.py", 页面文件=page)
        (self.p / page).write_text('<button value="10">units</button>')
        (self.p / stage.CODE / "app.py").write_text("factor=10")
        cases = "print({'F001':{k:str(int(i)*factor) if i.isdigit() else 'error' for k,i in zip(('正常','异常恢复','保存重开'),['2','x','3'])}})"
        self.script(5, "from app import factor\n" + cases)
        result, ok = self.act("run")
        self.assertFalse(ok)
        self.assertEqual(result["有效阶段"], 4)
        record = v.read(stage.snapshot(self.p), v.history(5))[-1]
        self.assertIn("仍通过", record["撤除界面入口"])
        self.assertTrue((self.p / page).is_file())
        self.script(5, "from pathlib import Path\nfactor=int(Path('04 程序源码/index.html').read_text().split(chr(34))[1])\n" + cases)
        self.assertTrue(self.act("run", "从实际交付的页面取得换算值")[1])
        files = stage.snapshot(self.p)
        runs = v.read(files, v.history(5))
        self.assertEqual([r["通过"] for r in runs], [False, True])
        self.assertEqual(runs[-1]["撤除界面入口"], "不能通过")
        self.assertTrue(v.verdict(files)["界面未覆盖"])
        runs[-1].pop("撤除界面入口")
        files[v.history(5)] = json.dumps(runs)
        self.assertEqual(v.verdict(files)["有效阶段"], 4)

    def test_operator_discovery_does_not_claim_control(self):
        with tempfile.TemporaryDirectory() as t, unittest.mock.patch.dict(os.environ, {"PATH":t}):
            self.assertFalse(rae.record_install("a", "", True, 1, [], [])["界面工具"]["候选"])
            tool = Path(t) / ("cua-driver.exe" if os.name == "nt" else "cua-driver")
            tool.write_text("this must never run")
            tool.chmod(0o700)
            result = rae.record_install("b", "", True, 1, [], [])["界面工具"]
            self.assertEqual(result["候选"], ["cua-driver"])
            self.assertIn("未验证", result["实操"])

    def test_documentation_is_not_acceptance(self):
        self.finish(evidence="文档")
        files = stage.snapshot(self.p)
        self.assertEqual(v.verdict(files)["有效阶段"], 7)
        self.assertEqual(v.read(files, stage.DATA)["F001"]["验收"], "部分通过")
        self.assertIn("F001", files["00 项目管理/待办事项.md"])
        self.assertIn("验收通过 0", files[rae.project.STATUS])
        with self.assertRaises(ValueError):
            rae.project.run("check", self.p.name)

    def test_missing_interface_keeps_acceptance_open(self):
        self.finish(visual=True)
        files = stage.snapshot(self.p)
        with self.assertRaises(ValueError):
            rae.project.run("check", self.p.name)
        self.assertEqual(v.read(files, stage.DATA)["F001"]["验收"], "部分通过")
        self.assertIn("界面未覆盖", files["00 项目管理/待办事项.md"])

    def test_scope_gap_survives_board_refresh_and_handoff(self):
        import cycle
        import delivery

        self.finish(visual=True, restricted=True)
        with self.assertRaises(ValueError):
            rae.project.run("check", self.p.name)
        with contextlib.redirect_stdout(io.StringIO()):
            rae.project.run("render", self.p.name)
        files = stage.snapshot(self.p)
        self.assertIn("范围待核", files[rae.project.STATUS])
        self.assertIn("批处理", files["00 项目管理/待办事项.md"])
        package = cycle.bundle(self.p, files, "b" * 40, "c" * 64)
        self.assertTrue(any("范围待核" in item for item in package["未解决"]))
        with self.assertRaisesRegex(ValueError, "尚未完整验收"):
            delivery.pack(self.p, files, {})

    def test_full_evidence_still_accepts(self):
        self.finish()
        with contextlib.redirect_stdout(io.StringIO()):
            rae.project.run("check", self.p.name)
        files = stage.snapshot(self.p)
        self.assertEqual(v.read(files, stage.DATA)["F001"]["验收"], "通过")
        self.assertIn("暂无", files["00 项目管理/待办事项.md"])

    def test_before_probe_never_counts(self):
        self.prepare()
        self.script(4, "raise AssertionError('应在执行前拒绝')")
        self.old = {}
        (self.p / v.history(4)).unlink()
        app = self.p / stage.CODE / "early.py"
        app.write_text("prototype = True")
        self.assertFalse(self.act("run")[1])
        log = v.read(stage.snapshot(self.p), v.history(4))
        self.assertEqual(log[0]["过早源码"], [stage.CODE + "early.py"])
        self.assertIsNone(log[0]["退出码"])
        self.assertEqual(self.act("status")[0]["有效阶段"], 3)
        app.rename(self.p / "02 技术设计/early.py")
        self.script(4, "print({'F001':str(7*10)})")
        with self.assertRaises(ValueError):
            self.act("run")
        self.assertTrue(self.act("run", "保留为原型，单独实跑探针")[1])
        f = stage.snapshot(self.p)
        history = v.read(f, v.history(4))
        self.assertEqual([row["通过"] for row in history], [False, True])
        self.assertEqual(v.verdict(f)["有效阶段"], 4)
        history[1]["过早源码"] = ["x"]
        self.assertEqual(
            v.verdict({**f, v.history(4): json.dumps(history)})["有效阶段"], 3
        )
        app.write_text("prototype = False")
        self.script(4, "print({'F001':str(10*7)})")
        self.assertTrue(self.act("run")[1])

    def test_repair_resume_and_drift(self):
        self.finish()
        self.assertEqual(self.act("status")[0]["有效阶段"], 7)
        f = self.old
        for path, n in [(stage.CODE + "app.py", 4), (v.SCRIPTS[6], 5), (v.DOCS[0], 6)]:
            self.assertEqual(v.verdict({**f, path: f[path] + " "})["有效阶段"], n)
        with self.assertRaises(ValueError):
            stage.progress({**f, audit.CASES: "{}"})
        r = v.read(f, v.history(5))
        self.assertEqual([a["通过"] for a in r], [False, True])
        with self.assertRaises(ValueError):
            stage.progress({**f, v.history(5): json.dumps(r[:1])})
        self.assertFalse(audit.review_cases(f, stage.parse(f[stage.DATA]))[1])

    def test_hidden_feature_and_rejected_plan(self):
        self.prepare()
        f = self.old
        a = v.read(f, v.card(1))
        a["入口"]["R2"] = dict(路径="/hidden", 行为="历史", 证据="帮助说明")
        b = v.read(f, v.card(2))
        b["复查入口"].append("R2")
        with self.assertRaisesRegex(ValueError, "遗漏"):
            v.coverage(a, b)
        self.put(3, 裁决="拒绝")
        self.assertEqual(self.act("status")[0]["有效阶段"], 2)

    def test_repeated_sample_and_forged_receipt(self):
        self.finish()
        f = self.old
        new = v.read(f, v.card(6))
        new["新样本"]["F001"]["输入"] = "2"
        with self.assertRaisesRegex(ValueError, "重复样本"):
            v.contract({**f, v.card(6): json.dumps(new)}, 6)
        old = v.read(f, v.history(5))
        old[-1]["实得"]["F001"]["正常"] = "999"
        self.assertEqual(v.verdict({**f, v.history(5): json.dumps(old)})["有效阶段"], 4)

    def test_review_chain_and_holds(self):
        self.prepare()
        self.put(1, 任务="新版本改变范围")
        self.assertEqual(self.act("status")[0]["有效阶段"], 0)
        self.assertEqual(self.act()[0]["有效阶段"], 1)
        self.assertEqual(self.act()[0]["有效阶段"], 2)
        self.assertEqual(self.act()[0]["有效阶段"], 3)
        self.assertTrue(
            stage.paused("My Units", stage.paused_projects('{"My Units":"暂停"}'))
        )
        self.assertTrue(stage.paused("p001 场记", {"P001"}))
        self.assertFalse(stage.paused("My Units", {"My"}))

    def test_empty_product_control(self):
        self.prepare()
        self.put(5, 入口文件=stage.CODE + "app.py")
        (self.p / stage.CODE / "app.py").write_text("raise RuntimeError()")
        self.script(
            5, "print({'F001':{'正常':'20','异常恢复':'error','保存重开':'30'}})"
        )
        self.assertFalse(self.act("run")[1])
        self.assertEqual(self.act("status")[0]["有效阶段"], 4)

    def test_history_board_and_stale_output(self):
        board = Path(rae.project.BOARD)
        board.write_text("# 历史\n- 保留行\n")
        self.finish()
        self.assertIn("保留行", board.read_text())
        self.assertIn("7/7", board.read_text())
        f = self.old
        self.assertLess(v.verdict({**f, audit.CASES: "{}"})["有效阶段"], 7)
        for key, val in [("通过", False), ("复测自", "")]:
            rows = v.read(f, v.history(5))
            rows[-1][key] = val
            self.assertEqual(
                v.verdict({**f, v.history(5): json.dumps(rows)})["有效阶段"], 4
            )
        two = v.read(f, v.card(2))
        two["深拆"].pop("09 功能全表")
        with self.assertRaises(ValueError):
            v.contract({**f, v.card(2): json.dumps(two)}, 2)

    def test_browser_failure_not_erased(self):
        for browser, ok in [("chrome", False), ("", True)]:
            data = rae.record_install("one", browser, ok, 10, [], [])
        self.assertEqual(data["浏览器"]["结论"], "失败")
        self.assertEqual(data["方法"], "one")
        self.assertEqual(
            rae.record_install("two", "", True, 1, [], [])["浏览器"]["结论"], "未验证"
        )

    def test_model_claim_needs_receipt(self):
        self.finish()
        f = self.old.copy()
        two = v.read(f, v.card(2))
        two["功能"]["F001"].update(模型=True, 语义标准="核验单位", 反例="错误单位")
        f[v.card(2)] = json.dumps(two)
        new = v.read(f, v.card(6))
        new["新样本"]["F001"].update(
            实际模型="fixture",
            语义实测="样本",
            反例实测="反例",
            真实调用=True,
            质量达标=True,
        )
        f[v.card(6)] = json.dumps(new)
        with self.assertRaisesRegex(ValueError, "回执"):
            v.contract(f, 6)

    def test_release_drift(self):
        self.assertEqual(rae.release(), rae.installation())
        with self.assertRaises(ValueError):
            rae.release("0" * 64)

    def test_held_does_not_advance(self):
        self.prepare()
        (self.p / stage.HOLD).write_text("暂停")
        with self.assertRaisesRegex(ValueError, "暂停"):
            self.act("next")

    def test_failing_p0_cannot_unlock_code(self):
        self.prepare()
        self.script(4, "print({'F001':'71'})")
        self.assertFalse(self.act("run")[1])
        self.assertEqual(self.act("status")[0]["有效阶段"], 3)
        self.assertNotIn("app.py", str(stage.sources(stage.snapshot(self.p))))
        self.script(4, "print({'F001':str(10*7)})")
        self.assertTrue(self.act("run", "修正探针计算，原样重试")[1])
        self.assertEqual(self.act("status")[0]["有效阶段"], 4)
