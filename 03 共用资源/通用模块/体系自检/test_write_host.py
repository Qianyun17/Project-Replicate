"""Verify two unrelated cards and their external custody with a deterministic host."""
from dataclasses import replace
import hashlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / ".agents/skills/rae-app-build/scripts"))

import native_route as route
import readonly_host
import write_host


class Host:
    def __init__(self, card):
        self.card = card
        self.threads = {"owner": dict(id="owner", cwd=str(card.workspace), model=route.policy.CONTROLLER,
                                      reasoningEffort=route.policy.EFFORT)}
        self.sent = []
        self.timeout = False
        self.wrong_turn = False

    def call(self, method, **args):
        if method == "account/read":
            return {"account": {"type": "chatgpt"}}
        if method == "thread/read":
            return {"thread": self.threads[args["threadId"]]}
        if method == "account/rateLimits/read":
            return {"rateLimits": {"primary": {"usedPercent": 5, "resetsAt": 4102444800},
                                   "credits": {"hasCredits": False, "unlimited": False}}}
        if method == "model/list":
            return {"data": [
                dict(model="gpt-6.1-sol", supportedReasoningEfforts=[dict(reasoningEffort="low")]),
                dict(model="gpt-6.2-sol", supportedReasoningEfforts=[dict(reasoningEffort="medium")])]}
        if method == "thread/start":
            number = str(len(self.threads))
            self.threads[number] = dict(id=number, cwd=args["cwd"], model=args["model"],
                                        reasoningEffort=args["config"]["model_reasoning_effort"])
            return dict(thread=self.threads[number], sandbox=route.sandbox_policy(args["sandbox"]),
                        runtimeWorkspaceRoots=args["runtimeWorkspaceRoots"], approvalPolicy="never",
                        serviceTier="default")
        if method == "turn/start":
            self.sent.append(args)
            if self.timeout:
                raise readonly_host.NativeStop("timeout", "mock timeout")
            return {"turn": {"id": str(len(self.sent))}}
        raise AssertionError(method)

    def wait(self, child, turn):
        for output in self.card.outputs:
            artifact = self.card.workspace / output
            artifact.parent.mkdir(parents=True, exist_ok=True)
            artifact.write_text(output, encoding="utf8")
        return (dict(threadId=child, turn=dict(id="unrelated" if self.wrong_turn else turn, status="completed")),
                dict(status="done", answer="fixture worker output"))


class WriteHostTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.parent = Path(temporary.name).resolve()
        self.custody = self.parent / "custody"
        self.custody.mkdir()

    def card(self, key="a", level="simple", outputs=("script.py",)):
        root = self.parent / ("workspace-" + key)
        root.mkdir()
        return write_host.Card("order-" + key, "target-" + key,
                               hashlib.sha256(key.encode()).hexdigest(), root, "code",
                               level, "fixture instruction " + key, outputs)

    def run_order(self, card, host=None, **hooks):
        host = Host(card) if host is None else host
        expected = write_host.binding(card)

        def authorize(step, request):
            return request["binding"] == expected and request["owner"] == "owner"

        def accept(received, assignment, files):
            return received == card and tuple(file["path"] for file in files) == card.outputs

        defaults = dict(authorize=authorize, accept=accept)
        return write_host.run(card, custody=self.custody, owner="owner", host=host, **(defaults | hooks))

    def test_two_distinct_cards_use_same_host_and_recheck_delivery(self):
        for key, level, outputs, expected in (
                ("a", "simple", ("script.py",), "gpt-6.1-sol"),
                ("b", "routine", ("README.md", "lib/entry.js"), "gpt-6.2-sol")):
            card = self.card(key, level, outputs)
            host = Host(card)
            receipt = self.run_order(card, host)
            self.assertEqual(receipt["status"], "returned")
            self.assertEqual(receipt["outcome"]["configuredReadback"]["model"], expected)
            self.assertEqual(host.sent[0]["input"][0]["text"], card.prompt)
            self.assertTrue(write_host.verify_delivery(card, receipt))
            rows = write_host.read_order(self.custody, card)
            self.assertEqual(rows[-1]["receipt"], receipt)
            serialized = str(rows)
            self.assertNotIn(card.prompt, serialized)
            self.assertNotIn("fixture worker output", serialized)
            with self.assertRaisesRegex(ValueError, "已有占位"):
                self.run_order(card, host)
            self.assertEqual(len(host.sent), 1)
            (card.workspace / outputs[0]).write_text("changed")
            with self.assertRaisesRegex(ValueError, "文件已变"):
                write_host.verify_delivery(card, receipt)

    def test_host_external_approval_and_actual_sandbox_before_send(self):
        card = self.card()
        host = Host(card)
        challenged = []

        def authorize(step, request):
            challenged.append(step)
            assignment = request["assignment"]
            if step == "before-writer-start":
                self.assertNotIn("child", assignment)
            if step == "before-send":
                self.assertIn(assignment["child"], host.threads)
                self.assertFalse(assignment["sandboxReadback"]["sandbox"]["networkAccess"])
                return False
            return True

        with self.assertRaisesRegex(ValueError, "发送前"):
            self.run_order(card, host, authorize=authorize)
        self.assertEqual(challenged, ["before-order", "before-writer-start", "before-send"])
        self.assertEqual(host.sent, [])
        self.assertNotIn("pending", [row["event"] for row in write_host.read_order(self.custody, card)])

    def test_unknown_send_keeps_pending_and_cannot_replay(self):
        card = self.card()
        host = Host(card)
        host.timeout = True
        with self.assertRaisesRegex(ValueError, "mock timeout"):
            self.run_order(card, host)
        rows = write_host.read_order(self.custody, card)
        self.assertEqual(rows[-2]["assignment"]["status"], "pending")
        self.assertEqual(rows[-1]["reason"], "timeout")
        with self.assertRaisesRegex(ValueError, "已有占位"):
            self.run_order(card, host)
        self.assertEqual(len(host.sent), 1)

    def test_changed_card_or_unmatched_terminal_held(self):
        card = self.card()
        host = Host(card)
        host.wrong_turn = True
        with self.assertRaisesRegex(ValueError, "原生终件未对应"):
            self.run_order(card, host)
        self.assertEqual(len(host.sent), 1)
        self.assertEqual(write_host.read_order(self.custody, card)[-1]["event"], "stopped")
        with self.assertRaisesRegex(ValueError, "任务卡已变"):
            write_host.read_order(self.custody, replace(card, prompt="changed"))

    def test_file_scope_and_custody_scope(self):
        card = self.card()
        for output in ("../file", "/file", "C:/file", "a//b", "a\\b", "con", "name/.", "path/sub:stream"):
            with self.subTest(output=output), self.assertRaises(ValueError):
                write_host.binding(replace(card, outputs=(output,)))
        with self.assertRaisesRegex(ValueError, "独立于"):
            write_host.run(card, custody=card.workspace, owner="owner", host=Host(card),
                           authorize=lambda *args: True, accept=lambda *args: True)

    def test_changed_during_accept_stops_without_retry(self):
        card = self.card()
        host = Host(card)

        def accept(*args):
            (card.workspace / "script.py").write_text("changed while inspecting")
            return True

        with self.assertRaisesRegex(ValueError, "文件已变"):
            self.run_order(card, host, accept=accept)
        self.assertEqual(len(host.sent), 1)

    def test_review_follows_failed_terminal_on_same_order(self):
        card = self.card()
        host = Host(card)

        def review(received, outcome):
            rows = write_host.read_order(self.custody, received)
            self.assertEqual(rows[-1]["outcome"], outcome)
            self.assertEqual(outcome["owner"], "owner")
            return True

        receipt = self.run_order(card, host, accept=lambda _, a, files: a["turn"] == "2", review=review)
        self.assertEqual(receipt["status"], "returned")
        rows = write_host.read_order(self.custody, card)
        self.assertEqual([row["outcome"]["status"] for row in rows if row["event"] == "terminal"],
                         ["failed", "returned"])

    def test_exclusion_while_an_order_is_in_progress(self):
        card = self.card()
        host = Host(card)

        def authorize(step, request):
            if step == "before-order":
                with self.assertRaisesRegex(ValueError, "已有占位"):
                    self.run_order(card, host)
                self.assertEqual(host.sent, [])
            return True

        self.assertEqual(self.run_order(card, host, authorize=authorize)["status"], "returned")
        self.assertEqual(len(host.sent), 1)
