"""Regression coverage for trusted tool dispatch and downstream evidence."""
from collections import Counter
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock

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

    def run_task(self, request=None, adapters=None):
        task = self.request if request is None else request
        plan = flow.plan(self.scope, task)
        self.assertFalse(plan["attempted"])
        return flow.run(self.scope, task, expected=plan["plan"], authorize=self.authorize,
                        current=lambda: self.scope.binding, adapters=adapters)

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

    def test_rejects_scope_and_does_not_read_symlink_or_invoke_unauthorized_host(self):
        outside = self.inputs.parent / "not-in-scope.txt"
        outside.write_bytes(self.content)
        request = {**self.request, "inputs": [dict(path="../not-in-scope.txt", sha256=flow.sha(self.content))]}
        with self.assertRaises(flow.Denied):
            flow.plan(self.scope, request)
        alias = self.inputs / "outside.txt"
        try:
            alias.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation unavailable")
        hosted = flow.HostOperation(Mock(return_value="1.0"), Mock(), Mock())
        request["inputs"][0]["path"] = alias.name
        result = self.run_task(request, {70: hosted})
        self.assertEqual((result["status"], result["attempted"]), ("denied", False))
        hosted.check.assert_not_called()
        hosted.invoke.assert_not_called()
        self.authorize.return_value = 1
        self.assertEqual(self.run_task(adapters={70: hosted})["status"], "denied")
        hosted.invoke.assert_not_called()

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
        self.assertEqual(self.run_task({**request, "previous": result["plan"]})["status"], "denied")
        pending.invoke.assert_called_once()
        pending.verify.assert_not_called()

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
