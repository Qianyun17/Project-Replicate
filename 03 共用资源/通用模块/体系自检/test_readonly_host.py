"""The outer terminal owns the allowance, transport and original controller."""
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
import json
import sys
from queue import Queue
from collections import deque

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / ".agents/skills/rae-app-build/scripts"))
import readonly_host as host


class Native:
    def __init__(self):
        self.threads = {}
        self.turns = []
        self.allowance_reads = 0

    def call(self, method, **params):
        if method == "thread/start":
            key = str(len(self.threads))
            self.threads[key] = dict(id=key, cwd=str(ROOT), model=params["model"],
                                     reasoningEffort=params["config"]["model_reasoning_effort"])
            return {"thread": self.threads[key]}
        if method == "thread/read":
            return {"thread": self.threads[params["threadId"]]}
        if method == "account/rateLimits/read":
            self.allowance_reads += 1
            return {"rateLimits": {"primary": dict(usedPercent=8, resetsAt=4102444800)}}
        if method == "model/list":
            return {"data": [dict(model="gpt-6-luna", supportedReasoningEfforts=[dict(reasoningEffort="low")])]}
        if method == "turn/start":
            self.turns.append(params)
            return {"turn": {"id": str(len(self.turns))}}
        raise AssertionError(method)

    def wait(self, thread, turn):
        fmt = self.turns[-1].get("outputSchema")
        if fmt == host.ORDER:
            return {}, dict(action="send", task="light", level="simple")
        if fmt == host.REVIEW:
            return {}, dict(action="retry", correction="read supplement")
        ok = "supplement-value" in self.turns[-1]["input"][0]["text"]
        return (dict(threadId=thread, turn=dict(id=turn, status="completed")),
                dict(status="done" if ok else "failed", answer="42" if ok else "missing"))


class HostTest(TestCase):
    def test_same_owner_and_no_early_supplement(self):
        api, log = Native(), StringIO()
        out = host.execute(ROOT, dict(task="input", supplement="supplement-value"), api, log)
        self.assertEqual(out["answer"], "42")
        self.assertEqual([t["threadId"] for t in api.turns], ["0", "1", "0", "0", "2"])
        self.assertGreaterEqual(api.allowance_reads, 2)
        self.assertNotIn("supplement-value", log.getvalue())
        self.assertEqual([i["status"] for i in out["attempts"]], ["failed", "returned"])

    def test_retry_is_bounded_and_second_failure_returned(self):
        api = Native()
        out = host.execute(ROOT, dict(task="missing"), api, StringIO())
        self.assertEqual(out["status"], "failed")
        self.assertEqual(len(out["attempts"]), 2)
        self.assertEqual(api.turns[-1]["threadId"], "0")
        self.assertEqual(api.turns[-1]["outputSchema"], host.REVIEW)

    def test_permission_stop_is_explained_without_dispatch(self):
        api = Native()
        api.wait = lambda *_: ({}, dict(action="stop", reason="权限不足"))
        out = host.execute(ROOT, dict(task="needs external operation"), api, StringIO())
        self.assertEqual((out["status"], out["stopReason"]), ("stopped", "权限不足"))
        self.assertEqual(out["attempts"], [])

    def test_no_duplicate_or_cross_directory_submission(self):
        with TemporaryDirectory() as temp, mock.patch.object(host, "connect") as connect:
            root = Path(temp).resolve()
            for key in ("../outside", "", "a/b"):
                with self.assertRaises(ValueError):
                    host.dispatch(root, dict(id=key, task="one"))
            folder = root / ".local/readonly-orders"
            folder.mkdir(parents=True)
            (folder/"order-test.jsonl").touch()
            with self.assertRaises(ValueError):
                host.dispatch(root, dict(id="test", task="one"))
            connect.assert_not_called()

    def test_transport_never_accepts_write_or_network(self):
        for sandbox in ({"type": "workspaceWrite"}, {"type": "readOnly", "networkAccess": True}):
            api = host.Session.__new__(host.Session)
            api.serial, api.events, api.queue = 0, deque(), Queue()
            api.write = mock.Mock()
            api.queue.put(json.dumps(dict(id=1, result=dict(sandbox=sandbox))))
            with self.assertRaises(ValueError):
                api.call("thread/start")
            self.assertEqual(api.write.call_args.args[0]["params"]["sandbox"], "read-only")

    def test_early_terminal_event_and_reroute(self):
        api = host.Session.__new__(host.Session)
        api.serial, api.events, api.queue = 0, deque(), Queue()
        api.write = mock.Mock()
        for event in [dict(method="item/completed", params=dict(threadId="a", turnId="b",
                          item=dict(type="agentMessage", text='{"answer":"ok"}'))),
                      dict(method="turn/completed", params=dict(threadId="a", turn=dict(id="b", status="completed"))),
                      dict(id=1, result={}), dict(method="model/rerouted")]:
            api.queue.put(json.dumps(event))
        api.call("turn/start")
        self.assertEqual(api.wait("a", "b")[1]["answer"], "ok")
        with self.assertRaises(ValueError):
            api.wait("a", "c")
