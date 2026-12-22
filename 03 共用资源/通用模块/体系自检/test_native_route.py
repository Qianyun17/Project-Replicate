"""Exercise the trusted adapter with a deterministic transport and no account."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / ".agents/skills/rae-app-build/scripts"))
import native_route as route


class RouteTest(unittest.TestCase):
    def setUp(self):
        self.threads = {"root": dict(id="root", cwd=str(ROOT), model="gpt-6.3-astra", reasoningEffort="medium")}
        self.sent = []
        self.turn_parameters = []
        self.started = []
        self.returned = []

    def call(self, method, **data):
        if method == "account/read":
            return {"account": {"type": "chatgpt"}}
        if method == "thread/read":
            return {"thread": self.threads[data["threadId"]]}
        if method == "model/list":
            return {"data": [dict(model=m, supportedReasoningEfforts=[dict(reasoningEffort=e)])
                             for m, e in (("gpt-6.1-sol", "low"), ("gpt-6.3-astra", "high"))]}
        if method == "account/rateLimits/read":
            return {"rateLimits": {"primary": {"usedPercent": 1, "resetsAt": 4102444800},
                                   "planType": "pro", "credits": {"hasCredits": False, "unlimited": False}}}
        if method == "thread/start":
            i = str(len(self.threads))
            self.threads[i] = dict(id=i, cwd=data["cwd"], model=data["model"],
                                   reasoningEffort=data["config"]["model_reasoning_effort"])
            self.started.append(data)
            return {"thread": self.threads[i], "sandbox": route.sandbox_policy(data["sandbox"]),
                    "approvalPolicy": "never", "serviceTier": "default",
                    "runtimeWorkspaceRoots": data["runtimeWorkspaceRoots"]}
        if method == "turn/start":
            self.turn_parameters.append(data)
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

    def test_workspace_write_rechecks_grant_and_sandbox(self):
        with TemporaryDirectory(dir=ROOT) as directory:
            root = Path(directory).resolve()
            self.threads["root"]["cwd"] = str(root)
            granted = []

            def authorize(a):
                granted.append(a.copy())
                return a["cwd"] == str(root)

            def receive(a):
                self.assertEqual(self.turn_parameters[-1]["sandboxPolicy"], route.sandbox_policy("workspace-write"))
                self.assertEqual(self.turn_parameters[-1]["serviceTierForTurn"], "default")
                (root / "synthetic.txt").write_text("fixture", encoding="ascii")
                return dict(threadId=a["child"], turn=dict(id=a["turn"], status="completed")), True

            result = route.run(self.call, root, "root", mode="workspace-write", authorize=authorize,
                               decide=self.decide, reserve=lambda a: True, receive=receive, record=self.record)
            self.assertEqual((root / "synthetic.txt").read_text(), "fixture")
            self.assertEqual(result["configuredReadback"], dict(model="gpt-6.1-sol", effort="low"))
            self.assertEqual([a.get("child") for a in granted], [None, result["child"]])
            self.assertNotIn("sandboxReadback", granted[0])
            self.assertEqual(granted[1]["sandboxReadback"]["runtimeWorkspaceRoots"], [str(root)])
            self.assertFalse(granted[1]["sandboxReadback"]["sandbox"]["networkAccess"])

    def test_write_without_current_grant_does_not_send(self):
        with self.assertRaisesRegex(ValueError, "写入授权"):
            self.exercise(mode="workspace-write")
        with self.assertRaisesRegex(ValueError, "写入授权"):
            self.exercise(mode="workspace-write", authorize=lambda a: False)
        self.assertEqual(self.started, [])
        with self.assertRaisesRegex(ValueError, "发送前"):
            self.exercise(mode="workspace-write", authorize=lambda a: "child" not in a)
        self.assertEqual(len(self.started), 1)
        self.assertEqual(self.sent, [])

    def test_extra_writable_root_refuses_dispatch(self):
        def call(method, **data):
            result = self.call(method, **data)
            if method == "thread/start":
                result["sandbox"]["writableRoots"] = [str(ROOT.parent)]
            return result

        with self.assertRaisesRegex(ValueError, "独占项目根"):
            route.run(call, ROOT, "root", mode="workspace-write", authorize=lambda a: True,
                      decide=self.decide, reserve=lambda a: True, receive=self.receive, record=self.record)
        self.assertEqual(self.sent, [])

    def test_failed_native_denial_and_unknown_return_to_owner_once(self):
        for error in ("unauthorized", "unknown", "usageLimitExceeded"):
            with self.subTest(error=error):
                def denied(a):
                    return dict(threadId=a["child"], turn=dict(id=a["turn"], status="failed",
                                error=dict(codexErrorInfo=error))), False

                prior = len(self.sent)
                result = self.exercise(receive=denied)
                self.assertEqual(len(self.sent), prior + 1)
                self.assertEqual(result["nativeFailure"], error)
                self.assertFalse(result["retryAllowed"])
                self.assertEqual(result, self.returned[-1])

    def test_ambiguous_acceptance_never_retries(self):
        def unknown(a):
            return dict(threadId=a["child"], turn=dict(id=a["turn"], status="completed")), None

        with self.assertRaisesRegex(ValueError, "验收状态不明确"):
            self.exercise(receive=unknown)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.returned, [])

    def test_no_paid_or_unverified_credits_path(self):
        for credits in (None, {"hasCredits": True, "unlimited": False}, {"hasCredits": False, "unlimited": True}):
            with self.subTest(credits=credits):
                def call(method, **kwargs):
                    response = self.call(method, **kwargs)
                    if method == "account/rateLimits/read":
                        response["rateLimits"]["credits"] = credits
                    return response

                with self.assertRaisesRegex(ValueError, "订阅内额度"):
                    route.run(call, ROOT, "root", decide=self.decide, reserve=lambda a: True,
                              receive=self.receive, record=self.record)
                self.assertFalse(self.started)
                self.assertFalse(self.sent)

    def test_business_and_service_retry_budgets_separate(self):
        terminal = iter(("completed", "failed", "failed"))

        def decide(owner, previous):
            if previous:
                self.assertEqual(previous, self.returned[-1])
            return "code", "simple", "retry only after receipt"

        def receive(a):
            status = next(terminal)
            turn = dict(id=a["turn"], status=status)
            if status == "failed":
                turn["error"] = dict(codexErrorInfo="serverOverloaded")
            return dict(threadId=a["child"], turn=turn), False

        result = self.exercise(decide=decide, receive=receive)
        self.assertEqual([r["failureKind"] for r in self.returned], ["business", "service", "service"])
        self.assertEqual([r["retryAllowed"] for r in self.returned], [True, True, False])
        self.assertEqual(result, self.returned[-1])

    def test_unknown_send_keeps_pending_reservation(self):
        ledger = []

        def call(method, **kwargs):
            if method == "turn/start":
                raise ValueError("native response lost")
            return self.call(method, **kwargs)

        with self.assertRaisesRegex(ValueError, "native response lost"):
            route.run(call, ROOT, "root", decide=self.decide, reserve=lambda a: ledger.append(a) is None,
                      receive=self.receive, record=self.record)
        self.assertEqual(len(ledger), 1)
        self.assertEqual(ledger[0]["status"], "pending")
        self.assertEqual(self.returned, [])
