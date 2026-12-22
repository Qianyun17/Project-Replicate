"""Black-box checks with a local, deterministic product and independent oracles."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
import unittest.mock

ROOT = Path(__file__).resolve().parents[3]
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


MEASURE = """from app import units
import os
def measure():
    events = []
    def observed(x):
        events.append(units.__name__)
        return units(x)
    def state(value):
        return {'换算读数':value}
    before = state(units('0'))
    value = units('x')
    after = state(value)
    if os.getenv('RAE_SKIP_RECOVERY') != '1':
        value = observed('2')
    retry = dict(前置=before, 触发后=after, 恢复后=state(value), 事件=events)
    return dict(正常=units('2'), 异常恢复=retry, 保存重开=units('3'))
"""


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

    def prepare_two(self, evidence="实测", visual=False, restricted=False, web=False, count=1):
        entries = {"R1": dict(路径="/units", 行为="换算", 输入="2", 预期="20", 证据="手动操作")}
        if visual or web:
            entries["R1"].update(触发="点换算按钮", 触发依据="夹具交互说明")
        if restricted:
            entries["R2"] = dict(路径="/batch", 行为="批处理", 输入="待核", 预期="待核", 证据="菜单可见，结果待核")
        self.put(
            1,
            产品形态="网页" if web else ("桌面" if visual else "命令行"),
            形态依据="命令行单位换算夹具",
            入口=entries,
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
                k: dict(输入=i, 预期=o, 依据="原工具对照", 依据等级=evidence)
                for k, i, o in zip(v.CASES, ["2", "x", "3"], ["20", "error", "30"])
            },
        )
        features = {f"F{i:03}": dict(feature, 名称=f"换算 {i}", 优先级="P0" if i == 1 else "P2")
                    for i in range(1, count + 1)}
        feature["样本"]["异常恢复"].update(观察对象="换算读数", 判据="数值等于20", 动作事件="units",
                                      前置="0", 触发后="error", 原版读回=[{"换算读数":x} for x in ("0","error","20")], 恢复操作="换算", 恢复输入="2",
                                      预期="20", 共用=list(features) if count > 1 else [])
        if visual or web:
            feature["样本"]["正常"]["触发"] = "点换算按钮"
        areas = {k: dict(依据="核对菜单", 入口=[], 受限=[]) for k in v.AREAS}
        areas[v.AREAS[0]]["入口"] = ["R1"]
        if restricted:
            areas[v.AREAS[-1]]["入口"] = ["R2"]
            areas[v.AREAS[-1]]["受限"] = [dict(入口="R2", 功能="批处理", 原因="无权限", 恢复条件="获准后实测")]
        self.put(
            2,
            深拆={k: "依据 " + k for k in v.DEPTH},
            深拆依据={k: "夹具依据 " + k for k in v.DEPTH},
            复查入口=list(entries),
            倒查={k: dict(结果="换算读数", 依据="从读数倒查换算操作", 入口="R1", 触发="点换算按钮") for k in features},
            范围复核=areas,
            导航核对=dict(依据="单页换算不切换视图", 功能=[]),
            功能=features,
        )
        self.act()
        self.check(2)
        return features

    def prepare(self, evidence="实测", visual=False, restricted=False, web=False, count=1):
        features = self.prepare_two(evidence, visual, restricted, web, count)
        row = {k: "test " + k for k in v.spec.DESIGN}
        row.update(实现位置=stage.CODE+"app.py", 规划说明="")
        self.put(3, 方案={key: dict(row) for key in features}, 裁决="通过")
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
        driver = MEASURE + "r=measure()\n"
        if visual:
            driver += "r['正常']={'点换算按钮':r['正常']}\n"
        self.script(5, driver + "print({'F001':r})")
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
        self.put(6, 新样本={"F001": dict(输入="5", 预期="50", 依据="新例", 依据等级=evidence, 触发="点换算按钮")}, 界面对照=ui)
        self.script(6, "from app import units\nprint({'F001':{'点换算按钮':units('5')}})" if visual else
                    "from app import units\nprint({'F001':units('5')})")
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
        self.put(7, 重开预期="90", 重开依据="原工具重启记录", 依据等级=evidence)
        self.script(7, "from app import units\nprint({'重开':units('9')})")
        self.act("run")
        self.check(7)

    def test_isolated_asset(self):
        self.prepare()
        self.put(5, 入口文件=stage.CODE + "app.py")
        (self.p / stage.CODE / "icon.png").write_bytes(b"\x89PNG")
        (self.p / stage.CODE / "app.py").write_text(
            "from pathlib import Path\nassert Path(__file__).with_name('icon.png').read_bytes()==bytes([137])+b'PNG'\n"
            "def units(x):return str(int(x)*10) if x.isdigit() else 'error'")
        self.script(5, MEASURE + "print({'F001':measure()})")
        self.assertTrue(self.act("run")[1])
        self.check(5)
        (self.p / stage.CODE / "icon.png").write_bytes(b"\x89PNG2")
        self.assertEqual(self.act("status")[0]["有效阶段"], 4)

    def test_assets(self):
        import subprocess, zipfile
        def git(*args):
            subprocess.run(["git", *args], check=True, capture_output=True)
        asset = self.p / stage.CODE / "icon.png"
        asset.write_bytes(b"\x89PNG\r\n\x1a\n")
        archive = self.p / "bundle.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.write(asset, "icon.png")
        git("init", "-q")
        git("add", ".")
        git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")
        current = stage.snapshot(self.p)
        self.assertEqual(current, stage.snapshot(self.p, "HEAD"))
        self.assertEqual(stage.raw(current["bundle.zip"]), archive.read_bytes())
        asset.write_bytes(asset.read_bytes() + b"x")
        self.assertNotEqual(stage.digest(current), stage.digest(stage.snapshot(self.p)))
        (self.p / v.card(1)).write_bytes(b"\xff")
        with self.assertRaises(UnicodeDecodeError):
            stage.snapshot(self.p)

    def test_recovery_binding(self):
        self.prepare(count=2)
        files = stage.snapshot(self.p)
        one, two = [v.read(files, v.card(n)) for n in (1, 2)]
        one["入口"]["R2"] = dict(路径="/units", 行为="复位", 输入="清空", 预期="空", 证据="操作记录")
        files[v.card(1)] = json.dumps(one)
        two["复查入口"].append("R2")
        two["倒查"]["F002"].update(入口="R2", 结果="空")
        second = two["功能"]["F002"]
        second.update(入口="R2")
        second["样本"]["正常"].update(输入="清空", 预期="空")
        retry = second["样本"]["异常恢复"]
        def review():
            files[v.card(2)] = json.dumps(two)
            v.contract(files, 2)
        for trigger in ("x", "输入 x", "F002 随机 abc"):
            retry.update(输入=trigger)
            with self.assertRaisesRegex(ValueError, "异常恢复"):
                review()
        retry.update(输入="x", 观察对象="显示区", 判据="显示为空", 动作事件="reset", 恢复操作="复位", 恢复输入="清空", 预期="空")
        review()
        retry.update(共用=[])
        with self.assertRaisesRegex(ValueError, "共用"):
            review()
        retry.update(输入="冲突", 触发后="20")
        two["功能"]["F001"]["样本"]["异常恢复"]["共用"] = []
        review()
        self.assertEqual(v.expected(files, 5)["F002"]["异常恢复"]["恢复后"], {"显示区":"空"})

    def test_unchanged_observation(self):
        self.prepare()
        files = stage.snapshot(self.p)
        two = v.read(files, v.card(2))
        sample = two["功能"]["F001"]["样本"]["异常恢复"]
        def contract():
            files[v.card(2)] = json.dumps(two)
            v.contract(files, 2)
        for key, value in (("观察对象",""),("判据",""),("动作事件",""),("输入",""),
                           ("前置","满足"),("触发后","不满足")):
            with self.subTest(key=key):
                previous = sample[key]
                sample[key] = value
                with self.assertRaises(ValueError):
                    contract()
                sample[key] = previous
        sample.update(前置="20", 触发后="20")
        contract()
        row = v.expected(files, 5)["F001"]
        self.assertFalse(v.omission_matches(row, row))
        skipped = json.loads(json.dumps(row))
        skipped["异常恢复"]["事件"] = []
        self.assertTrue(v.omission_matches(row, skipped))
        skipped["异常恢复"]["恢复后"] = {"换算读数":"二十"}
        self.assertFalse(v.omission_matches(row, skipped))

    def test_append_evidence_without_changing_samples(self):
        self.finish("源码")
        f = stage.snapshot(self.p)
        original = v.read(f, v.card(2))
        runs = v.read(f, v.history(5))
        def checked(two, records):
            return v.check_samples({**f, v.card(2): json.dumps(two)}, 5, records)
        added = json.loads(json.dumps(original))
        samples = added["功能"]["F001"]["样本"]
        for sample in samples.values():
            sample["依据等级"] = "实测"
        with self.assertRaises(ValueError):
            checked(added, runs)
        for sample in samples.values():
            sample["依据"] += "\n夹具读回记录"
        locks = runs + [{"样本锁": checked(added, runs)}]
        with self.assertRaises(ValueError):
            checked(original, locks)
        for name in v.CASES:
            for field in ("输入", "预期", "依据"):
                changed = json.loads(json.dumps(added))
                changed["功能"]["F001"]["样本"][name][field] = "改词"
                with self.assertRaises(ValueError):
                    checked(changed, locks)
        for field in ("观察对象", "判据", "恢复操作", "恢复输入", "动作事件", "前置", "触发后", "原版读回"):
            changed = json.loads(json.dumps(added))
            changed["功能"]["F001"]["样本"]["异常恢复"][field] = "改词"
            with self.assertRaises(ValueError):
                checked(changed, locks)

    def test_raw_comparison(self):
        self.finish()
        f = stage.snapshot(self.p)
        row = v.expected(f, 5)["F001"]
        skipped = json.loads(json.dumps(row))
        case = skipped["异常恢复"]
        case.update(事件=[], 恢复后=case["触发后"])
        self.assertTrue(v.omission_matches(row, skipped))
        for value in ({"草稿":"error"}, {"换算读数":"准备完成"}, {"换算读数":"另一措辞"}):
            case["恢复后"] = value
            self.assertFalse(v.omission_matches(row, skipped))
        two = v.read(f, v.card(2))
        sample = two["功能"]["F001"]["样本"]["异常恢复"]
        sample.pop("原版读回")
        f[v.card(2)] = json.dumps(two)
        self.assertEqual(v.evidence(f, 7)["异常恢复核对"]["业务待核"], ["F001"])

    def test_recovery_effect(self):
        original = self.script
        def ignore_switch(n, code):
            original(n, "import os; os.environ.pop('RAE_SKIP_RECOVERY', None)\n" + code)
        self.script = ignore_switch
        self.finish()
        state = v.verdict(stage.snapshot(self.p))
        self.assertEqual(state["有效阶段"], 7)
        self.assertFalse(v.complete(state))
        self.assertEqual(state["异常恢复核对"]["省略恢复仍未区分"], ["F001"])

    def test_pending_recovery(self):
        self.pending_recovery(True)

    def test_pending_recovery_without_row_limit(self):
        self.pending_recovery(False)

    def pending_recovery(self, has_limit):
        original_put, script = self.put, self.script
        def put(n, **changes):
            if n == 2:
                if not has_limit:
                    changes["功能"]["F001"].pop("限制")
                changes["功能"]["F001"]["样本"]["异常恢复"] = dict(
                    输入="待核", 预期="待核", 依据等级="待核", 依据="无异常记录", 恢复条件="获准后补查")
            original_put(n, **changes)
        def driver(n, code):
            if n == 5:
                code = "from app import units\nprint({'F001':dict(正常=units('2'),保存重开=units('3'))})"
            script(n, code)
        self.put, self.script = put, driver
        self.finish()
        state = v.verdict(stage.snapshot(self.p))
        self.assertEqual(state["有效阶段"], 7)
        self.assertFalse(v.complete(state))
        self.assertIn("F001",state["原版未覆盖"])
        tasks = v.checklist(stage.snapshot(self.p),7,state)
        self.assertIn("未获原版操作证据" if has_limit else "无异常记录", str(tasks["F001"]["待办"]))
        self.assertIn("F001", state["异常恢复核对"]["待核"])
        self.assertEqual(state["异常恢复核对"]["三段读数相符"], [])

    def test_trace(self):
        self.prepare()
        files = stage.snapshot(self.p)
        one, two = [v.read(files, v.card(i)) for i in (1, 2)]
        one["入口"]["R1"] = dict(路径="/units", 行为="换算、清空", 证据="两个按钮")
        files[v.card(1)] = json.dumps(one)
        with self.assertRaisesRegex(ValueError, "独立"):
            v.contract(files, 1)
        one["入口"]["R1"].update(行为="清空", 输入="点击清空", 预期="空")
        files[v.card(1)] = json.dumps(one)
        with self.assertRaisesRegex(ValueError, "正常样本"):
            v.contract(files, 2)

    def two_entries(self):
        files = stage.snapshot(self.p)
        one, two = [v.read(files, v.card(n)) for n in (1, 2)]
        one["入口"]["R2"] = dict(路径="/batch", 行为="批处理", 输入="2", 预期="20", 证据="文档入口")
        two["复查入口"].append("R2")
        files[v.card(1)] = json.dumps(one)
        return files, two

    def test_crossed_entry(self):
        self.prepare(count=2)
        files, two = self.two_entries()
        two["功能"]["F002"]["入口"] = "R2"
        two["功能"]["F002"]["样本"]["异常恢复"]["恢复操作"] = "批处理"
        two["倒查"]["F002"]["入口"] = "R2"
        two["倒查"]["F001"]["入口"] = "R2"
        files[v.card(2)] = json.dumps(two)
        with self.assertRaisesRegex(ValueError, "F001 倒查入口不符"):
            v.material(files, 2, "prior")

    def test_authorized_exclusion(self):
        self.prepare()
        files, two = self.two_entries()
        two["排除"] = {"R2": dict(依据="用户指定范围", 用户指令="排除批处理")}
        files[v.card(2)] = json.dumps(two)
        with self.assertRaisesRegex(ValueError, "用户指令"):
            v.material(files, 2, "prior")
        target = v.target(files)
        target["请求"] += "，排除批处理"
        files[v.TARGET] = json.dumps(target)
        with self.assertRaisesRegex(ValueError, "用户指令"):
            v.contract(files, 2)
        # Legacy unlabelled targets preserve the old explicit-clause path.
        target.pop("请求性质")
        files[v.TARGET] = json.dumps(target)
        self.assertTrue(v.material(files, 2, "prior"))
        self.assertIn("R2", v.gaps(files))

    def test_unknown_behavior_not_locked(self):
        self.prepare()
        f = stage.snapshot(self.p)
        row = v.read(f, v.card(2))
        for key in v.CASES:
            with self.subTest(case=key):
                data = json.loads(json.dumps(row))
                data["功能"]["F001"]["样本"][key].update(依据等级="待核", 依据="只有假设")
                f[v.card(2)] = json.dumps(data)
                with self.assertRaisesRegex(ValueError, "待核"):
                    v.material(f, 2, "previous")
        row["功能"]["F001"]["证据等级"] = "推断"
        f[v.card(2)] = json.dumps(row)
        with self.assertRaisesRegex(ValueError, "待核"):
            v.material(f, 2, "previous")

    def test_failed_driver_cannot_be_masked(self):
        self.prepare(web=True)
        page = stage.CODE + "index.html"
        self.put(5, 入口文件=page, 页面文件=page)
        (self.p / page).write_text('<button value="10">units</button>')
        self.script(5, "raise SystemExit('static only')")
        out, ok = self.act("run")
        self.assertFalse(ok)
        self.assertIn("check.py", out["下一步"])
        self.assertIn("--fix", out["复核命令"])
        self.assertEqual(rae.subprocess.run([sys.executable, "-c", "pass"]).returncode, 0)
        self.assertEqual(self.act("status")[0]["有效阶段"], 4)
        self.script(5, "from pathlib import Path\nfactor=int(Path('04 程序源码/index.html').read_text().split(chr(34))[1])\n"
                    "print({'F001':dict(正常={'点换算按钮':str(2*factor)},异常恢复=dict(前置={'换算读数':'0'},触发后={'换算读数':'error'},恢复后={'换算读数':str(2*factor)},事件=['units']),保存重开=str(3*factor))})")
        self.assertTrue(self.act("run", "补齐入口驱动，按原三类样本全量回归")[1])
        f = stage.snapshot(self.p)
        runs = v.read(f, v.history(5))
        self.assertEqual([r["通过"] for r in runs], [False, True])
        self.assertEqual(runs[0]["样本锁"], runs[1]["样本锁"])
        self.assertTrue(v.verdict(f)["界面未覆盖"])

    def test_distinct_triggers_same_result(self):
        self.prepare(web=True)
        files = stage.snapshot(self.p)
        one, two = (v.read(files, v.card(n)) for n in (1, 2))
        one["入口"]["R2"] = dict(one["入口"]["R1"], 触发="按快捷键")
        files[v.card(1)] = json.dumps(one)
        v.contract(files, 1)
        with self.assertRaises(ValueError):
            v.contract(files, 2)
        del one["入口"]["R2"]
        files[v.card(1)] = json.dumps(one)
        two["倒查"]["F001"]["触发"] = "按快捷键"
        files[v.card(2)] = json.dumps(two)
        with self.assertRaisesRegex(ValueError, "触发"):
            v.contract(files, 2)
        expected = v.expected(files, 5)["F001"]["正常"]
        self.assertEqual(expected, {"点换算按钮": "20"})
        self.assertNotEqual(expected, {"按快捷键": "20"})
        del one["入口"]["R1"]["触发"]
        files[v.card(1)] = json.dumps(one)
        with self.assertRaisesRegex(ValueError, "触发"):
            v.contract(files, 1)

    def test_detached_web_implementation_and_retest(self):
        self.prepare(web=True)
        page = stage.CODE + "index.html"
        self.put(5, 入口文件=stage.CODE + "app.py", 页面文件=page)
        (self.p / page).write_text('<button value="10">units</button>')
        (self.p / stage.CODE / "app.py").write_text("factor=10")
        cases = "print({'F001':dict(正常={'点换算按钮':str(2*factor)},异常恢复=dict(前置={'换算读数':'0'},触发后={'换算读数':'error'},恢复后={'换算读数':str(2*factor)},事件=['units']),保存重开=str(3*factor))})"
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
        with tempfile.TemporaryDirectory() as t:
            base = Path(t).resolve()
            workspace = base / "workspace"
            workspace.mkdir()
            name = "cua-driver.exe" if os.name == "nt" else "cua-driver"
            with unittest.mock.patch.object(rae, "ROOT", workspace), unittest.mock.patch.dict(
                os.environ, {"PATH": str(workspace)}
            ):
                self.assertFalse(rae.ui_tools()["候选"])
                tool = workspace / name
                tool.write_text("this must never run")
                tool.chmod(0o700)
                self.assertFalse(rae.ui_tools()["候选"])
                tool.rename(base / name)
                os.environ["PATH"] = str(base)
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
        report = v.verdict(files)
        self.assertEqual(report["有效阶段"], 7)
        self.assertEqual(report["范围待核"][0]["入口"], "R2")
        self.assertFalse(v.complete(report))
        self.assertIn("首句", self.act("status")[0]["下一步"])
        self.assertEqual(list(v.read(files, v.review(2))["样本锁"]), ["F001"])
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
        self.assertEqual(stage.transition({}, files), 7)
        with self.assertRaises(ValueError):
            stage.transition({}, {**files, v.history(6):"[]"})
        with self.assertRaises(ValueError):
            stage.transition({}, files, paused=True)
        path = stage.CODE + "app.py"
        lock = v.independent_lock(files, "F001", [path], "2", "20", "正常")
        self.assertEqual(lock["dependencies"], {path: v.sha(files[path])})
        self.assertEqual(self.act("status")[0]["独核累计"]["已核"], 0)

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
            5, "print({'F001':{'正常':'20','异常恢复':dict(前置={'换算读数':'0'},触发后={'换算读数':'error'},恢复后={'换算读数':'20'},事件=['units']),'保存重开':'30'}})"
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

    def test_partial_resume(self):
        self.prepare(count=26)
        self.put(5, 入口文件=stage.CODE + "app.py")
        app = self.p / stage.CODE / "app.py"
        app.write_text("def units(x):return str(int(x)*10) if x.isdigit() else 'error'")
        self.script(5, "from app import units\nprint({'F001':{'正常':units('1')}})")
        result, ok = self.act("run")
        self.assertFalse(ok)
        self.assertEqual(result["差异"], self.act("status")[0]["差异"])
        self.assertIn("F026", result["差异"]["缺失"])
        self.assertEqual(len(result["功能清单"]), 26)
        self.assertIn("F001/正常", result["差异"]["不符"])
        self.assertIn("F001/保存重开", result["差异"]["缺失"])
        with self.assertRaisesRegex(ValueError, "未变"):
            self.act("run", "仅改说明")
        self.script(5, MEASURE + "print({f'F{j:03}':measure() for j in range(1,27)})")
        self.assertTrue(self.act("run", "补齐实际调用，按原输入回归")[1])
        self.assertEqual(len(v.read(stage.snapshot(self.p), v.history(5))), 2)

    def test_inventory_diff(self):
        expected = {f"F{i:03}": {"正常": "20"} for i in range(1, 27)}
        diff = v.differences(expected, {"F001": {"正常": "0"}, "extra": "x"})
        self.assertEqual(len(diff["缺失"]), 25)
        self.assertEqual(diff["多余"], ["extra"])
        self.assertEqual(diff["不符"]["F001/正常"], "结果不符")

    def test_install_link(self):
        with self.assertRaisesRegex(ValueError, "安装"):
            rae.start(stage.folder("Other"), "https://github.com/Qianyun17/Project-Replicate/tree/portable", None)

    def test_probe_dependency_and_environment(self):
        self.prepare()
        folder = self.p / "02 技术设计/探针依赖"
        folder.mkdir()
        dep = folder / "factor.txt"
        dep.write_text("11")
        self.script(4, "from pathlib import Path\nprint({'F001':str(7*int(Path('02 技术设计/探针依赖/factor.txt').read_text()))})")
        self.assertFalse(self.act("run")[1])
        env = self.p / v.BASE / "4-环境.json"
        rae.write(env, dict(能力="测试夹具", 变化="夹具重连", 核验动作="读取合成数据",
                            读回="可访问", 原生记录摘要=stage.digest("fixture")))
        self.assertFalse(self.act("run", "恢复连接，业务仍有差异")[1])
        dep.write_text("10")
        self.assertTrue(self.act("run", "修复探针依赖")[1])
        dep.write_text("12")
        self.assertEqual(self.act("status")[0]["有效阶段"], 3)

    def test_sample_extension(self):
        self.prepare()
        f = stage.snapshot(self.p)
        runs = [{"样本锁": v.sample_lock(f, 5)}]
        two = v.read(f, v.card(2))
        rows = two["功能"]
        rows["F002"] = rows["F001"]
        f[v.card(2)] = json.dumps(two)
        self.assertEqual(len(v.check_samples(f, 5, runs)), 2)
        rows.pop("F001")
        f[v.card(2)] = json.dumps(two)
        with self.assertRaisesRegex(ValueError, "F001"):
            v.check_samples(f, 5, runs)

    def test_partial_negative_control(self):
        path = v.SCRIPTS[6]
        result = rae.negative_control(path, {"F001": "a", "F002": "b"},
                                      {path: """print('{"F002":"b"}')"""})
        self.assertIn("F002", result)

    def test_stateless_web_trace_contract(self):
        self.prepare(web=True)
        f = stage.snapshot(self.p)
        side = dict(操作前="空", 操作后="20", 重开="空")
        row = dict(输入="2", 操作="点换算按钮", 原版=side, 本方=side)
        f[v.card(6)] = json.dumps({"界面对照": {"F001": row}})
        self.assertEqual(v.ui_gaps(f), ["F001"])
        for name in ("原版", "本方"):
            path = f"05 测试与验收/F001-{name}.json"
            trace = dict(编号="F001", 端=name, 工具="合成夹具", 控件="按钮", 事件="点击",
                         读回依据="夹具记录", 输入="2", 操作="点换算按钮", 成功=True, **side)
            f[path] = json.dumps(trace)
        self.assertEqual(v.ui_gaps(f), ["F001"])
        six = v.read(f, v.card(6))
        six["新样本"] = {"F001": dict(输入="4", 预期="40")}
        six["新样本实操"] = {"F001": dict(工具="夹具", 输入="4", 操作="点换算按钮", 实得="40", 读回依据="夹具记录")}
        f[v.card(6)] = json.dumps(six)
        self.assertFalse(v.ui_gaps(f))
        f[v.card(5)] = json.dumps(dict(入口文件="app"))
        f[v.card(7)] = json.dumps(dict(重开预期="空"))
        self.assertIn("第7卡交付重开", v.evidence(f, 7)["界面未覆盖"])
        f[v.card(7)] = json.dumps(dict(重开预期="空", 交付重开=dict(
            工具="夹具", 操作="重开", 入口文件="app", 实得="空", 读回依据="夹具记录")))
        self.assertFalse(v.evidence(f, 7)["界面未覆盖"])
        f[path] = json.dumps({**trace, "成功": False})
        self.assertEqual(v.ui_gaps(f), ["F001"])

    def test_literal_product_and_business_text(self):
        p = stage.folder("TodoMVC")
        url = "https://todo.example.invalid/todo/TODO"
        rae.start(p, url, None)
        rae.advance(p, "next")
        self.assertEqual(v.target(stage.snapshot(p))["链接"], url)
        for value in ("Todo List", "把 TODO 改为 Done", "待确认订单", "筛选待审核任务", "fixme.example"):
            self.assertEqual(stage.filled(value, "文案"), value)

    def test_placeholders_are_not_evidence(self):
        for value in ("待填写", "待定", "TODO", "todo: 补充", "FIXME", "TBD", "正文\n- TODO: fill"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                stage.filled(value, "记录")
        p = stage.folder("Invalid")
        with self.assertRaises(ValueError):
            rae.start(p, "https://example.invalid", "TODO")
        self.assertFalse(p.exists())

    def test_new_behavior_requires_explicit_scope(self):
        self.prepare()
        f = self.old
        two = v.read(f, v.card(2))
        two["功能"]["F001"]["决策"] = "新增"
        f[v.card(2)] = json.dumps(two)
        with self.assertRaisesRegex(ValueError, "用户指令"):
            v.contract(f, 2)
        two["功能"]["F001"]["用户指令"] = "另加手动保存"
        f[v.card(2)] = json.dumps(two)
        with self.assertRaisesRegex(ValueError, "用户指令"):
            v.contract(f, 2)
        target = v.target(f)
        target["请求"] += "，另加手动保存"
        f[v.TARGET] = json.dumps(target)
        with self.assertRaisesRegex(ValueError, "用户指令"):
            v.contract(f, 2)
        # Legacy unlabelled targets preserve the old explicit-clause path.
        target.pop("请求性质")
        f[v.TARGET] = json.dumps(target)
        v.contract(f, 2)

    def test_instruction_must_be_separate_from_link(self):
        self.prepare()
        f = self.old
        two = v.read(f, v.card(2))
        t = v.target(f)
        feature = two["功能"]["F001"]
        feature["决策"] = "新增"
        for request in (t["链接"], "复刻 + " + t["链接"], "复刻" + t["链接"], "复刻 " + t["链接"] + "，加导出"):
            for quote in ("复刻", t["链接"], "example.invalid", "units", request):
                with self.subTest(request=request, quote=quote), self.assertRaises(ValueError):
                    feature["用户指令"] = quote
                    v.contract({**f, v.TARGET: json.dumps(dict(t, 请求=request)),
                                v.card(2): json.dumps(two)}, 2)

    def test_navigation_requires_actual_history(self):
        self.prepare(web=True)
        f = self.old
        two = v.read(f, v.card(2))
        two["导航核对"] = dict(依据="页面有可返回视图", 功能=["F001"])
        f[v.card(2)] = json.dumps(two)
        view = dict(操作前="表单", 操作后="20", 重开="表单")
        row = dict(输入="2", 操作="点换算按钮", 原版=view, 本方=view)
        for side in ("原版", "本方"):
            trace = dict(编号="F001", 端=side, 工具="合成夹具", 控件="结果链接", 事件="点击",
                         读回依据="夹具记录", 输入="2", 操作="点换算按钮", 成功=True, **view)
            f[f"05 测试与验收/F001-{side}.json"] = json.dumps(trace)
        six = dict(界面对照={"F001": row}, 新样本={"F001": dict(输入="4", 预期="40")},
                   新样本实操={"F001": dict(工具="夹具", 输入="4", 操作="点换算按钮", 实得="40", 读回依据="夹具记录")})
        def missing():
            return v.ui_gaps({**f, v.card(6): json.dumps(six)})
        self.assertEqual(missing(), ["F001"])
        path = dict(入口动作="点击结果链接", 地址变化="进入结果", 后退="表单", 前进="结果", 读回依据="夹具记录")
        six["导航实操"] = {"F001": dict(原版=path, 本方=dict(path, 后退="离开页面"))}
        self.assertEqual(missing(), ["F001"])
        six["导航实操"]["F001"]["本方"] = dict(path)
        self.assertFalse(missing())


class DesignPathContract(unittest.TestCase):
    def test_no_template_bypass(self):
        c = RealRun()
        c.setUp()
        self.addCleanup(c.doCleanups)
        c.prepare_two()
        row = {k: "test " + k for k in v.spec.DESIGN}
        c.put(3, 方案={"F001":row}, 裁决="通过")
        f = stage.snapshot(c.p)
        self.assertIn("规划说明", v.template(3, f)["方案"]["F001"])
        card = v.read(f, v.card(3))
        del card["实现位置格式"]
        f[v.card(3)] = json.dumps(card)
        with self.assertRaisesRegex(ValueError, "实现位置"):
            v.check_design_paths(f, card)
        with self.assertRaisesRegex(ValueError, "实现位置"):
            v.contract(f,3)
        old = v.target(f)
        del old["实现位置核验"]
        v.contract({**f, v.TARGET:json.dumps(old)}, 3)
        row.update(实现位置=stage.CODE+"app (v1).py", 规划说明="本地")
        c.put(3, 方案={"F001":row}, 裁决="通过")
        v.contract(stage.snapshot(c.p), 3)
