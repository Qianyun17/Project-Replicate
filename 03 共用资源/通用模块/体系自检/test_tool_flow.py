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

    def test_automatic_route_uses_question_and_input_shape(self):
        task = {key: value for key, value in self.request.items() if key != "action"}
        scope = replace(self.scope, allowed=frozenset({"sample.mjs", "reference.xlsx",
                                                       "candidate.xlsx", "sample.html"}))

        def propose(question, *names, phase="development"):
            return flow.plan(scope, dict(task, question=question, phase=phase,
                                         inputs=[dict(path=name, sha256="0" * 64) for name in names]))

        syntax = propose("检查脚本语法", "sample.mjs")
        self.assertEqual((syntax["action"], syntax["candidates"]), ("node_syntax", [34]))
        self.assertFalse(propose("检查脚本语法", "sample.mjs", phase="research")["candidates"])
        archive = propose("核对压缩包归档完整性", "sample.mjs")
        self.assertEqual(archive["action"], "host")
        self.assertIn(70, archive["candidates"])
        self.assertNotIn(34, archive["candidates"])
        self.assertEqual(propose("没有明确任务", "sample.mjs")["status"], "no_match")

        comparison = propose("比较工作簿中的值", "reference.xlsx", "candidate.xlsx")
        self.assertEqual((comparison["action"], comparison["candidates"]), ("compare", [66]))
        self.assertNotEqual(comparison["plan"], syntax["plan"])
        missing = propose("点击并下载", "sample.html")
        self.assertEqual((missing["status"], missing["missing"]),
                         ("input_required", ["button", "field", "value"]))

    def test_loopback_url_is_bound_to_the_plan_and_limited_to_http_loopback(self):
        scope = replace(self.scope, allowed=frozenset({"page.html"}))
        task = dict(phase="acceptance", feature="F001", question="读取下载结果",
                    inputs=[dict(path="page.html", sha256="f" * 64)],
                    args=dict(field="原文", button="下载", value="样本"))
        url = "http://127.0.0.1:5012/index.html"
        plan = flow.plan(scope, task, loopback_url=url)
        self.assertEqual(plan["candidates"], [53])
        self.assertNotEqual(plan["plan"], flow.plan(scope, task)["plan"])
        replaced = flow.run(scope, task, expected=plan["plan"], authorize=self.authorize,
                            current=lambda: scope.binding, loopback_url=url.replace("5012", "5013"))
        self.assertEqual(replaced["status"], "stale_input")
        self.assertFalse(replaced["attempted"])
        self.authorize.assert_not_called()
        unapproved = flow.run(scope, task, expected=plan["plan"], authorize=self.authorize,
                              current=lambda: scope.binding, loopback_url=url)
        self.assertEqual((unapproved["status"], unapproved["reason"], unapproved["attempted"]),
                         ("denied", "loopback_authorization_required", False))
        self.authorize.assert_not_called()
        for target in ("http://example.com:5012/index.html", "http://127.0.0.1/index.html",
                       "http://127.0.0.1:5012/index.html?key=1", "http://127.0.0.1:99999/",
                       "http://127.0.0.1:5012@example.com/index.html"):
            with self.subTest(target=target), self.assertRaisesRegex(flow.Denied, "invalid_loopback_url"):
                flow.plan(scope, task, loopback_url=target)

    def test_observe_features_runs_each_fact_and_surfaces_missing_evidence(self):
        scope = replace(self.scope, phase="acceptance", stage_pin="a" * 64)
        task = {key: value for key, value in self.request.items() if key != "action"}
        host = flow.HostOperation(Mock(return_value="1.0"), Mock(return_value=b"observed receipt"),
                                  Mock(return_value={"count": 3}))

        def observe(tasks, current=None, authorize=None):
            return flow.observe_features(
                scope, tasks, current=current or (lambda: scope.binding),
                authorize=authorize or self.authorize, adapters={70: host},
            )

        report = observe([{**task, "feature": "F010", "question": "无明确问题"},
                          {**task, "feature": "F011", "phase": "development"},
                          task, task])
        self.assertEqual(report["status"], "observations_incomplete")
        self.assertEqual([item["status"] for item in report["items"]],
                         ["no_match", "denied", "observation_ready", "existing_attempt"])
        observation = report["items"][2]
        self.assertEqual(observation["values"], {"count": 3})
        self.assertEqual(observation["feature"], "F012")
        self.assertFalse(report["adoption_verified"])
        self.assertFalse(observation["adoption_verified"])
        host.invoke.assert_called_once()

        stale = observe([task], current=lambda: "moved")["items"][0]
        self.assertEqual((stale["status"], stale["reason"]), ("denied", "stage_changed"))
        result = observe([{**task, "feature": "F013"}],
                         authorize=lambda _, action, *_args: action != "read_observation")
        self.assertEqual(result["items"][0]["status"], "observation_unverified")
        self.assertNotIn("values", result["items"][0])
        self.assertNotIn("observed", result["items"][0])
        self.assertEqual(host.invoke.call_count, 2)

    def test_read_observation_checks_routing_inputs_and_original_receipt(self):
        operation = flow.HostOperation(Mock(return_value="1.0"), Mock(return_value=b"original receipt"),
                                       Mock(return_value={"files": 3}))
        self.scope = replace(self.scope, stage_pin="originating-stage")
        task = {key: value for key, value in self.request.items() if key != "action"}
        row = self.run_task(task, adapters={70: operation})
        options = dict(phase=task["phase"], feature=task["feature"],
                       receipt_sha256=row["receipt_sha256"], authorize=self.authorize)

        def read(scope=None, **changes):
            return flow.read_observation(scope or self.scope, row["plan"], **{**options, **changes})

        report = read()
        self.assertEqual((report["status"], report["values"]), ("observation_ready", {"files": 3}))
        self.assertFalse(report["adoption_verified"])
        self.assertEqual(read(feature="F013")["reason"], "scope_mismatch")
        self.assertEqual(read(phase="development")["reason"], "scope_mismatch")
        self.assertEqual(read(replace(self.scope, stage_pin="different-stage"))["reason"], "scope_mismatch")
        self.assertEqual(read(receipt_sha256="0" * 64)["reason"], "receipt_changed")
        with self.assertRaisesRegex(flow.Denied, "observation_input_not_authorized"):
            read(replace(self.scope, allowed=frozenset()))
        with self.assertRaisesRegex(flow.Denied, "observation_not_authorized"):
            read(authorize=lambda *_: 1)
        sample = self.inputs / "sample.txt"
        sample.write_bytes(b"changed bytes")
        self.assertEqual(read()["reason"], "input_changed")
        sample.write_bytes(self.content)
        (self.scope.evidence / row["plan"] / "host-receipt.bin").write_bytes(b"changed")
        self.assertEqual(read()["reason"], "artifact_changed")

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
