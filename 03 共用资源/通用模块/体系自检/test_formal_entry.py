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
from test_write_host import Host
from write_host import Card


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
        host = Host(Card("fixture-order", "Fixture", "a" * 64, worker, "code", "simple", "fixture",
                         ("index.html",)))

        def grant(c):
            return dict(context=c, owner="owner", turn="parent-turn", order="fixture-order",
                        workspace=str(worker), custody=str(custody), artifacts=["index.html"],
                        level="simple", expires=int(time.time()) + 60, sole_writer=True,
                        withdrawn=False, in_flight=False)

        with contextlib.redirect_stdout(io.StringIO()) as output:
            rae.main(["dispatch-write", "Fixture", "--request", "fixture"], read_development=grant,
                     development_host=host)
        result = json.loads(output.getvalue())
        self.assertEqual([item["path"] for item in result["delivery"]], ["index.html"])
        self.assertTrue((custody / "order-fixture-order" / "receipts.jsonl").is_file())
        with self.assertRaisesRegex(ValueError, "已有占位"):
            rae.main(["dispatch-write", "Fixture", "--request", "fixture"], read_development=grant,
                     development_host=host)
        self.assertEqual(len(host.sent), 1)

    def test_stage_card_collects_tool_results_without_manual_receipt_parameters(self):
        self.begin(self.grant)
        self.enterContext(patch.object(rae.v, "judge", return_value=([{}] * 5, "")))
        path = "04 程序源码/fixture.html"
        (self.project / path).write_text("<p>fixture</p>", encoding="utf-8")
        declaration = {"待核事实": "核下载输出", "文件": [path], "事实读数": ["download", "text"],
                       "输入读数": ["filled"], "控件": {"field": "文本", "button": "下载"}}
        self.enterContext(patch.object(rae.v, "read", return_value={
            "工具验收": {"F001": [declaration], "F002": [declaration]},
            "新样本": {"F001": {"输入": "aaa", "预期": "a"}, "F002": {"输入": "bbb", "预期": "b"}},
        }))
        stamp = rae.s.digest(rae.s.snapshot(self.project))
        response = {"status": "observations_incomplete", "stage_pin": stamp,
                    "items": [
                        {"feature": "F001", "phase": "acceptance", "status": "observation_ready",
                         "stage_pin": stamp, "plan": "a"*64, "receipt_sha256": "b"*64,
                         "tool": 53, "values": {"filled": "aaa", "download": {"text": "A"}}},
                        {"feature": "F002", "phase": "acceptance", "status": "missing_dependency",
                         "reason": "fixture"},
                    ]}
        call = self.enterContext(patch.object(rae.subprocess, "run", return_value=subprocess.CompletedProcess(
            [], 2, stdout=rae.dump(response))))
        _, findings = rae.collect_stage_observations(self.project, lambda ctx: {"context": ctx, "allowed": True})
        self.assertEqual(findings[0]["实得"], "A")
        self.assertFalse(findings[0]["符合预期"])
        self.assertEqual(findings[1]["工具状态"], "missing_dependency")
        self.assertFalse(findings[1]["符合预期"])
        self.assertIn("observe-features", call.call_args.args[0])
        self.assertEqual(json.loads(call.call_args.kwargs["input"])[0]["args"]["value"], "aaa")
        response["items"][0]["values"]["download"]["text"] = "a"
        call.return_value = subprocess.CompletedProcess([], 2, stdout=rae.dump(response))
        _, findings = rae.collect_stage_observations(self.project, lambda ctx: {"context": ctx, "allowed": True})
        self.assertTrue(findings[0]["符合预期"])

    def test_declared_tools_require_one_matching_observation_per_feature(self):
        card = {"工具验收": {"F001": [{"待核事实": "读下载"}]}, "新样本": {"F001": {"预期": "文字\n"}}}
        self.enterContext(patch.object(rae.v, "read", return_value=card))
        with self.assertRaisesRegex(ValueError, "缺逐项工具实得回执"):
            rae.v.check_tool_findings({}, 6, None)
        matched = {"功能": "F001", "事实": "读下载", "预期": "文字\n", "实得": "文字\n", "符合预期": True,
                   "计划": "a"*64, "原回执": "b"*64, "工具阶段": "c"*64}
        rae.v.check_tool_findings({}, 6, [matched])
        with self.assertRaisesRegex(ValueError, "锁定预期不符"):
            rae.v.check_tool_findings({}, 6, [matched | {"实得": "其他"}])
        card["工具验收"]["F001"].append({"待核事实": "读状态"})
        with self.assertRaisesRegex(ValueError, "只支持一个"):
            rae.v.tool_expectations({}, 6)
        card.pop("工具验收")
        rae.v.check_tool_findings({}, 6, None)
