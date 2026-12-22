import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3]/".agents/skills/rae-app-build/scripts"))
import independent as i
import verified as v


class Gate(unittest.TestCase):
    def setUp(self):
        self.f = {"src.py": "code", v.TARGET: "{}",
                  v.card(1): '{"入口":{"R":{}}}', v.card(2): '{"功能":{"F":{"入口":"R","样本":{}}}}',
                  v.card(3): '{"方案":{"F":{"实现位置":"src.py"}}}'}
        self.events = []

    def add_case(self, case):
        n = 10 * (1 + len(self.events))
        key = str(n)
        lock = v.independent_lock(self.f, "F", ["src.py"], "sample", "expected", case)
        pre = dict(id=key, time=n, kind="lock", feature="F", case=case, reviewer="reviewer", lock=lock)
        hashes, paths, observations = {}, {}, {}
        for role in ("original", "execution", "review"):
            path = key + role
            data = dict(binding=i.stage.digest(pre), role=role, actor="operator" if role=="execution" else "reviewer")
            if role == "review":
                data.update(reason="checked original and product observations", observations=observations, decision="实测")
            else:
                data.update(input="sample", observed="expected", trace=["read"], started=n+1, ended=n+2)
            self.f[path] = json.dumps(data)
            hashes[path] = i.sha(self.f[path])
            paths[role] = path
            if role != "review":
                observations[role] = hashes[path]
        self.events.extend([pre, dict(kind="review", id=key+"r", time=n+3, lock_id=key, operator="operator",
                                      reviewer="reviewer", decision="实测", hashes=hashes, **paths)])

    def test_current_and_history(self):
        self.assertFalse(v.independent_progress(self.f)["F"]["当前"])
        self.add_case("正常")
        self.add_case("保存重开")
        def row():
            return v.independent_progress(self.f,self.events)["F"]
        self.assertEqual(len(row()["当前"]), 2)
        self.events.append(dict(kind="withdraw", id="w", time=99, lock_id="10"))
        self.assertEqual(list(row()["当前"]), ["保存重开"])
        del self.f["30review"]
        self.assertFalse(row()["当前"])
        self.assertEqual(len(row()["历史"]), 3)

    def test_dependency_and_forged_input(self):
        self.add_case("正常")
        self.f["unrelated.py"] = "change"
        self.assertTrue(v.independent_progress(self.f,self.events)["F"]["当前"])
        self.f["src.py"] += "change"
        self.assertFalse(v.independent_progress(self.f,self.events)["F"]["当前"])

    def test_identity_and_project_self_report(self):
        self.add_case("正常")
        self.f["签收.json"] = json.dumps(self.events)
        self.assertFalse(v.independent_progress(self.f)["F"]["当前"])
        self.events[-1]["reviewer"] = self.events[-1]["operator"]
        self.assertFalse(v.independent_progress(self.f, self.events)["F"]["当前"])

    def test_unknown_journal_tail_invalidates_current(self):
        self.add_case("正常")
        self.events.append(dict(id="unknown", kind="withdraw", lock_id="missing", time=84))
        result = v.independent_progress(self.f, self.events)["F"]
        self.assertFalse(result["当前"])
        self.assertIn("保管链待核", result["状态"])

    def test_requested_scope(self):
        t = dict(链接="file:///example", 请求="复刻 file:///example，新增导出")
        row = dict(决策="新增", 用户指令="新增导出")
        v.requested_change(t, row, "F001")
        for kind in ("显式摘要", "缺参生成"):
            target = dict(t, 请求性质=kind)
            with self.assertRaises(ValueError):
                v.requested_change(target, row, "F001")
            approved = dict(目标=i.stage.digest(target), 项="F001", 动作="新增",
                            内容=i.stage.digest(row), 原句="新增导出")
            with v.trusted_scope_check(lambda request: request == approved):
                v.requested_change(target, row, "F001")
                with self.assertRaises(ValueError):
                    v.requested_change(target, row, "F001", "排除")
            with self.assertRaises(ValueError):
                v.requested_change(target, row, "F001")

    def test_target_and_scope_change(self):
        self.add_case("正常")
        self.f[v.TARGET] = '{"name":"different"}'
        self.assertFalse(v.independent_progress(self.f,self.events)["F"]["当前"])
        self.f[v.TARGET] = "{}"
        self.f[v.card(1)] = '{"入口":{"R":{"动作":"modified"}}}'
        self.assertFalse(v.independent_progress(self.f,self.events)["F"]["当前"])

    def test_visual_reopen(self):
        self.f[v.TARGET] = json.dumps(dict(名称="example", 链接="file:x", 请求="example", 版本=6, 逐项核验=1))
        trace = dict(工具="browser", 操作="reopen", 读回依据="read result", 实得="ok", 入口文件="index.html")
        self.f[v.card(7)] = json.dumps(dict(交付重开=trace, 重开预期="ok"))
        with patch.object(v,"kind",return_value="网页"), patch.object(v,"ui_gaps",side_effect=lambda f: []), patch.object(v,"gaps",return_value=[]), patch.object(v,"scope_gaps",return_value=[]):
            for five, bad in [(dict(入口文件="runner.py",页面文件="index.html"),False),
                              (dict(入口文件="runner.py",页面文件="different.html"),True),
                              (dict(入口文件="index.html"),False)]:
                self.f[v.card(5)] = json.dumps(five)
                self.assertEqual(bool(v.evidence(self.f,7)["界面未覆盖"]), bad)


class DesignFiles(unittest.TestCase):
    def test_declared_files(self):
        g = Gate()
        g.setUp()
        paths = ["04 程序源码/入口 (本地).py", "04 程序源码/core.py"]
        g.f.update(dict.fromkeys(paths, "content"))
        g.f[v.TARGET] = json.dumps({"实现位置核验": 1})
        g.f[v.card(3)] = json.dumps({"方案":{"F":{"实现位置":"\n".join(paths),"规划说明":"备注"}}})
        def lock(files):
            return i.independent_lock(g.f, "F", files, "sample", "expected", "正常")
        with self.assertRaises(ValueError):
            lock(paths[:1])
        before = lock(paths)
        self.assertEqual(set(before["dependencies"]), set(paths))
        g.f[paths[1]] += "changed"
        self.assertNotEqual(before, lock(paths))
