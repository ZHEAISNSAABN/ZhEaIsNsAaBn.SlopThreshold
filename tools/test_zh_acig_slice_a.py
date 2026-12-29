"""ACIG slice A: hooks never invoke bare python (Windows Store stub)
and zh update names a PATH shadow instead of silently losing to it.
Unittest style (CI runs unittest)."""

import contextlib
import io
import pathlib
import sys
import unittest
from unittest import mock

TOOLS = pathlib.Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
import zh  # noqa: E402


class BarePythonHookTests(unittest.TestCase):
    def test_retire_bare_python_zh_hook(self):
        hooks = {"PreToolUse": [{"matcher": "Write", "hooks": [
            {"type": "command",
             "command": "python tools/zh.py hook"},
            {"type": "command",
             "command": "python3 -m slopthreshold.zh hook"},
            {"type": "command", "command": "my-own-check --fast"},
        ]}]}
        changes = zh._retire_hook_entries(hooks)
        kept = [h["command"] for g in hooks["PreToolUse"]
                for h in g["hooks"]]
        self.assertEqual(kept, ["my-own-check --fast"])
        self.assertTrue(any("bare-python" in c for c in changes))

    def test_scripts_probe_interpreters(self):
        for rel in ("scripts/zh.sh", "scripts/install-tools.sh",
                    "packs/three-layer-wiring/scripts/zh.sh",
                    "packs/three-layer-wiring/scripts/install-tools.sh"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("real_python", text, rel)
            self.assertIn(".zh/venv", text, rel)
            self.assertNotIn('exec python3', text, rel)
            self.assertNotIn('\npython3 -m venv', text, rel)


class _Args:
    local = False
    to_version = None


class UpdateShadowTests(unittest.TestCase):
    def test_update_warns_on_shadow(self):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(zh, "_ensure_global_zh",
                               return_value=(True, "9.9.9")), \
                mock.patch.object(zh, "_write_wrapper",
                                  return_value=(pathlib.Path("/w/zh"),
                                                "")), \
                mock.patch.object(zh, "_zh_path_shadow",
                                  return_value="/old/zh"), \
                mock.patch.object(zh, "_pinned_zh_version",
                                  return_value=""), \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = zh.cmd_update(_Args())
        self.assertEqual(code, 0)
        self.assertIn("/old/zh shadows the wrapper", err.getvalue())


if __name__ == "__main__":
    unittest.main()
