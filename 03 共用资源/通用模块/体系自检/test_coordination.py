import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/'.agents/skills/rae-app-build/scripts'))
import project
from coordination import dependencies, views, metrics, TASKS, IMPROVE


class Coordination(unittest.TestCase):
    def setUp(self):
        template = json.loads((ROOT/'02 应用复刻与开发/功能模板.json').read_text())
        self.rows = {f"F{i:03}": dict(template["F001"], 开发="完成", 验收="通过",
                     模板="样例组件", 模板版本="1.1", 证据=f"验收.md#F{i:03}", 人工次数=0)
                     for i in range(1,11)}

    def test_target(self):
        rows = self.rows
        rows["F010"]["方式"] = "自研"
        self.assertIn("9/10", metrics(rows))
        for field in ("模板", "模板版本", "证据"):
            value = rows["F001"][field]
            rows["F001"][field] = ""
            self.assertIn("差 1 项", metrics(rows))
            rows["F001"][field] = value
        rows["F002"]["人工"] = "待本人授权"
        self.assertIn("8/10", metrics(rows))
        self.assertIn("暂无功能", metrics({}))

    def test_queue(self):
        rows = self.rows
        rows["F001"]["验收"] = "未通过"
        rows["F002"]["依赖"] = "F001"
        rows["F003"].update(依赖="F002",开发="待开始",验收="未验证")
        tasks = views(rows)[TASKS]
        for expected in ("等待 F001","等待 F002","返工"):
            self.assertIn(expected, tasks)
        rows["F001"]["验收"] = "通过"
        self.assertIn("可分配", views(rows)[TASKS])
        for dep in ("F003", "F999"):
            rows["F001"]["依赖"] = dep
            with self.assertRaises(ValueError):
                dependencies(rows)

    def test_human(self):
        self.rows["F001"].update(人工次数=None)
        self.assertIn("未记全",metrics(self.rows))
        self.rows["F001"].update(人工次数=2,改进="自动校验格式")
        self.assertIn("2.0 次", metrics(self.rows))
        self.assertIn("自动校验格式", views(self.rows)[IMPROVE])
        self.rows["F001"]["人工次数"] = -1
        with self.assertRaises(ValueError):
            dependencies(self.rows)

    def test_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            previous = Path.cwd()
            try:
                os.chdir(tmp)
                project.run("init","P001 样例")
                with self.assertRaises(ValueError):
                    project.run("init","P001 重复")
                self.assertFalse(list(Path(tmp).rglob("*.code-workspace")))
            finally:
                os.chdir(previous)

    def test_compare(self):
        from coordination import trend
        old = self.rows
        new = {k: dict(v) for k,v in old.items()}
        new["F007"]["人工次数"] = 3
        self.assertIn("F007 +3", trend(old,new))
        self.assertIn("无新增", trend(new,new))
        with self.assertRaises(ValueError):
            trend(new,old)
        new["F007"]["人工次数"] = None
        self.assertIn("不能比较",trend(old,new))
