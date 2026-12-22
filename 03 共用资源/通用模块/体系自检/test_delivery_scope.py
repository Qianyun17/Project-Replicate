import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[3] / ".agents/skills/rae-app-build/scripts/delivery_scope.py"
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

    def test_only_exact_guide_move(self):
        old = "04 复刻项目总站/OpenRefine/06 部署与运行/GoogleSheets凭据说明.md"
        new = old.replace("凭据", "接入")
        self.write(old, "public")
        self.commit()
        base = self.git_run("git", "rev-parse", "HEAD").decode().strip()
        blob = self.git_run("git", "rev-parse", "HEAD:" + old).decode().strip()
        (self.work / old).rename(self.work / new)
        self.commit()

        def inspect():
            return scope.inspect(self.work, "OpenRefine", base=base)

        with self.assertRaisesRegex(ValueError, "私件"):
            inspect()
        with patch.object(scope, "_GUIDE_BLOB", blob):
            self.assertCountEqual(inspect()["changed"], [old, new])
            with self.assertRaisesRegex(ValueError, "范围外"):
                scope.inspect(self.work, "Example", base=base)
            self.write(new, "modified")
            self.commit()
            with self.assertRaisesRegex(ValueError, "私件"):
                inspect()
            self.write(new, "public")
            self.write("04 复刻项目总站/OpenRefine/密钥.md", "private")
            self.commit()
            with self.assertRaisesRegex(ValueError, "密钥"):
                inspect()

            self.git_run("git", "switch", "-c", "split", base)
            (self.work / old).unlink()
            self.commit()
            with self.assertRaisesRegex(ValueError, "私件"):
                inspect()
            self.write(new, "public")
            self.commit()
            with self.assertRaisesRegex(ValueError, "新增提交.*私件"):
                inspect()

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
        self.write("04 复刻项目总站/Example/问题与修复/README.md", "open\n")
        self.commit()
        result = scope.inspect(self.work, "Example")
        self.assertEqual(len(result["changed"]), 2)
        self.git_run("git", "switch", "main")
        self.git_run("git", "merge", "--no-ff", "delivery", "-m", "local merge")
        self.git_run("git", "branch", "-d", "delivery")
        self.assertIn(b"Example/app.py", self.git_run("git", "ls-tree", "-r", "--name-only", "HEAD"))
        self.assertNotIn(b"delivery", self.git_run("git", "branch", "--list", "delivery"))

    def test_legacy_05_history_must_stay_outside_new_delivery(self):
        legacy = "05 问题与改进/复刻问题/Example.md"
        self.write(legacy, "legacy product issue")
        self.commit()
        base = self.git_run("git", "rev-parse", "HEAD").decode().strip()
        self.write("04 复刻项目总站/Example/app.py", "print(1)\n")
        self.commit()
        scope.inspect(self.work, "Example", base=base)
        (self.work / legacy).unlink()
        self.commit()
        with self.assertRaisesRegex(ValueError, "交付范围外"):
            scope.inspect(self.work, "Example", base=base)

    def test_index_matches_all_committed_public_revisions(self):
        module = importlib.util.spec_from_file_location("local_issues", SOURCE.parents[4] / "00 工作台/系统配置/issue_workflow.py")
        issues = importlib.util.module_from_spec(module)
        module.loader.exec_module(issues)
        self.write("04 复刻项目总站/Example/app.py", "print(1)\n")
        self.write(".git/info/exclude", ".local/\n")
        row = issues.record(self.work, "Example", "private", "not published", [], "复刻问题")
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
        directory = "04 复刻项目总站/Example/问题与修复/"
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

    def test_batch_history_and_exact_set(self):
        import hashlib
        base, directory, key = self.published_base()
        self.commit()

        def check(*rows):
            return scope.inspect(self.work, "Example", base=base,
                                 expected=dict(public_project="Example", issues=list(rows)))

        def row(n, raw):
            return dict(id=key, revision=n, sha256=hashlib.sha256(raw).hexdigest())

        old = row(1, b"first")
        nxt = row(6, b"next")
        self.assertEqual(check()["expected_checked"], 0)
        self.assertEqual(check(old)["expected_checked"], 1)
        with self.assertRaises(ValueError):
            check(nxt)
        self.write(directory + key + "/6.md", "next")
        self.reindex(directory, key)
        self.commit()
        self.assertEqual(check(old, nxt)["expected_checked"], 2)
        self.assertEqual(check(nxt)["expected_checked"], 1)
        with self.assertRaises(ValueError):
            check()
        with self.assertRaises(ValueError):
            check(nxt, row(1, b"not first"))
        with self.assertRaises(ValueError):
            check(nxt, nxt)
        with self.assertRaises(ValueError):
            check(row(6, b"next\n"))
        self.write(directory + key + "/6.md", "replacement")
        self.reindex(directory, key)
        self.commit()
        with self.assertRaises(ValueError):
            check(nxt)

    def test_batch_cli_and_index(self):
        import hashlib
        import json
        import sys
        key = "I-0123456789ab"
        directory = "04 复刻项目总站/Example/问题与修复/"
        self.write("04 复刻项目总站/Example/test", "ok")
        self.commit()

        def run(expected, code):
            args = [sys.executable, "-B", "-X", "utf8", SOURCE, self.work, "Example"]
            if expected is not None:
                args.extend(["--expected-public", "-"])
            result = subprocess.run(args, input=expected, capture_output=True, env=self.env)
            self.assertEqual(result.returncode, code, result.stderr)
            self.assertNotIn(b"DO_NOT_ECHO", result.stdout + result.stderr)
            return result.stdout.decode()

        self.assertIn("完整性未核", run(None, 0))
        manifest = dict(public_project="Example", issues=[])
        self.assertIn("已核本批", run(json.dumps(manifest).encode(), 0))
        for bad in (b"", b"null", b"DO_NOT_ECHO", b"\xff", b'{"issues":[],"issues":[],"public_project":"Example"}'):
            run(bad, 1)
        issue = dict(id=key, revision=2, sha256=hashlib.sha256(b"ok").hexdigest())
        manifest["issues"].append(issue)
        payload = json.dumps(manifest).encode()
        run(payload, 1)
        self.write(directory + key + "/2.md", "ok")
        self.reindex(directory, key)
        self.commit()
        run(payload, 0)
        for invalid in (None, dict(manifest, public_project="Other"), dict(manifest, extra=True),
                        *[dict(manifest, issues=[dict(issue, **change)]) for change in
                          (dict(revision=True), dict(revision=0), dict(id="../"), dict(sha256=""), dict(extra=True))]):
            with self.assertRaises(ValueError):
                scope.inspect(self.work, "Example", expected=invalid)
        path = directory + "index.json"
        self.write(path, '{"public_project":"DO_NOT_ECHO",' + (self.work / path).read_text()[1:])
        self.commit()
        run(payload, 1)

    def test_batch_rejects_same_blob_as_link(self):
        base, directory, key = self.published_base()
        self.commit()
        name = directory + key + "/1.md"
        oid = self.git_run("git", "rev-parse", "HEAD:" + name).decode().strip()
        self.git_run("git", "update-index", "--cacheinfo", "120000", oid, name)
        self.git_run("git", "commit", "-m", "link mode only")
        with self.assertRaisesRegex(ValueError, "链接"):
            scope.inspect(self.work, "Example", base=base, expected=dict(public_project="Example", issues=[]))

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
            ("04 复刻项目总站/Example/问题与修复/draft.txt", "非规范"),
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
