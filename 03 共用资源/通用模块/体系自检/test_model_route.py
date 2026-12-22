"""Exercise the same read-only CLI a controller uses before native dispatch."""

import json
from pathlib import Path
import subprocess
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[3]
ROSTER = """Available model overrides (optional; inherited parent model is preferred):
- `gpt-6.3-astra`: Current model. Reasoning efforts: low, medium (default), high.
- `gpt-6.2-astra`: Complex coding. Reasoning efforts: low (default), medium, high.
- `gpt-6.2-sol`: Everyday coding. Reasoning efforts: low (default), medium, high.
- `gpt-6.1-terra`: Visual work. Reasoning efforts: low (default), medium, high.
- `gpt-6-luna`: Smaller tasks. Reasoning efforts: low, medium (default).
"""


def window(used=60, days=5):
    return {"usedPercent": used, "windowDurationMins": 10080,
            "resetsAt": int(time.time() + days * 86400)}


class ModelRoute(unittest.TestCase):
    def route(self, task, level, *, roster=ROSTER, model="gpt-6.3-astra", state="ready",
              usage=None, tokens=None, raw=False, effort="medium", speed=None):
        command = [sys.executable, "-B", "-X", "utf8", "00 工作台/系统配置/rae.py",
                   "route", task, level, "--controller-model", model]
        if effort:
            command.extend(("--controller-effort", effort))
        if state:
            command.extend(("--dispatch-state", state))
        if usage is None:
            usage = {"ordinaryUsageAllowed": True, "rateLimits": {"primary": window()}}
        source = roster if raw else json.dumps({"models": roster, "usage": usage, "tokens": tokens, "speed": speed})
        run = subprocess.run(command, cwd=ROOT, input=source, capture_output=True,
                             encoding="utf-8", timeout=10)
        return run.returncode, json.loads(run.stdout)

    def test_adapt_to_task_and_difficulty(self):
        for task, level, model, effort in (
            ("light", "simple", "gpt-6-luna", "low"),
            ("code", "routine", "gpt-6.2-sol", "medium"),
            ("code", "complex", "gpt-6.3-astra", "high"),
            ("interface", "simple", "gpt-6.1-terra", "low"),
            ("interface", "routine", "gpt-6.1-terra", "medium"),
            ("architecture", "simple", "gpt-6.3-astra", "high"),
            ("review", "complex", "gpt-6.3-astra", "high"),
        ):
            with self.subTest(task=task, level=level):
                code, result = self.route(task, level)
                self.assertEqual(code, 0)
                self.assertEqual(result["原生参数"], {"model": model, "reasoning_effort": effort})

    def test_never_invent_a_model_or_effort(self):
        low_only = "- `gpt-6.1-terra`: Visual work. Reasoning efforts: low (default)."
        code, report = self.route("interface", "routine", roster=low_only)
        self.assertEqual(code, 2)
        self.assertNotIn("原生参数", report)
        code, report = self.route("architecture", "complex", roster=ROSTER.splitlines()[1])
        self.assertEqual(code, 0)
        self.assertEqual(report["原生参数"], {"model": "gpt-6.3-astra", "reasoning_effort": "high"})

    def test_block_unreviewed_dispatch_and_check_controller(self):
        for state in ("active", "stopped", "failed", "unknown", None):
            with self.subTest(state=state):
                code, report = self.route("code", "routine", state=state)
                self.assertEqual(code, 2)
                self.assertNotIn("原生参数", report)
        code, report = self.route("code", "routine", model="gpt-6.2-sol")
        self.assertEqual(code, 2)
        self.assertNotIn("原生参数", report)
        code, report = self.route("code", "complex", state="retry-reviewed")
        self.assertEqual(code, 0)
        self.assertEqual(report["原生参数"]["model"], "gpt-6.3-astra")

    def test_standard_estimate_separates_cached_input_and_public_data(self):
        usage = {"ordinaryUsageAllowed": True, "accountId": "private-account-fixture",
                 "rateLimitsByLimitId": {"codex": {"primary": window(), "credits": {"balance": "private-balance"}}}}
        code, report = self.route("code", "routine", usage=usage,
                                  tokens={"uncached_input": 9000, "cached_input": 1000, "output": 1000})
        self.assertEqual(code, 0)
        self.assertEqual(report["费用参考"]["标准速度任务预估Credits"], 0.7025)
        self.assertEqual(report["额度"]["primary"]["剩余百分比"], 40)
        self.assertNotIn("private-", json.dumps(report))
        _, unknown = self.route("code", "routine")
        self.assertIsNone(unknown["费用参考"]["标准速度任务预估Credits"])

    def test_quota_blocks_and_prefers_codex_over_legacy(self):
        for usage, expected in (
            ({"ordinaryUsageAllowed": False, "rateLimits": {"primary": window()}}, "受限"),
            ({"rateLimits": {"primary": window(), "spendControlReached": True}}, "受限"),
            ({"rateLimits": {"primary": window(), "rateLimitReachedType": "native-limit"}}, "受限"),
            ({"rateLimits": {"primary": window(), "secondary": window(100)}}, "受限"),
            ({"rateLimits": {"primary": window(days=-1)}}, "未知"),
            ({"rateLimits": {"primary": window(used=None)}}, "未知"),
            ({"rateLimitsByLimitId": {"codex": {"primary": window(100)}},
              "rateLimits": {"primary": window()}}, "受限"),
        ):
            with self.subTest(usage=usage):
                code, report = self.route("light", "simple", usage=usage)
                self.assertEqual(code, 2)
                self.assertEqual(report["额度"]["状态"], expected)
                self.assertNotIn("原生参数", report)
        code, report = self.route("code", "routine", raw=True)
        self.assertEqual(code, 2)
        self.assertEqual(report["额度"]["状态"], "未知")

    def test_tight_quota_preserves_quality_floor(self):
        usage = {"rateLimits": {"primary": window(used=90)}}
        code, report = self.route("code", "complex", usage=usage)
        self.assertEqual(code, 0)
        self.assertEqual(report["额度"]["状态"], "紧张")
        self.assertIn("减少并行", report["操作"])
        self.assertEqual(report["原生参数"], {"model": "gpt-6.3-astra", "reasoning_effort": "high"})
        usage = {"rateLimits": {"primary": window(used=90, days=0.01)}}
        _, report = self.route("code", "complex", usage=usage)
        self.assertEqual(report["额度"]["状态"], "可用")

    def test_every_controller(self):
        for effort in (None, "high", "low", "max"):
            self.assertNotIn("原生参数", self.route("review", "complex", effort=effort)[1])
        for level in ("simple", "routine", "complex"):
            self.assertEqual(self.route("controller", level)[1]["原生参数"],
                             dict(model="gpt-6.3-astra", reasoning_effort="medium"))
        self.assertEqual(self.route("controller", "routine", roster=ROSTER.splitlines()[2])[0], 2)

    def test_sol_for_simple_code(self):
        roster = ROSTER + "- `gpt-6.1-sol`: Sol. Reasoning efforts: low, medium.\n"
        self.assertEqual(self.route("code", "simple", roster=roster)[1]["原生参数"]["model"], "gpt-6.1-sol")

    def test_included_usage_policy_is_separate_from_credit_cost(self):
        usage = {"rateLimits": {"planType": "promax", "primary": window()}}
        for speed, eligible in (("standard", True), ("fast", False), (None, False)):
            with self.subTest(speed=speed):
                _, report = self.route("architecture", "complex", usage=usage, speed=speed,
                                       tokens=dict(uncached_input=10000, cached_input=0, output=0))
                self.assertEqual(report["订阅参考"]["Astra订阅口径已匹配"], eligible)
                self.assertEqual("三倍" in report["订阅参考"]["选型依据"], eligible)
                self.assertEqual(report["费用参考"]["标准速度任务预估Credits"], 2.0)
                self.assertEqual(report["额度"]["primary"]["剩余百分比"], 40)
        _, report = self.route("interface", "routine", usage=usage, speed="standard")
        self.assertEqual(report["原生参数"]["model"], "gpt-6.1-terra")
        usage["rateLimits"]["planType"] = "enterprise"
        _, report = self.route("architecture", "complex", usage=usage, speed="standard")
        self.assertFalse(report["订阅参考"]["Astra订阅口径已匹配"])
