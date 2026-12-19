import json, tempfile, unittest
from pathlib import Path
import test_workflow as w
import cycle as c


class Cases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.ctrl = c.Controller(self.home)
        self.addCleanup(self.ctrl.db.close)

    def test_learn(self):
        self.assertEqual(len(self.ctrl.learn("p", "失败： a b\n经验： a  b")), 1)
        self.assertTrue(self.ctrl.adopt(w.ROOT, "next"))

    def test_review(self):
        p = self.home / c.continuity.CATALOG
        p.parent.mkdir()
        p.write_bytes(b"{}")
        item = dict(next(iter(c.continuity.catalog(w.ROOT).values())))
        item["状态"] = "已撤回"
        with self.assertRaises(ValueError):
            c.promote(self.home, "I100", item, c.sha(b"{}"), lambda *a: False, None)
        self.assertEqual(
            c.promote(
                self.home, "I100", item, c.sha(b"{}"), lambda *a: True, "fixture"
            ),
            {},
        )

    def test_claim(self):
        other = c.Controller(self.home)
        self.addCleanup(other.db.close)

        def work(key):
            self.assertEqual(other.run(key, {}, None), "执行中")
            return {"ok": True}

        self.assertTrue(self.ctrl.run("once", {}, work)["ok"])
        self.assertEqual(other.run("once", {}, None), {"ok": True})

    def test_jobs(self):
        class Worker:
            def __init__(self, ok):
                self.ok = ok

            def connected(self):
                return True

            def execute(self, key):
                return {"ok": self.ok}

            def recover(self, key):
                return None

        pool = {"a": Worker(False), "b": Worker(True)}
        self.assertTrue(self.ctrl.run("x", pool, None)["ok"])
        self.assertTrue(self.ctrl.run("x", {}, None)["ok"])
        self.assertTrue(self.ctrl.run("self", {}, lambda key: {"ok": True})["ok"])
        self.ctrl.db.execute("insert into jobs values('late','running','a',0,1,'')")
        self.assertIn("未知", self.ctrl.run("late", pool, None))
        pool["a"].recover = lambda k: {"ok": True}
        self.assertTrue(self.ctrl.run("late", pool, None)["ok"])

    def test_deps(self):
        state = []

        def call():
            return self.ctrl.dependencies(
                "p",
                {"env": lambda: bool(state), "login": lambda: False},
                {"env": lambda: state.append(1)},
            )

        self.assertEqual(list(call()), ["login"])
        self.assertEqual(call()["login"], "等待原请求")

    def test_sync(self):
        state = dict(local=1, github=2, notion=3)
        readers = {k: lambda k=k: state[k] for k in state}
        writers = {"local": lambda v: state.update(local=v)}
        target = dict(state, local=2)
        self.assertIn(
            "冲突", c.reconcile(dict(state, local=0), target, readers, writers)
        )
        self.assertEqual(c.reconcile(state.copy(), target, readers, writers), target)

    def test_module(self):
        def add(v, t="assert inc(1)==2"):
            c.module(self.home, "def inc(x):return x+1", "inc", "MIT\nfixture", v, t)

        add("1.0.0")
        add("1.1.0")
        with self.assertRaises(ValueError):
            add("2.0.0")
        with self.assertRaises(ValueError):
            add("1.2.0", "assert False")
        pointer = self.home / "inc.json"
        c.rollback(pointer, lambda p: (p / "module.py").is_file())
        self.assertEqual(json.loads(pointer.read_bytes())["version"], "1.0.0")

    def test_failure(self):
        (self.home / "tests").mkdir()
        (self.home / "tests/test_error.py").write_text("raise ValueError('fixture')")
        result = c.regression(self.home)
        self.assertFalse(result["ok"])
        self.assertIn("fixture", Path(result["log"]).read_text())


class Delivery(unittest.TestCase):
    setUp = w.Local.setUp

    def revalidate(self):
        self.files.pop(w.s.STATE)
        for n in range(1, 8):
            self.files = w.base.complete(self.files, n)
        (self.p / w.s.STATE).write_text(self.files[w.s.STATE])

    def test_bundle(self):
        package = c.bundle(self.p, self.files, "a" * 40, "b" * 64)
        self.assertNotIn(self.p.name, str(package))
        self.assertEqual(package["进度"], 7)

    def test_release(self):
        entry = w.s.CODE + "fixture.py"
        config = dict(入口=entry, 类型="python", 文件=[entry])
        c.release(self.p, self.files, config, lambda p: (p / entry).exists())
        pointer = c.delivery.OUT / (c.sha(self.p.name.encode()) + ".json")
        before = pointer.read_bytes()
        self.files[entry] += "\n"
        (self.p / entry).write_text(self.files[entry])
        self.revalidate()
        with self.assertRaisesRegex(ValueError, "新版未通过"):
            c.release(self.p, self.files, config, lambda p: False)
        self.assertEqual(before, pointer.read_bytes())

    def test_chain(self):
        db = c.Controller(Path(".local"))
        self.addCleanup(db.db.close)
        package = c.bundle(self.p, self.files, "a" * 40, "b" * 64)
        result = c.inspect_project(db, w.ROOT, self.p, self.files, package)
        self.assertEqual(result["阶段"], 7)
        self.assertTrue(result["函数待审"])
        key = result["已加载"][0]
        self.assertEqual(
            c.effect(db, w.ROOT, self.p.name, key, 4, 2, "fixture")["after"], 2
        )
        with self.assertRaises(ValueError):
            c.effect(db, w.ROOT, "other", key, 4, 2, "fixture")

    def test_resume_cli(self):
        import argparse, workflow
        from unittest.mock import patch
        import start

        args = argparse.Namespace(action="cycle", project=self.p.name, input=None)
        with (
            patch.object(
                start, "doctor", return_value={"提交": "a" * 40, "方法摘要": "b" * 64}
            ),
            patch.object(c.continuity, "catalog", return_value={}),
        ):
            result = workflow.execute(args)
            args.input = Path(result["交接包"])
            self.assertEqual(workflow.execute(args)["差异"], [])
            args.input.write_text("{}")
            self.assertTrue(workflow.execute(args)["差异"])

    def test_update(self):
        entry = w.s.CODE + "fixture.py"
        config = dict(入口=entry, 类型="python", 文件=[entry])
        old = c.release(self.p, self.files, config, c.installed)
        pointer = c.delivery.OUT / (c.sha(self.p.name.encode()) + ".json")
        user = c.delivery.OUT / old["sha256"] / "user.txt"
        user.write_text("preserve")
        self.files[entry] += "\n"
        (self.p / entry).write_text(self.files[entry])
        self.revalidate()
        c.release(self.p, self.files, config, c.installed)
        c.rollback(pointer, c.installed)
        self.assertEqual(json.loads(pointer.read_bytes())["version"], old["sha256"])
        self.assertEqual(user.read_text(), "preserve")
