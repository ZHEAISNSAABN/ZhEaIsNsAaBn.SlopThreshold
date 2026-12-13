"""Coverage for zh hooks install/status and the doctor wiring row.

Unittest style: the CI tool unit-test step runs unittest without pytest.
Contract under test: wiring is recreated from the pinned templates,
adopter keys/text outside the managed surfaces are preserved, stale
wiring is detected, and the legacy Cursor rule is superseded by the
AGENTS.md zh-hooks block.
"""

import importlib.util
import json
import pathlib
import sys
import tempfile
import unittest

TOOLS = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


zh = _load("zh")



def _with_hook_script(root):
    scripts = root / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    (scripts / "zh.sh").write_text("#!/usr/bin/env bash\nexit 0\n",
                                   encoding="utf-8")
    return root

class HooksInstallTests(unittest.TestCase):
    def test_install_creates_wiring_and_agents_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _with_hook_script(pathlib.Path(tmp))
            self.assertEqual(zh.hooks_install(root), 0)
            settings = json.loads(
                (root / ".claude" / "settings.json").read_text(encoding="utf-8"))
            commands = [h["command"] for g in settings["hooks"]["PostToolUse"]
                        for h in g["hooks"]]
            self.assertIn("bash scripts/zh.sh hook", commands)
            self.assertTrue((root / ".codex" / "hooks.json").is_file())
            agents = (root / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn(zh.AGENTS_BLOCK_BEGIN, agents)
            self.assertIn("install-tools.sh", agents)
            claude_md = (root / "CLAUDE.md").read_text(encoding="utf-8")
            self.assertIn("@AGENTS.md", claude_md)

    def test_install_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _with_hook_script(pathlib.Path(tmp))
            zh.hooks_install(root)
            before = {p: p.read_bytes() for p in
                      [root / ".claude" / "settings.json",
                       root / ".codex" / "hooks.json",
                       root / "AGENTS.md"]}
            self.assertEqual(zh.hooks_install(root), 0)
            for path, data in before.items():
                self.assertEqual(path.read_bytes(), data)

    def test_install_preserves_adopter_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _with_hook_script(pathlib.Path(tmp))
            claude = root / ".claude"
            claude.mkdir()
            (claude / "settings.json").write_text(json.dumps(
                {"model": "opus", "hooks": {"PreToolUse": [
                    {"matcher": "Bash", "hooks": [
                        {"type": "command", "command": "echo mine"}]}]}}),
                encoding="utf-8")
            self.assertEqual(zh.hooks_install(root), 0)
            data = json.loads(
                (claude / "settings.json").read_text(encoding="utf-8"))
            self.assertEqual(data["model"], "opus")
            self.assertEqual(
                data["hooks"]["PreToolUse"][0]["hooks"][0]["command"],
                "echo mine")
            self.assertIn("PostToolUse", data["hooks"])

    def test_install_refreshes_stale_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _with_hook_script(pathlib.Path(tmp))
            zh.hooks_install(root)
            path = root / ".claude" / "settings.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["hooks"]["PostToolUse"][0]["hooks"][0]["timeout"] = 5
            path.write_text(json.dumps(data), encoding="utf-8")
            templates = zh._load_wiring_templates()
            state, _detail = zh._wiring_file_state(
                path, zh._required_hook_entries(templates["claude"]))
            self.assertEqual(state, "stale")
            zh.hooks_install(root)
            fixed = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(
                fixed["hooks"]["PostToolUse"][0]["hooks"][0]["timeout"], 120)

    def test_install_skips_unparsable_and_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            claude = root / ".claude"
            claude.mkdir()
            (claude / "settings.json").write_text("{nope", encoding="utf-8")
            self.assertEqual(zh.hooks_install(root), 1)
            self.assertEqual(
                (claude / "settings.json").read_text(encoding="utf-8"),
                "{nope")

    def test_agents_block_preserves_adopter_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "AGENTS.md").write_text(
                "# My rules\n\nBe kind.\n", encoding="utf-8")
            zh.hooks_install(root)
            text = (root / "AGENTS.md").read_text(encoding="utf-8")
            self.assertTrue(text.startswith("# My rules\n\nBe kind.\n"))
            self.assertIn(zh.AGENTS_BLOCK_BEGIN, text)
            zh.hooks_install(root)
            self.assertEqual(
                (root / "AGENTS.md").read_text(encoding="utf-8"), text)

    def test_claude_md_import_preserves_adopter_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "CLAUDE.md").write_text(
                "# Mine\n\nCustom notes.\n", encoding="utf-8")
            zh.hooks_install(root)
            text = (root / "CLAUDE.md").read_text(encoding="utf-8")
            self.assertTrue(text.startswith("# Mine\n\nCustom notes.\n"))
            self.assertIn("@AGENTS.md", text)
            state, _detail = zh._claude_md_state(root / "CLAUDE.md")
            self.assertEqual(state, "current")

    def test_legacy_cursor_rule_migration_reported_not_silent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            rule = root / ".cursor" / "rules" / "slopthreshold.mdc"
            rule.parent.mkdir(parents=True)
            rule.write_text("old\n", encoding="utf-8")
            notes = zh._legacy_cursor_rule_step(root, force=False)
            self.assertTrue(rule.is_file())
            self.assertTrue(any("git rm" in n for n in notes))
            notes = zh._legacy_cursor_rule_step(root, force=True)
            self.assertFalse(rule.is_file())
            self.assertTrue(any("removed" in n for n in notes))
            backup = root / zh.ADOPT_BACKUP / ".cursor" / "rules" \
                / "slopthreshold.mdc"
            self.assertTrue(backup.is_file())

    def test_status_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            self.assertEqual(zh.hooks_status(root), 1)
            zh.hooks_install(root)
            self.assertEqual(zh.hooks_status(root), 0)

    def test_adopt_mergers_route_wiring_files(self):
        self.assertIs(zh._merger_for(".claude/settings.json"),
                      zh._merge_agent_wiring)
        self.assertIs(zh._merger_for(".codex/hooks.json"),
                      zh._merge_agent_wiring)
        self.assertIs(zh._merger_for("AGENTS.md"), zh._merge_agents_block)
        self.assertIs(zh._merger_for("CLAUDE.md"), zh._merge_claude_md)

    def test_ai_pack_no_longer_writes_cursor_rule(self):
        dsts = [dst for _src, dst in zh._AI_PACK_FILES]
        self.assertNotIn(".cursor/rules/slopthreshold.mdc", dsts)
        self.assertIn("AGENTS.md", dsts)
        self.assertIn("CLAUDE.md", dsts)

    def test_catalog_agent_wiring_in_every_profile(self):
        catalog = zh._load_gitignore_catalog()
        category = zh._catalog_category(catalog, "agent-wiring")
        self.assertIsNotNone(category)
        patterns = [p["pattern"] for p in category["adopt_patterns"]]
        self.assertIn(".claude/settings.json", patterns)
        self.assertIn(".codex/hooks.json", patterns)
        for profile, spec in catalog["repo_profiles"].items():
            self.assertIn("agent-wiring", spec["apply_sections"], profile)


if __name__ == "__main__":
    unittest.main()
