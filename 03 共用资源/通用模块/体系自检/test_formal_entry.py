"""Synthetic checks for host authorization and observed downloads."""

import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "00 工作台/系统配置"))
import rae
import development_order


class FormalEntry(unittest.TestCase):
    def setUp(self):
        self.workspace = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.workspace)
        self.enterContext(patch.object(rae, "ROOT", self.workspace))
        self.enterContext(patch.object(rae, "release", return_value="fixture"))
        rae.INSTALL.parent.mkdir()
        rae.write(rae.INSTALL, {"方法": "fixture", "安装代号": "a" * 32})
        holds = Path(rae.s.BOARD_HOLDS)
        holds.parent.mkdir()
        holds.write_text("{}", encoding="utf-8")
        Path(rae.project.BOARD).write_text("# Fixture\n", encoding="utf-8")
        Path(rae.project.BASE).mkdir()
        self.url = "https://example.invalid/fixture"
        self.project = rae.project.folder("Fixture")

    def grant(self, context, **changes):
        grant = dict(context=context, source="delegated", owner="parent", writer="child",
                     turn="turn", order="order", expires=int(time.time()) + 60, dedicated=True,
                     sole_writer=True, withdrawn=False, in_flight=False)
        return grant | changes

    def begin(self, reader):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            rae.main(["begin", "Fixture", self.url, "--request", "fixture"], read_intake=reader)
        return json.loads(output.getvalue())

    def test_delegated_begin_and_duplicate(self):
        report = self.begin(self.grant)
        self.assertEqual(report["接单来源"], "delegated")
        files = rae.s.snapshot(self.project)
        self.assertEqual(rae.v.target(files)["链接"], self.url)
        self.assertIn(rae.v.card(1), files)
        board = Path(rae.project.BOARD).read_bytes()
        with self.assertRaisesRegex(ValueError, "已有项目"):
            self.begin(self.grant)
        self.assertEqual(rae.s.snapshot(self.project), files)
        self.assertEqual(Path(rae.project.BOARD).read_bytes(), board)

    def test_owner_direct_and_missing_native_authority(self):
        with self.assertRaisesRegex(ValueError, "未核"):
            self.begin(lambda _: None)
        with self.assertRaisesRegex(ValueError, "委托"):
            self.begin(lambda c: self.grant(c, source="direct"))
        self.assertFalse(self.project.exists())
        self.assertEqual(self.begin(lambda c: self.grant(c, source="direct", writer="parent"))["接单来源"],
                         "direct")

    def test_revoked_between_query_and_creation(self):
        replies = iter((False, True))
        with self.assertRaisesRegex(ValueError, "停撤"):
            self.begin(lambda c: self.grant(c, withdrawn=next(replies)))
        self.assertFalse(self.project.exists())

    def test_readback_values_determine_download_comparison(self):
        self.begin(self.grant)
        self.enterContext(patch.object(rae.v, "judge", return_value=([{}] * 5, "")))
        self.enterContext(patch.object(rae.v, "kind", return_value="网页"))
        self.enterContext(patch.object(rae.v, "interface_entry", return_value="04 程序源码/app.html"))
        self.enterContext(patch.object(rae.v, "read", return_value={
            "新样本": {"F001": {"预期": "A\n", "输入": "A\nA"}}
        }))
        call = self.enterContext(patch.object(rae.subprocess, "run"))
        for actual, match in (("A\n", True), ("A\nA\n", False), ("", False)):
            raw = actual.encode("utf-8")
            reply = dict(status="observation_ready", tool=53, plan="a" * 64, receipt_sha256="b" * 64,
                         phase="acceptance", feature="F001", stage_pin=rae.s.digest(rae.s.snapshot(self.project)), values=dict(
                             filled="A\nA", download=dict(text=actual, bytes=len(raw),
                                                          sha256=hashlib.sha256(raw).hexdigest())))
            call.return_value = subprocess.CompletedProcess([], 0, stdout=rae.dump(reply))
            _, comparison = rae.download_observation(self.project, "a" * 64, "b" * 64, "F001")
            self.assertEqual(comparison["实得"], actual)
            self.assertIs(comparison["符合预期"], match)
        self.assertIn("read-observation", call.call_args.args[0])
        reply["values"]["filled"] = "different fixture"
        call.return_value = subprocess.CompletedProcess([], 0, stdout=rae.dump(reply))
        with self.assertRaisesRegex(ValueError, "输入不同"):
            rae.download_observation(self.project, "a" * 64, "b" * 64, "F001")

    def test_development_reserves_one_order_outside_worker_workspace(self):
        self.begin(self.grant)
        area = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        worker = area / "worker"
        custody = area / "custody"
        worker.mkdir()
        custody.mkdir()
        self.enterContext(patch.object(rae.v, "judge", return_value=([{}] * 4, "")))
        terminal = {"turn": {"status": "completed"}}
        host = type("Host", (), {"call": None, "wait": lambda *args: (terminal, {"status": "done"})})()
        connection = self.enterContext(patch.object(development_order, "connect",
                                                     return_value=contextlib.nullcontext(host)))
        self.enterContext(patch.object(development_order.native_route, "start", return_value="controller"))

        def native_run(call, cwd, owner, *, mode, authorize, decide, reserve, receive, record):
            assignment = dict(cwd=str(cwd), owner=owner, child="executor", turn="child-turn",
                              promptSha256="a" * 64, status="returned")
            self.assertEqual(mode, "workspace-write")
            self.assertTrue(authorize(assignment))
            self.assertTrue(reserve(assignment))
            self.assertTrue((custody / "fixture-order.pending").is_file())
            self.assertEqual(list(worker.iterdir()), [])
            (worker / "index.html").write_text("<p>fixture</p>", encoding="utf-8")
            event, accepted = receive(assignment)
            self.assertTrue(accepted)
            self.assertTrue(record(owner, assignment, event))
            return assignment

        self.enterContext(patch.object(development_order.native_route, "run", side_effect=native_run))

        def grant(c):
            return dict(context=c, owner="main", turn="parent-turn", order="fixture-order",
                        workspace=str(worker), custody=str(custody), artifacts=["index.html"],
                        level="simple", expires=int(time.time()) + 60, sole_writer=True,
                        withdrawn=False, in_flight=False)

        with contextlib.redirect_stdout(io.StringIO()) as output:
            rae.main(["dispatch-write", "Fixture", "--request", "fixture"], read_development=grant)
        result = json.loads(output.getvalue())
        self.assertEqual(list(result["artifacts"]), ["index.html"])
        self.assertTrue((custody / "fixture-order.jsonl").is_file())
        with self.assertRaises(FileExistsError):
            rae.main(["dispatch-write", "Fixture", "--request", "fixture"], read_development=grant)
        connection.assert_called_once()
