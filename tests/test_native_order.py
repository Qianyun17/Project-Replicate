import sys
import unittest
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / ".agents/skills/rae-app-build/scripts")
)
import order_check as oc


class Native(unittest.TestCase):
    def test_temp_heredoc(self):
        item = {
            "shellToolCall": {
                "args": {
                    "command": """mkdir -p "/tmp/example" && cat > "/tmp/example/app.js" << 'EOF'
const x = 30
EOF"""
                }
            }
        }
        self.assertIn("/tmp/example/app.js", oc.writes(item))
        self.assertFalse(
            oc.writes({"shellToolCall": {"args": {"command": "cat /tmp/readme.js"}}})
        )

    def test_editor_and_probe(self):
        item = {
            "function": {
                "name": "write",
                "arguments": '{"file_path":"04 程序源码/index.html"}',
            }
        }
        self.assertEqual(oc.writes(item), ["04 程序源码/index.html"])
        self.assertTrue(oc.prototype("02 技术设计/probe.py", Path.cwd()))
        self.assertFalse(oc.prototype("02 技术设计/../04 程序源码/x.py", Path.cwd()))

    def test_incomplete_never_certifies(self):
        with self.assertRaises(ValueError):
            oc.audit([], Path.cwd(), "https://example.invalid/", 15)

    def events(self):
        self.root = Path.cwd()
        source = {"args": {"command": "cat > /tmp/draft.js << 'EOF'\nconst a=1;\nEOF"}}
        run = {"args": {"command": "python3 -B rae.py run Example"}}
        events = [
            dict(type="system", subtype="init", cwd=str(self.root)),
            dict(
                type="user",
                message=dict(
                    content=[dict(type="text", text="https://example.invalid/")]
                ),
            ),
        ]
        for i, (t, call) in enumerate([(1, source), (10, run)]):
            for mode in ["started", "completed"]:
                end = mode == "completed"
                events.append(
                    dict(
                        type="tool_call",
                        subtype=mode,
                        call_id=str(i),
                        timestamp_ms=t + 6 * end,
                        tool_call=dict(
                            shellToolCall={**call, "result": {"success": {}}}
                            if end
                            else call
                        ),
                    )
                )
        events.append(dict(type="result", subtype="success"))
        return [dict(session_id="private", **x) for x in events]

    def check(self, events):
        return oc.audit(events, self.root, "https://example.invalid/", 15)

    def test_native_risk_is_minimal(self):
        data = self.events()
        info = self.check(data)
        self.assertEqual(len(info["需复核"]), 1)
        self.assertNotIn("draft", str(info))
        data[3]["tool_call"]["shellToolCall"]["result"] = {"error": {}}
        self.assertIn("失败", self.check(data)["需复核"][0]["工具回执"])

    def test_unmatched_receipt(self):
        data = self.events()
        for missing in range(len(data)):
            with self.assertRaises((KeyError, ValueError)):
                self.check(data[:missing] + data[missing + 1 :])
        data[5]["timestamp_ms"] = 12
        with self.assertRaises(ValueError):
            self.check(data)

    def test_probe_strings_not_commands(self):
        shell = {
            "shellToolCall": {
                "args": {
                    "command": """python3 <<'PY'
source="Path('engine.mjs').write_text('init')"
Path('02 技术设计/probe.py').write_text(source)
PY"""
                }
            }
        }
        self.assertEqual(oc.writes(shell), ["02 技术设计/probe.py"])
