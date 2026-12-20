import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1] / ".agents/skills/rae-app-build/scripts/delivery_scope.py"
spec = importlib.util.spec_from_file_location("delivery_scope", SOURCE)
scope = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scope)


class DeliveryScopeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.origin = self.home / "origin.git"
        self.work = self.home / "work"
        self.env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_CEILING_DIRECTORIES=str(self.home), GIT_TERMINAL_PROMPT="0",
                        GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="test@example.invalid",
                        GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="test@example.invalid",
                        GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.hooksPath",
                        GIT_CONFIG_VALUE_0=os.devnull)
        self.git_run("git", "init", "--bare", str(self.origin), cwd=self.home)
        self.git_run("git", "init", "-b", "main", str(self.work), cwd=self.home)
        self.write("README.md", "base\n")
        self.git_run("git", "add", "README.md")
        self.git_run("git", "commit", "-m", "base")
        self.git_run("git", "remote", "add", "origin", str(self.origin))
        self.git_run("git", "push", "origin", "main")
        self.git_run("git", "fetch", "origin", "main")
        self.git_run("git", "switch", "-c", "delivery")

    def git_run(self, *args, cwd=None):
        return subprocess.run(args, cwd=cwd or self.work, env=self.env, check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout

    def write(self, name, data):
        path = self.work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data)

    def commit(self):
        self.git_run("git", "add", "-A")
        self.git_run("git", "commit", "-m", "delivery")

    def test_private_review_ignored_and_forced_add_rejected(self):
        private = "04 复刻项目总站/Example/00 项目管理/本机独验/review/example.json"
        public = "04 复刻项目总站/Example/00 项目管理/验收结论.md"
        self.write(".gitignore", (SOURCE.parents[4] / ".gitignore").read_text(encoding="utf8"))
        self.git_run("git", "add", ".gitignore")
        self.git_run("git", "commit", "-m", "ignore private receipts")
        base = self.git_run("git", "rev-parse", "HEAD").decode().strip()
        self.write(private, "{}")
        self.write(public, "summary")
        self.commit()
        self.assertEqual(scope.inspect(self.work, "Example", base=base)["changed"], [public])
        self.assertEqual((self.work / private).read_text(), "{}")
        self.git_run("git", "add", "-f", "--", private)
        self.git_run("git", "commit", "-m", "synthetic forced receipt")
        with self.assertRaisesRegex(ValueError, "私件"):
            scope.inspect(self.work, "Example", base=base)

    def test_local_merge_and_branch_cleanup(self):
        self.write("04 复刻项目总站/Example/app.py", "print(1)\n")
        self.write("05 问题与改进/复刻问题/Example/README.md", "open\n")
        self.commit()
        result = scope.inspect(self.work, "Example")
        self.assertEqual(len(result["changed"]), 2)
        self.git_run("git", "switch", "main")
        self.git_run("git", "merge", "--no-ff", "delivery", "-m", "local merge")
        self.git_run("git", "branch", "-d", "delivery")
        self.assertIn(b"Example/app.py", self.git_run("git", "ls-tree", "-r", "--name-only", "HEAD"))
        self.assertNotIn(b"delivery", self.git_run("git", "branch", "--list", "delivery"))

    def test_index_matches_all_committed_public_revisions(self):
        module = importlib.util.spec_from_file_location("local_issues", SOURCE.parents[4] / "issue_workflow.py")
        issues = importlib.util.module_from_spec(module)
        module.loader.exec_module(issues)
        self.write("04 复刻项目总站/Example/app.py", "print(1)\n")
        self.write(".git/info/exclude", ".local/\n")
        row = issues.record(self.work, "Example", "private", "not published", [])
        info = issues.share(self.work, row["id"], "复刻问题", "public", "Example")
        snapshot = self.work / info["path"]
        index = snapshot.parent.parent / "index.json"
        original = index.read_bytes()
        self.commit()
        self.assertEqual(len(scope.inspect(self.work, "Example")["changed"]), 3)
        issues.transition(self.work, row["id"], 1, "fixed", "fix", [info["path"]])
        issues.share(self.work, row["id"], "复刻问题", "public fix", "Example")
        good = index.read_bytes()
        for label, payload in (("stale", original), ("missing", None), ("empty", b'{"public_project":"Example","issues":[]}')):
            if payload is None:
                index.unlink()
            else:
                index.write_bytes(payload)
                with self.subTest(local=label), self.assertRaises(ValueError):
                    issues.public_list(self.work, "Example")
            self.commit()
            index.write_bytes(good)
            self.assertEqual(issues.public_list(self.work, "Example")["issues"][0]["revision"], 2)
            with self.subTest(committed=label), self.assertRaisesRegex(ValueError, "公开"):
                scope.inspect(self.work, "Example")
        self.commit()
        self.assertEqual(len(scope.inspect(self.work, "Example")["changed"]), 4)
        snapshot.write_bytes(b"changed")
        self.commit()
        with self.assertRaisesRegex(ValueError, "公开"):
            scope.inspect(self.work, "Example")

    def test_rejects_other_project_and_private(self):
        self.write("04 复刻项目总站/Example/app.py", "print(1)\n")
        self.write("04 复刻项目总站/Other/app.py", "print(2)\n")
        self.commit()
        with self.assertRaisesRegex(ValueError, "范围外"):
            scope.inspect(self.work, "Example")
        self.git_run("git", "rm", "-r", "04 复刻项目总站/Other")
        self.write("04 复刻项目总站/Example/.env", "SECRET=x\n")
        self.commit()
        with self.assertRaisesRegex(ValueError, "私件"):
            scope.inspect(self.work, "Example")

    def test_rejects_symlink_if_filesystem_supports_it(self):
        self.write("04 复刻项目总站/Example/app.py", "print(1)\n")
        link = self.work / "04 复刻项目总站/Example/link"
        try:
            os.symlink("app.py", link)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"本机不允许创建测试符号链接: {error}")
        self.commit()
        mode = self.git_run("git", "ls-files", "-s", "--", "04 复刻项目总站/Example/link")
        if not mode.startswith(b"120000 "):
            self.skipTest("本机 Git 将符号链接存为普通文件，无法验证链接对象拒绝")
        with self.assertRaisesRegex(ValueError, "链接"):
            scope.inspect(self.work, "Example")

    def test_rejects_windows_unsafe_project_name(self):
        for name in ("CON", "aux.txt", "bad:name", "trailing."):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "项目名"):
                scope.inspect(self.work, name)


    def published_base(self):
        directory = "05 问题与改进/复刻问题/Example/"
        key = "I-0123456789ab"
        self.write(directory.replace("Example/", "Example2/") + key + "/1.md", "other")
        self.write(directory + key + "/1.md", "first")
        self.write(directory + key + "/3.md", "third")
        self.reindex(directory, key)
        self.commit()
        base = self.git_run("git", "rev-parse", "HEAD").decode().strip()
        self.write("04 复刻项目总站/Example/README.md", "delivery")
        return base, directory, key

    def reindex(self, directory, key):
        import hashlib
        import json
        versions = sorted((self.work / directory / key).glob("*.md"))
        rows = [dict(revision=int(p.stem), sha256=hashlib.sha256(p.read_bytes()).hexdigest())
                for p in versions]
        item = dict(rows[-1], id=key, path=key + "/" + versions[-1].name, published_revisions=rows)
        self.write(directory + "index.json", json.dumps(dict(public_project="Example", issues=[item])))

    def test_reject_reindexed_rewrite_and_removal(self):
        base, directory, key = self.published_base()
        name = directory + key + "/1.md"
        self.write(name, "rewritten")
        self.reindex(directory, key)
        self.commit()
        with self.assertRaisesRegex(ValueError, "基线公开快照"):
            scope.inspect(self.work, "Example", base=base)
        (self.work / name).unlink()
        self.reindex(directory, key)
        self.commit()
        with self.assertRaisesRegex(ValueError, "基线公开快照"):
            scope.inspect(self.work, "Example", base=base)
        self.git_run("git", "rm", "-r", directory)
        self.commit()
        with self.assertRaisesRegex(ValueError, "基线公开快照"):
            scope.inspect(self.work, "Example", base=base)

    def test_append_and_restored_history(self):
        base, directory, key = self.published_base()
        self.write(directory + key + "/6.md", "next")
        self.write(directory + "README.md", "notes")
        self.reindex(directory, key)
        self.commit()
        self.assertNotIn("review", scope.inspect(self.work, "Example", base=base))
        name = directory + key + "/3.md"
        self.git_run("git", "switch", "-c", "side")
        self.write(name, "temporary")
        self.commit()
        self.git_run("git", "switch", "delivery")
        self.git_run("git", "merge", "-s", "ours", "side", "-m", "discard")
        self.assertEqual(scope.inspect(self.work, "Example", base=base)["review"], [name])

    def test_removed_private_and_other_history(self):
        app = "04 复刻项目总站/Example/app.py"
        for name, reason in [
            ("04 复刻项目总站/Example/00 项目管理/本机独验/run.json", "私件"),
            ("04 复刻项目总站/Other/app.py", "范围外"),
            ("05 问题与改进/复刻问题/Example/draft.txt", "非规范"),
        ]:
            with self.subTest(name=name):
                base = self.git_run("git", "rev-parse", "HEAD").decode().strip()
                self.write(name, "temporary")
                self.commit()
                first = self.git_run("git", "rev-parse", "HEAD").decode().strip()
                (self.work / name).unlink()
                self.write(app, first)
                self.commit()
                with self.assertRaisesRegex(ValueError, first + ".*" + reason):
                    scope.inspect(self.work, "Example", base=base)

    def test_side_branch_discarded_by_merge(self):
        self.git_run("git", "switch", "-c", "side")
        self.write("04 复刻项目总站/Other/mock", "outside")
        self.commit()
        self.git_run("git", "switch", "delivery")
        self.write("04 复刻项目总站/Example/app.py", "ok")
        self.commit()
        self.git_run("git", "merge", "-s", "ours", "side", "-m", "discarded")
        with self.assertRaisesRegex(ValueError, "新增提交.*范围外"):
            scope.inspect(self.work, "Example")

    def test_merge_resolution_later_deleted(self):
        self.git_run("git", "switch", "-c", "side")
        self.write("04 复刻项目总站/Example/other.py", "side")
        self.commit()
        self.git_run("git", "switch", "delivery")
        self.write("04 复刻项目总站/Example/app.py", "ok")
        self.commit()
        self.git_run("git", "merge", "--no-commit", "--no-ff", "side")
        name = "04 复刻项目总站/Example/.env"
        self.write(name, "synthetic")
        self.commit()
        (self.work / name).unlink()
        self.commit()
        with self.assertRaisesRegex(ValueError, "新增提交.*私件"):
            scope.inspect(self.work, "Example")

    def test_intermediate_mode(self):
        path = "04 复刻项目总站/Example/app.py"
        blob = self.git_run("git", "hash-object", "-w", "README.md").decode().strip()
        self.git_run("git", "update-index", "--add", "--cacheinfo", "120000," + blob + "," + path)
        self.git_run("git", "commit", "-m", "temporary link")
        self.write(path, "ok")
        self.commit()
        with self.assertRaisesRegex(ValueError, "链接"):
            scope.inspect(self.work, "Example")

    def test_local_history_with_old_side_branch(self):
        self.git_run("git", "branch", "side")
        self.write("README.md", "already in base")
        self.commit()
        base = self.git_run("git", "rev-parse", "HEAD").decode().strip()
        self.git_run("git", "switch", "side")
        path = "04 复刻项目总站/Example/a b.py"
        self.write(path, "old")
        self.commit()
        self.git_run("git", "commit", "--allow-empty", "-m", "empty")
        self.write(path, "new")
        self.commit()
        self.git_run("git", "switch", "delivery")
        self.git_run("git", "merge", "--no-ff", "side", "-m", "local")
        self.assertEqual(scope.inspect(self.work, "Example", base=base)["changed"], [path])


if __name__ == "__main__":
    unittest.main()
