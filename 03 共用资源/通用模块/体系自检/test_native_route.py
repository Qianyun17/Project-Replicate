"""Exercise the trusted adapter with a deterministic transport and no account."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / ".agents/skills/rae-app-build/scripts"))
import native_route as route


class RouteTest(unittest.TestCase):
    def setUp(self):
        self.threads = {"root": dict(id="root", cwd=str(ROOT), model="gpt-6.3-astra", reasoningEffort="medium")}
        self.sent = []
        self.returned = []

    def call(self, method, **data):
        if method == "thread/read":
            return {"thread": self.threads[data["threadId"]]}
        if method == "model/list":
            return {"data": [dict(model=m, supportedReasoningEfforts=[dict(reasoningEffort=e)])
                             for m, e in (("gpt-6.1-sol", "low"), ("gpt-6.3-astra", "high"))]}
        if method == "account/rateLimits/read":
            return {"rateLimits": {"primary": {"usedPercent": 1, "resetsAt": 4102444800}}}
        if method == "thread/start":
            i = str(len(self.threads))
            self.threads[i] = dict(id=i, cwd=data["cwd"], model=data["model"],
                                   reasoningEffort=data["config"]["model_reasoning_effort"])
            return {"thread": self.threads[i]}
        if method == "turn/start":
            self.sent.append((data["model"], data["effort"]))
            return {"turn": {"id": str(len(self.sent))}}
        self.fail(method)

    def decide(self, owner, failed):
        self.assertEqual(owner, "root")
        if not failed:
            return "code", "simple", "A"
        self.assertEqual(failed, self.returned[0])
        return "review", "complex", "B"

    def receive(self, a):
        return dict(threadId=a["child"], turn=dict(id=a["turn"], status="completed")), a["turn"] == "2"

    def record(self, owner, a, event):
        self.assertEqual(owner, "root")
        self.returned.append(a)
        return True

    def exercise(self, **options):
        hooks = dict(decide=self.decide, reserve=lambda a: True, receive=self.receive, record=self.record)
        return route.run(self.call, ROOT, "root", **(hooks | options))

    def test_original_owner_reviews_before_retry(self):
        self.assertEqual(self.exercise()["status"], "returned")
        self.assertEqual(self.sent, [("gpt-6.1-sol", "low"), ("gpt-6.3-astra", "high")])
        self.assertEqual([r["status"] for r in self.returned], ["failed", "returned"])

    def test_wrong_or_missing_effort(self):
        for effort in ("high", None):
            self.threads["root"]["reasoningEffort"] = effort
            with self.assertRaises(ValueError):
                self.exercise()
        self.assertFalse(self.sent)

    def test_missing_or_mismatched_delivery(self):
        with self.assertRaises(ValueError):
            self.exercise(reserve=lambda a: False)
        self.assertFalse(self.sent)
        with self.assertRaises(ValueError):
            self.exercise(receive=lambda a: (dict(threadId="unrelated", turn={}), False))
        self.assertEqual(len(self.sent), 1)
        self.assertFalse(self.returned)

    def test_no_retry_when_owner_cannot_confirm(self):
        with self.assertRaises(ValueError):
            self.exercise(record=lambda *args: False)
        self.assertEqual(len(self.sent), 1)

    def test_foreign_retry_and_bad_difficulty(self):
        with self.assertRaises(ValueError):
            route.prepare(self.call, ROOT, "root", "code", "simple", "retry-reviewed",
                          previous=dict(owner="other", status="failed"))
        with self.assertRaises(ValueError):
            route.prepare(self.call, ROOT, "root", "controller", "medium", "ready")
        self.assertEqual(len(self.threads), 1)
