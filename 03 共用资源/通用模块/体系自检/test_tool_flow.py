"""Regression coverage for trusted tool dispatch and downstream evidence."""
from collections import Counter
from dataclasses import replace
import importlib.util
import json
import os
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / ".agents/skills/rae-app-teardown/scripts/dispatch/__init__.py"
spec = importlib.util.spec_from_file_location("_tool_flow_test_dispatch", PACKAGE)
dispatch = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = dispatch
spec.loader.exec_module(dispatch)
flow = importlib.import_module(spec.name + ".flow")


class ToolFlow(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        self.inputs = root / "inputs"
        self.inputs.mkdir()
        self.scope = flow.Scope(self.inputs, "trial-binding", root / "receipts",
                                frozenset({"sample.txt", "outside.txt", "card.json"}))
        self.content = b"authorized input"
        (self.inputs / "sample.txt").write_bytes(self.content)
        self.request = dict(
            phase="acceptance", feature="F012", question="核对压缩包文件清单以及归档完整性",
            action="host", inputs=[dict(path="sample.txt", sha256=flow.sha(self.content))])
        self.authorize = Mock(return_value=True)

    def run_task(self, request=None, adapters=None, review_replacement=None):
        task = self.request if request is None else request
        plan = flow.plan(self.scope, task)
        self.assertFalse(plan["attempted"])
        return flow.run(self.scope, task, expected=plan["plan"], authorize=self.authorize,
                        current=lambda: self.scope.binding, adapters=adapters,
                        review_replacement=review_replacement)

    def test_inventory_preserves_ids_and_restrictions(self):
        catalog_path = ROOT / "02 应用复刻与开发/工具库与智能调度/tools.json"
        catalog = json.loads(catalog_path.read_bytes())
        inventory = flow.inventory()
        self.assertEqual(set(map(int, catalog)), set(inventory))
        self.assertEqual(Counter(x["capability"] for x in inventory.values()),
                         {"restricted": 2, "compare": 4, "native_receipt": 26, "host_required": 32})
        for number, card in json.loads(flow.RULES.read_bytes()).items():
            question = (card["questions"] or ["核对已有产物"])[0]
            name = (card["patterns"] or ["sample.txt"])[0].replace("*", "sample")
            scope = flow.Scope(self.scope.root, self.scope.binding, self.scope.evidence, frozenset({name}))
            task = {**self.request, "question": question,
                    "inputs": [dict(path=name, sha256=flow.sha(self.content))]}
            proposal = flow.plan(scope, task)
            self.assertFalse(proposal["attempted"])
            with self.subTest(tool=number):
                self.assertEqual(int(number) in proposal["candidates"], int(number) not in (18, 26))

    def test_rejects_parent_path_and_unauthorized_host(self):
        request = {**self.request, "inputs": [dict(path="../not-in-scope.txt", sha256=flow.sha(self.content))]}
        with self.assertRaises(flow.Denied):
            flow.plan(self.scope, request)
        hosted = flow.HostOperation(Mock(return_value="1.0"), Mock(), Mock())
        self.authorize.return_value = 1
        result = self.run_task(adapters={70: hosted})
        self.assertEqual((result["status"], result["attempted"]), ("denied", False))
        hosted.check.assert_not_called()
        hosted.invoke.assert_not_called()

    def test_rejects_scope_and_does_not_read_symlink_or_invoke_unauthorized_host(self):
        outside = self.inputs.parent / "not-in-scope.txt"
        outside.write_bytes(self.content)
        alias = self.inputs / "outside.txt"
        try:
            alias.symlink_to(outside)
        except OSError as error:
            if os.name == "nt" and getattr(error, "winerror", None) == 1314:
                self.skipTest("Windows symlink creation denied (winerror 1314)")
            raise
        hosted = flow.HostOperation(Mock(return_value="1.0"), Mock(), Mock())
        request = {**self.request, "inputs": [dict(path=alias.name, sha256=flow.sha(self.content))]}
        result = self.run_task(request, {70: hosted})
        self.assertEqual((result["status"], result["attempted"]), ("denied", False))
        hosted.check.assert_not_called()
        hosted.invoke.assert_not_called()

    def test_windows_read_matches_identity_and_pins_both_metadata_sources(self):
        sample = self.inputs / "sample.txt"
        original = sample.stat()
        fields = {name: getattr(original, name) for name in
                  ("st_dev", "st_ino", "st_mode", "st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns")}
        handle = {**fields, "st_ctime_ns": original.st_ctime_ns + 100}
        cases = (
            ("nt", handle, handle, False),
            ("posix", handle, handle, True),
            ("nt", {**handle, "st_ino": original.st_ino + 1}, handle, True),
            ("nt", {**handle, "st_nlink": 2}, handle, True),
            ("nt", handle, {**handle, "st_ctime_ns": original.st_ctime_ns + 200}, True),
        )
        for platform, opened, finished, denied in cases:
            with self.subTest(platform=platform, opened=opened, finished=finished):
                stat_handle = Mock(side_effect=[SimpleNamespace(**opened), SimpleNamespace(**finished)])
                host = SimpleNamespace(**{**vars(os), "name": platform, "fstat": stat_handle})
                with patch.object(flow, "os", host):
                    if denied:
                        with self.assertRaisesRegex(flow.Denied, "changing_input"):
                            flow.read_file(self.inputs, sample.name)
                    else:
                        self.assertEqual(flow.read_file(self.inputs, sample.name), self.content)
                        self.assertEqual(stat_handle.call_count, 2)

        read_stat = type(sample).stat

        def path_stat(path, *args, **kwargs):
            info = read_stat(path, *args, **kwargs)
            if path == sample and stat_handle.call_count == 2 and kwargs.get("follow_symlinks", True):
                return SimpleNamespace(**{**fields, "st_ctime_ns": original.st_ctime_ns + 300})
            return info

        stat_handle = Mock(return_value=SimpleNamespace(**handle))
        host = SimpleNamespace(**{**vars(os), "name": "nt", "fstat": stat_handle})
        with patch.object(flow, "os", host), patch.object(type(sample), "stat", path_stat):
            with self.assertRaisesRegex(flow.Denied, "changing_input"):
                flow.read_file(self.inputs, sample.name)

    def test_host_missing_timeout_and_safe_fallback(self):
        request = {**self.request, "question": "工作簿电子表格核对与归档检查 zip"}
        missing = self.run_task(request)
        self.assertEqual((missing["status"], missing["attempted"]), ("host_required", False))
        pending = flow.HostOperation(Mock(return_value="trusted"), Mock(side_effect=TimeoutError), Mock())
        tool = next(i for i in flow.plan(self.scope, request)["candidates"] if i != missing["tool"])
        next_request = {**request, "previous": missing["plan"]}
        result = self.run_task(next_request, {tool: pending})
        self.assertEqual((result["status"], result["attempted"]), ("outcome_unknown", True))
        self.assertEqual(result["previous"], missing["plan"])
        self.assertEqual(self.run_task(next_request, {tool: pending})["status"], "existing_attempt")
        review = Mock()
        rejected = self.run_task({**request, "previous": result["plan"]}, review_replacement=review)
        self.assertEqual((rejected["status"], rejected["reason"]),
                         ("denied", "previous_outcome_needs_original_check"))
        review.assert_not_called()
        pending.invoke.assert_called_once()
        pending.verify.assert_not_called()

    def test_called_failure_needs_a_bound_safe_replacement_decision(self):
        task = {**self.request, "question": "视频时长、验收产物和媒体流"}
        invalid = flow.HostOperation(Mock(return_value="1.0"), Mock(return_value=b""), Mock())
        fallback = flow.HostOperation(Mock(return_value="2.0"), Mock(return_value=b"fixture receipt"),
                                     Mock(return_value={"checked": True}))

        for prior_status in ("invalid_result", "failed"):
            with self.subTest(status=prior_status):
                task = {**task, "question": task["question"] + " 独立样本"}
                old = self.run_task(task, {58: invalid})
                self.assertTrue(old["attempted"])
                path = flow.report_file(self.scope, old["plan"])
                if prior_status == "failed":
                    # Model a completed runner failure in this unit-only receipt store.
                    path.write_bytes(flow.encode({**old, "status": prior_status}) + b"\n")
                successor = {**task, "previous": old["plan"]}
                rejected = self.run_task(successor, {59: fallback})
                self.assertEqual(rejected["reason"], "replacement_review_required")
                for review in (
                    lambda binding: True,
                    lambda binding: flow.ReplacementDecision(binding, "unknown", "a" * 64, True),
                    lambda binding: flow.ReplacementDecision(replace(binding, next_tool=61),
                                                               "no_effect", "a" * 64, True),
                ):
                    rejected = self.run_task(successor, {59: fallback}, review)
                    self.assertEqual(rejected["reason"], "replacement_review_unconfirmed")
                fallback.check.assert_not_called()
                fallback.invoke.assert_not_called()
                receipt = flow.sha(path.read_bytes())
                expected = flow.Replacement(self.scope.binding, old["plan"], receipt,
                                            flow.plan(self.scope, successor)["plan"], 59,
                                            (flow.sha(self.content),))
                review = Mock(return_value=flow.ReplacementDecision(expected, "no_effect", "e" * 64, True))
                completed = self.run_task(successor, {59: fallback}, review)
                self.assertEqual(completed["status"], "verified_result")
                self.assertEqual(completed["previous_receipt_sha256"], receipt)
                self.assertEqual(completed["replacement_review"], dict(effect="no_effect", evidence_sha256="e" * 64))
                review.assert_called_once_with(expected)
                fallback.invoke.assert_called_once()
                fallback.check.reset_mock()
                fallback.invoke.reset_mock()

    def test_permission_denial_and_changed_receipt_cannot_be_replaced(self):
        task = {**self.request, "question": "视频时长与媒体流"}
        denied = flow.HostOperation(Mock(return_value="1.0"), Mock(side_effect=PermissionError), Mock())
        old = self.run_task(task, {58: denied})
        review = Mock()
        fallback = flow.HostOperation(Mock(return_value="2.0"), Mock(), Mock())
        next_task = {**task, "previous": old["plan"]}
        result = self.run_task(next_task, {59: fallback}, review)
        self.assertEqual(result["reason"], "previous_permission_denied")
        review.assert_not_called()
        fallback.invoke.assert_not_called()

        task = {**task, "question": task["question"] + " 第二输入"}
        invalid = flow.HostOperation(Mock(return_value="1.0"), Mock(return_value=b""), Mock())
        old = self.run_task(task, {58: invalid})
        retained = flow.report_file(self.scope, old["plan"])

        def drift():
            retained.write_bytes(retained.read_bytes() + b" ")
            return "2.0"

        fallback = flow.HostOperation(drift, Mock(), Mock())
        review = lambda binding: flow.ReplacementDecision(binding, "settled", "e" * 64, True)
        result = self.run_task({**task, "previous": old["plan"]}, {59: fallback}, review)
        self.assertEqual((result["status"], result["attempted"]), ("stale_input", False))
        fallback.invoke.assert_not_called()

    def test_content_or_reference_alone_does_not_establish_adoption(self):
        operation = flow.HostOperation(Mock(return_value="1.0"), Mock(return_value=b"receipt"),
                                       Mock(return_value={"sample": "checked"}))
        row = self.run_task(adapters={70: operation})
        self.assertEqual((row["status"], row["tool"], row["attempted"]), ("verified_result", 70, True))
        directory = self.scope.evidence / row["plan"]
        reference = "tool-flow:" + flow.sha((directory / "result.json").read_bytes())
        downstream = self.inputs / "card.json"

        def check(pin):
            return flow.verify_use(self.scope, pin, downstream.name, ["依据"], authorize=self.authorize)

        downstream.write_text(json.dumps({"依据": ""}), encoding="utf-8")
        self.assertEqual(check(row["plan"])["status"], "use_unverified")
        downstream.write_text(json.dumps({"依据": reference}), encoding="utf-8")
        self.assertEqual(check("a" * 64)["status"], "use_unverified")
        verified = check(row["plan"])
        self.assertEqual(verified["status"], "reference_verified")
        self.assertFalse(verified["adoption_verified"])
        (directory / "host-receipt.bin").write_bytes(b"changed")
        self.assertEqual(check(row["plan"])["status"], "use_unverified")


if __name__ == "__main__":
    unittest.main()
