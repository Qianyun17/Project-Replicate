"""Use trusted tools against disposable Git objects, including old web deliveries."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from urllib.parse import quote

import test_delivery_scope as fixtures

S = fixtures.SOURCE.parent


class Upload(unittest.TestCase):
    setUp = fixtures.DeliveryScopeTest.setUp
    git_run = fixtures.DeliveryScopeTest.git_run
    write = fixtures.DeliveryScopeTest.write
    commit = fixtures.DeliveryScopeTest.commit
    root = '04 复刻项目总站/Demo/'

    def begin(self, old=None, paused=False):
        self.write('00 工作台/暂停项目.json', json.dumps({'Demo':'暂停'} if paused else {}))
        if old:
            self.write(self.root+old, '历史结论保留')
        self.commit()
        self.base = self.git_run('git','rev-parse','HEAD').decode().strip()
        self.write(self.root+'README.md', '[本次上传与验收情况](本次上传.md)')
        self.write(self.root+'项目验收标准.md', '必须可导出')
        self.write(self.root+'项目验收结果.md', '未通过')
        (self.work/self.root/'样本.mov').write_bytes(b'\xff\x00video')

    def prepare(self):
        self.git_run('git','add','-A')
        data = json.dumps({'项目验收标准':'必须可导出','实际验收结果':'未通过，导出为空'}).encode()
        subprocess.run([sys.executable,'-B','-X','utf8',str(S/'upload.py'),'Demo'],
                       input=data,cwd=self.work,env=self.env,check=True,stdout=subprocess.PIPE)
        self.commit()

    def check(self, ok=True):
        r = subprocess.run([sys.executable,'-B','-X','utf8',str(S/'check_pr.py'),self.base,'HEAD'],
                           cwd=self.work,env=self.env,capture_output=True)
        self.assertEqual(r.returncode == 0, ok, r.stderr.decode(errors='replace'))
        if ok:
            self.assertIn('项目验收另计',r.stdout.decode())
        return r.stderr

    def test_partial_with_binary_and_stale_proof(self):
        self.begin()
        self.prepare()
        self.check()
        text=(self.work/self.root/'本次上传.md').read_text(encoding='utf8')
        self.assertIn('未通过，导出为空', text)
        self.assertIn('待核', text)
        self.assertIn('随附材料', text)
        self.write(self.root+'新案例.txt','new')
        self.commit()
        self.check(False)

    def test_old_contract_and_cases(self):
        self.begin('00 项目管理/本地网页验收.json')
        self.prepare()
        self.check()
        self.base = self.git_run('git','rev-parse','HEAD').decode().strip()
        (self.work/self.root/'本次上传.md').unlink()
        self.write(self.root+'案例二.txt','another example')
        self.prepare()
        self.check()

    def test_stage_and_mixed_project(self):
        self.begin('00 项目管理/阶段.json')
        self.prepare()
        self.check()
        self.write('04 复刻项目总站/Other/file','other')
        self.commit()
        self.check(False)

    def test_usable_and_private(self):
        self.begin('00 项目管理/成品验收.json')
        self.prepare()
        self.check()
        self.write(self.root+'.env','private')
        self.commit()
        self.check(False)

    def test_pause(self):
        self.begin(paused=True)
        self.prepare()
        self.check(False)

    def test_intermediate_secret(self):
        self.begin()
        self.write(self.root+'public.txt','password='+'example12345')
        self.commit()
        (self.work/self.root/'public.txt').unlink()
        self.prepare()
        self.assertIn('疑似凭据',self.check(False).decode())

    def test_new_local_home_paths_warn_and_legacy_retained(self):
        legacy = self.root + 'old-receipt.json'
        old_bytes = json.dumps({'proof': '/Users/fixture/private-tool'})
        self.write(legacy, old_bytes)
        self.begin()
        self.prepare()
        self.assertNotIn('疑似本机用户目录路径', self.check().decode())
        self.assertEqual((self.work / legacy).read_text(), old_bytes)

        self.base = self.git_run('git', 'rev-parse', 'HEAD').decode().strip()
        (self.work / (self.root + '本次上传.md')).unlink()
        new_file = self.root + 'new-receipt.json'
        self.write(new_file, json.dumps({'proof': r'C:\Users\fixture\tool'}))
        self.commit()
        (self.work / new_file).unlink()
        self.write(self.root + '本次补充.txt', 'new reviewed material')
        self.prepare()
        message = self.check().decode()
        self.assertIn('疑似本机用户目录路径', message)
        self.assertNotIn('fixture', message)
        self.assertEqual((self.work / legacy).read_text(), old_bytes)

    def test_upload_notes_warn_about_home_paths_without_blocking(self):
        self.begin()
        self.git_run('git', 'add', '-A')
        command = [sys.executable, '-B', '-X', 'utf8', str(S / 'upload.py'), 'Demo']
        for value in ('file:///home/fixture/output', '用 /Users/fixture/tool 复测'):
            with self.subTest(value=value):
                result = subprocess.run(command, cwd=self.work, env=self.env, capture_output=True,
                                        input=json.dumps({'实际验收结果': value}).encode())
                self.assertEqual(result.returncode, 0, result.stderr.decode())
                self.assertIn('疑似本机用户目录路径', result.stderr.decode())
                self.assertNotIn('fixture', result.stderr.decode())
                (self.work / (self.root + '本次上传.md')).unlink()
        data = json.dumps({'实际验收结果': '示例 https://example.invalid/home/guide 和相对路径 ./output'})
        result = subprocess.run(command, cwd=self.work, env=self.env, capture_output=True, input=data.encode())
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertNotIn('疑似本机用户目录路径', result.stderr.decode())

    def test_missing_note_keeps_formal_check(self):
        self.begin()
        self.commit()
        self.check(False)

    def post_upload(self, before, *, broken_assets=False):
        after = self.git_run("git", "rev-parse", "HEAD").decode().strip()
        shim = """
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, sys.argv.pop(1))
broken_assets = sys.argv.pop(1) == "True"
import post_upload

def assets(root, name, *, public_only):
    assert public_only is True
    assert root == Path.cwd() and name == "Demo"
    assert "未通过" in (root / "04 复刻项目总站" / name / "本次上传.md").read_text(encoding="utf8")
    if broken_assets:
        raise RuntimeError("synthetic inspector failure")
    return {"project": name, "status": "待复核", "candidates": ["M001"]}

def issues(root, name):
    return {"project": name, "state": "待处理", "issues": [{"id": "I-000000000001"}],
            "system_issues": [{"id": "I-000000000002"}], "gaps": [{"code": "local_ledger_unavailable"}]}

sys.modules["post_assets"] = SimpleNamespace(inspect_project=assets)
sys.modules["post_issues"] = SimpleNamespace(inspect_project=issues)
raise SystemExit(post_upload.main())
"""
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "-c", shim, str(S), str(broken_assets), before, after],
            cwd=self.work, env=self.env, capture_output=True,
        )
        self.assertTrue(result.stdout, result.stderr.decode("utf8"))
        return result.returncode, json.loads(result.stdout)

    def test_post_upload_uses_merged_snapshot_and_stable_key(self):
        self.begin()
        self.prepare()
        self.check()
        first_upload = self.git_run("git", "rev-parse", "HEAD").decode().strip()
        (self.work / self.root / "本次上传.md").unlink()
        self.write(self.root + "样例.txt", "second upload")
        self.prepare()
        self.git_run("git", "switch", "main")
        self.git_run("git", "merge", "--no-ff", "delivery", "-m", "local merge")
        after = self.git_run("git", "rev-parse", "HEAD").decode().strip()
        code, result = self.post_upload(self.base)
        self.assertEqual(code, 0)
        self.assertEqual(len(result["uploads"]), 1)
        report = result["uploads"][0]
        self.assertEqual(report["key"], after + "/Demo")
        todo = report["notion"]
        self.assertEqual(todo["status"], "待核")
        for instruction in ("「已复刻项目」下", "独立成品子页", "禁止改写原拆解页", "读回子页和父级导航"):
            self.assertIn(instruction, todo["action"])
        self.assertNotIn("更新原项目页和汇总", todo["action"])
        self.assertEqual(todo["project"], "tree/main/" + quote(self.root.rstrip("/")))
        self.assertEqual(todo["acceptance"], f"blob/{after}/" + quote(self.root + "本次上传.md"))
        self.assertIsNone(todo["comparison"])
        self.assertEqual(report["checks"]["03"]["result"]["candidates"], ["M001"])
        self.assertEqual(report["checks"]["05"]["result"]["issues"], [{"id": "I-000000000001"}])
        self.assertEqual(report["checks"]["03"]["result"]["status"], "待复核")
        self.assertEqual(report["checks"]["05"]["result"]["system_issues"][0]["id"], "I-000000000002")
        self.assertEqual(report["checks"]["05"]["result"]["gaps"][0]["code"], "local_ledger_unavailable")
        self.assertEqual(self.post_upload(self.base), (code, result))
        code, result = self.post_upload(first_upload, broken_assets=True)
        self.assertEqual(code, 1)
        report = result["uploads"][0]
        self.assertEqual(report["checks"]["03"]["status"], "error")
        self.assertEqual(report["notion"], todo)
        self.assertEqual(report["checks"]["05"]["status"], "read")
        self.write("README.md", "method-only update")
        self.commit()
        code, result = self.post_upload(after)
        self.assertEqual(code, 0)
        self.assertEqual(result["uploads"], [])

    def test_post_upload_does_not_read_stale_snapshot(self):
        self.begin()
        self.prepare()
        self.write(self.root + "样例.txt", "note fingerprint is now stale")
        self.commit()
        code, result = self.post_upload(self.base)
        self.assertEqual(code, 1)
        self.assertEqual(result["uploads"][0]["error"], "上传说明与 main 项目文件不符")
        self.assertEqual(result["uploads"][0]["checks"], {})
        self.assertNotIn("notion", result["uploads"][0])

    def test_notion_links_only_to_published_comparison(self):
        self.begin()
        name = "原版与复刻版功能对比表.md"
        self.write(self.root + name, "仅部分实现")
        self.prepare()
        code, result = self.post_upload(self.base)
        self.assertEqual(code, 0)
        expected = "blob/" + result["main"] + "/" + quote(self.root + name)
        self.assertEqual(result["uploads"][0]["notion"]["comparison"], expected)
