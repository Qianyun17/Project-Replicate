"""Regression checks for public section files and stage-seven entry identity."""
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import quote
import unittest

import test_delivery_scope as git_fixture
import test_verified as fixtures

s, v, rae = fixtures.stage, fixtures.v, fixtures.rae
import project_layout


class Layout(unittest.TestCase):
    setUp = git_fixture.DeliveryScopeTest.setUp
    git_run = git_fixture.DeliveryScopeTest.git_run
    write = git_fixture.DeliveryScopeTest.write
    commit = git_fixture.DeliveryScopeTest.commit

    def test_begin_body_and_git_sections(self):
        root = self.work.resolve() / "04 复刻项目总站/Layout"
        rae.start(root, "https://example.invalid/layout", None, layout=True)
        files = s.snapshot(root)
        self.assertEqual(s.sources(files), {})
        self.assertFalse(project_layout.missing_sections(files))
        self.assertTrue(v.new_layout(files))
        for folder in project_layout.SECTIONS:
            self.assertIn(quote(folder + "/README.md"), files["README.md"])
        self.git_run("git", "add", *(str(root / folder / "README.md") for folder in project_layout.SECTIONS))
        tree = self.git_run("git", "ls-tree", "-rz", self.git_run("git", "write-tree").decode().strip())
        self.assertEqual(tree.count(b"100644 blob "), 9)

    def test_prepare_old_upload_and_keep_author_text(self):
        prefix = "04 复刻项目总站/Layout/"
        self.write(s.BOARD_HOLDS, "{}")
        self.write(prefix + "README.md", "# Manual\n\n[Old path](examples/demo.md)\n")
        self.write(prefix + "examples/demo.md", "Existing case")
        self.write(prefix + "05 测试与验收/outcome.md", "未通过")
        self.commit()
        base = self.git_run("git", "rev-parse", "HEAD").decode().strip()
        script = git_fixture.SOURCE.parent / "upload.py"
        command = [sys.executable, "-B", "-X", "utf8", str(script), "Layout"]
        self.git_run(*command, "--prepare-layout")
        self.git_run("git", "add", "--", prefix)
        index = self.git_run("git", "write-tree")
        self.git_run(*command, "--prepare-layout")
        self.git_run("git", "add", "--", prefix)
        self.assertEqual(self.git_run("git", "write-tree"), index)
        subprocess.run(command, cwd=self.work, env=self.env, check=True, stdout=subprocess.PIPE,
                       input=json.dumps({"实际验收结果": "未通过"}).encode())
        self.commit()
        output = self.git_run(sys.executable, "-B", "-X", "utf8", str(script.with_name("check_pr.py")),
                              base, "HEAD")
        self.assertIn("项目验收另计", output.decode())
        files = s.snapshot(self.work.resolve() / prefix)
        self.assertFalse(project_layout.missing_sections(files))
        self.assertIn("[Old path](examples/demo.md)", files["README.md"])
        self.assertEqual(files["examples/demo.md"], "Existing case")
        self.assertEqual(files["05 测试与验收/outcome.md"], "未通过")
        self.assertFalse(v.new_layout(files))

    def test_staged_layout_requires_nonempty_material_and_valid_links(self):
        import upload
        prefix = "04 复刻项目总站/Layout/"
        section = "07 成品与交付/交付手册.md"
        files = {
            "00 项目管理/empty.md": "",
            "01 产品需求/blank.md": "\n   \n",
            "02 技术设计/方案.md": "有效资料",
            section: "# 自定义名称\n\n成品启动与限制。\n",
            "README.md": f"[失效](02%20技术设计/缺失.md)\n[说明](./{quote(section)})",
        }
        for name, body in files.items():
            self.write(prefix + name, body)
        self.commit()
        old = Path.cwd()
        try:
            os.chdir(self.work)
            files, readme, notes = upload.layout_material(upload.entries(Path(prefix), "HEAD"))
            missing, unlinked, no_notes = project_layout.layout_gaps(files, readme, notes)
            self.assertIn("00 项目管理", missing)
            self.assertIn("01 产品需求", missing)
            self.assertEqual(unlinked, ["02 技术设计"])
            self.assertFalse(no_notes)
            self.assertTrue(project_layout.layout_gaps(files, readme, set())[2])
            project_layout.prepare(Path(prefix), files, upload=True, delivery_notes=notes)
            self.assertFalse((Path(prefix) / project_layout.OVERVIEW).exists())
        finally:
            os.chdir(old)


class DeliveryModes(unittest.TestCase):
    source = s.CODE + "app.py"
    artifact = v.ARTIFACT + "app.py"
    case = v.CASES_FOLDER + "notes.md"

    def files(self, mode, entry="", manual=""):
        return {v.card(5): json.dumps({"入口文件": self.source}),
                v.card(7): json.dumps({"交付布局": 1, "交付模式": mode, "交付入口": entry,
                                       "案例文件": [self.case]}),
                v.MANUAL: manual, self.source: "source", self.case: "example"}

    def test_modes_and_missing_assets(self):
        source = self.files("源码")
        self.assertEqual(v.release_entry(source), self.source)
        package = self.files("成品", self.artifact, "交付入口 " + self.artifact)
        with self.assertRaisesRegex(ValueError, "实际 07 成品入口"):
            v.release_entry(package)
        package[self.artifact] = "artifact"
        self.assertEqual(v.delivery(package), (self.artifact, {self.artifact: "artifact"}))
        self.assertEqual(v.release_entry(package), self.artifact)
        for bad in (v.PACKAGE + "loose.py", v.ARTIFACT + "con.py", v.ARTIFACT + "APP.py",
                    v.ARTIFACT + "../escape", v.ARTIFACT + "bad?.py"):
            with self.subTest(path=bad), self.assertRaises(ValueError):
                v.delivery({**package, bad: "unexpected"})
        with self.assertRaisesRegex(ValueError, "源码模式"):
            v.delivery({**source, self.artifact: "ambiguous"})
        with self.assertRaisesRegex(ValueError, "使用说明冲突"):
            v.delivery({**package, v.MANUAL: "交付入口 " + self.source})
        with self.assertRaisesRegex(ValueError, "布局和源码或成品模式"):
            v.delivery({**source, v.card(7): "{}", project_layout.OVERVIEW: project_layout.LAYOUT_MARK})

    def test_cases_need_exact_classification_and_cannot_be_dependencies(self):
        package = self.files("成品", self.artifact, "交付入口 " + self.artifact)
        package[self.artifact] = "artifact"
        declared = v.read(package, v.card(7))
        for edit, reason in (
            ({"案例文件": []}, "未归类"),
            ({"交付入口": self.case}, "案例与启动入口"),
            ({"交付依赖": [self.case]}, "运行依赖冲突"),
        ):
            with self.subTest(edit=edit), self.assertRaisesRegex(ValueError, reason):
                v.delivery({**package, v.card(7): json.dumps({**declared, **edit})})

    def test_old_source_prepare_keeps_runtime_and_original_receipt(self):
        project = fixtures.RealRun()
        project.setUp()
        self.addCleanup(project.doCleanups)
        project.finish()
        before = s.snapshot(project.p)
        run_bytes = (project.p / v.history(7)).read_bytes()
        self.assertEqual(v.verdict(before)["有效阶段"], 7)
        project_layout.prepare(project.p, before, upload=True)
        after = s.snapshot(project.p)
        self.assertEqual(v.delivery(after), ("", {}))
        self.assertEqual((project.p / v.history(7)).read_bytes(), run_bytes)
        self.assertEqual(v.verdict({**after, "README.md": before["README.md"]})["有效阶段"], 7)
        self.assertIn("版本变化", v.verdict(after)["下一步"])
        with self.assertRaisesRegex(ValueError, "现有07交付入口"):
            v.delivery({**after, project_layout.OVERVIEW: "手写文件可能属于运行载荷"})

    def test_stage_seven_uses_package_and_binding(self):
        project = fixtures.RealRun()
        project.setUp()
        self.addCleanup(project.doCleanups)
        project.finish()
        path = project.p / self.artifact
        path.parent.mkdir()
        path.write_text("print(90)", encoding="utf8")
        case = project.p / self.case
        case.parent.mkdir()
        case.write_text("Example", encoding="utf8")
        with (project.p / v.MANUAL).open("a", encoding="utf8") as manual:
            manual.write("\n交付入口 " + self.artifact + "\n")
        project.put(7, 交付布局=1, 交付模式="成品", 交付入口=self.artifact, 案例文件=[self.case],
                    重开预期="90", 重开依据="原工具重启记录", 依据等级="实测")
        driver = ("import json, subprocess, sys\n"
                  f"run = subprocess.run([sys.executable, {self.artifact!r}], capture_output=True, check=True)\n"
                  "print(json.dumps({'重开':run.stdout.decode().strip()}))")
        (project.p / v.SCRIPTS[7]).write_text(driver, encoding="utf8")
        self.assertTrue(project.act("run")[1])
        self.assertEqual(project.act("status")[0]["启动"], self.artifact)
        case.write_text("Changed example", encoding="utf8")
        self.assertEqual(project.act("status")[0]["有效阶段"], 6)
