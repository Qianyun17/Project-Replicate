"""Only the latest complete web comparison can guide further observations."""
import copy
import unittest

import test_verified as base
from test_verified import rae, stage, v


def set_entries(run, separate):
    original = run.put

    def put(n, **data):
        if n == 2:
            for row in data["功能"].values():
                row["依赖"] = "无"
        if not separate:
            return original(n, **data)
        if n == 1:
            data["入口"]["R2"] = dict(data["入口"]["R1"], 路径="/other")
        if n == 2:
            data["范围复核"][v.AREAS[0]]["入口"].append("R2")
            data["倒查"]["F002"]["入口"] = "R2"
            for k, row in data["功能"].items():
                row["样本"] = copy.deepcopy(row["样本"])
                row["样本"]["异常恢复"].update(输入=k, 共用=[])
            data["功能"]["F002"]["入口"] = "R2"
        if n == 3:
            data["方案"]["F002"]["实现位置"] = stage.CODE + "index.html"
        original(n, **data)
    run.put = put


def fail_web(run):
    run.prepare(web=True, count=2)
    page = stage.CODE + "index.html"
    run.put(5, 入口文件=page, 页面文件=page)
    (run.p / page).write_text("<button>10</button>", encoding="utf8")
    (run.p / stage.CODE / "app.py").write_text("n=1", encoding="utf8")
    run.script(5, """from pathlib import Path
n=int(Path('04 程序源码/index.html').read_text().split('>')[1].split('<')[0])
print({k:dict(正常={'点换算按钮':str(2*n)},
              异常恢复=dict(前置={'换算读数':'0'},触发后={'换算读数':'error'},恢复后={'换算读数':str(2*n)},事件=['units']),
              保存重开=str(3*n+i)) for i,k in enumerate(['F001','F002'])})""")
    run.assertFalse(run.act("run")[1])


class WebRoute(unittest.TestCase):
    def fixture(self, separate=False):
        run = base.RealRun()
        run.setUp()
        self.addCleanup(run.doCleanups)
        set_entries(run, separate)
        fail_web(run)
        return run

    def test_readonly(self):
        run = self.fixture()
        before = stage.snapshot(run.p)
        info = run.act("status")[0]
        self.assertEqual(info["有效阶段"], 4)
        route = info["网页对照分流"]
        self.assertEqual(route["本轮相符"], ["F001"])
        self.assertEqual(route["本轮差异"], ["F002"])
        self.assertEqual(route["关联差异待核"], ["F001"])
        self.assertEqual(route["未见关联待实核"], [])
        self.assertEqual(stage.snapshot(run.p), before)
        (run.p / rae.intake.NOTE).write_text("用户暂停本次复刻。", encoding="utf8")
        self.assertNotIn("网页对照分流", run.act("status")[0])

    def test_candidates_only(self):
        run = self.fixture(True)
        files = stage.snapshot(run.p)
        self.assertEqual(rae.web_route(files)["未见关联待实核"], ["F001"])
        self.assertEqual(rae.web_route({**files, stage.HOLD:"暂停"}), {})
        self.assertEqual(rae.web_route({**files, rae.intake.NOTE:"用户撤回此任务。"}), {})

    def test_evidence(self):
        run = self.fixture()
        files = stage.snapshot(run.p)
        path = v.history(5)
        rows = v.read(files, path)
        for field, value in [("撤除成品", "超时"), ("撤除界面入口", None), ("退出码", False),
                             ("版本", "a"*64), ("复测自", "x"), ("日志摘要", ""), ("样本锁", {}),
                             ("执行依据", "b"*64), ("时间", 0)]:
            with self.subTest(field=field):
                broken = [{**rows[-1], field:value}]
                report = rae.web_route({**files, path:rae.dump(broken).decode()})
                self.assertNotIn("本轮相符", report)
        for loc in ([], ["F002"], ["F001", "正常"]):
            bad = copy.deepcopy(rows)
            target = bad[-1]["实得"]
            for key in loc:
                target = target[key]
            target.pop(next(iter(target)))
            self.assertNotIn("本轮相符", rae.web_route({**files, path:rae.dump(bad).decode()}))
        for name in (stage.CODE+"app.py", v.SCRIPTS[5]):
            self.assertNotIn("本轮相符", rae.web_route({**files, name:files[name]+" "}))

    def test_dependencies(self):
        features = {k:dict(依赖="无") for k in "ABCDEF"}
        self.assertEqual(rae.web_dependencies(
            {"A":{"x"}, "B":{"x","y"}, "C":{"y"}, "D":{"z"}, "E":{"w"}, "F":{"w"}}, features, {"A"}),
            (["B","C"], ["E","F"], ["D"]))

        files = {k:{k} for k in features}
        features["B"]["依赖"] = "A"
        features["C"]["依赖"] = "B"
        for key in ["A", "C"]:
            self.assertEqual(rae.web_dependencies(files, features, {key})[0], sorted(set("ABC") - {key}))
        features["C"]["依赖"] = "未知"
        with self.assertRaises(ValueError):
            rae.web_dependencies(files, features, {"A"})

    def test_pair(self):
        run = base.RealRun()
        run.setUp()
        self.addCleanup(run.doCleanups)
        run.put(1, 产品形态="网页")
        self.assertIn("成对", run.act("status")[0]["触发核对"])
