"""Coverage for interactive adopt: feature groups, templates,
smelliness placement, recorded preferences, pending decisions and the
hand-rolled checkbox editor. Unittest style (CI runs unittest)."""

import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

TOOLS = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


zh = _load("zh")


def _args(**overrides):
    base = {"kind": "library", "pip": True, "plan": False, "force": False,
            "template": None, "smell": None, "interactive": False}
    base.update(overrides)
    return types.SimpleNamespace(**base)


def _fake_pack_source(root):
    (root / "editorconfig-pack").mkdir(parents=True)
    (root / "editorconfig-pack" / ".editorconfig").write_text(
        "root = true\n", encoding="utf-8")
    (root / "editorconfig-pack" / "Directory.Build.props").write_text(
        "<Project />\n", encoding="utf-8")
    hooks = root / "three-layer-wiring" / ".githooks"
    hooks.mkdir(parents=True)
    (hooks / "pre-commit").write_text("#!/usr/bin/env bash\n",
                                      encoding="utf-8")
    scripts = root / "three-layer-wiring" / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "zh.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    (scripts / "install-tools.sh").write_text("#!/usr/bin/env bash\n",
                                              encoding="utf-8")
    workflows = root / "three-layer-wiring" / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "quality.yml").write_text(
        "name: quality\njobs:\n  backend:\n    steps:\n"
        "      - run: python3 tools/validate_guide_tags.py "
        "docs/STYLE_GUIDE.md --strict\n"
        "      - run: python3 tools/check_package_health.py "
        "--props Directory.Packages.props\n"
        "  pr-comment:\n    steps:\n"
        "      - run: python3 tools/pr_comment.py\n",
        encoding="utf-8")
    starters = root / "project-guide-starters"
    starters.mkdir(parents=True)
    (starters / "library-STYLE_GUIDE.md").write_text("# Guide\n",
                                                     encoding="utf-8")
    ai = root / "ai-hooks-pack"
    (ai / "claude-code").mkdir(parents=True)
    (ai / "codex").mkdir(parents=True)
    (ai / "claude-code" / "settings.json").write_text("{}\n",
                                                     encoding="utf-8")
    (ai / "claude-code" / "CLAUDE.md").write_text("@AGENTS.md\n",
                                                 encoding="utf-8")
    (ai / "codex" / "hooks.json").write_text("{}\n", encoding="utf-8")
    (ai / "agents-block.md").write_text("block\n", encoding="utf-8")
    return root


class RegistryTests(unittest.TestCase):
    def test_all_brief_groups_present(self):
        self.assertEqual(
            set(zh.FEATURE_GROUP_IDS),
            {"gitignore", "editorconfig", "hooks-wiring", "ci-workflows",
             "codeowners", "dependabot", "baseline", "lockfiles", "docs",
             "style-guide", "skill-install", "python-types", "legacy-warn",
             "package-profile", "licenses", "deadcode", "api-diff",
             "packaging", "complexity", "mutation", "flaky"})

    def test_every_group_declares_files_placement_templates(self):
        for group in zh.FEATURE_GROUPS:
            self.assertTrue(group["description"])
            self.assertTrue(group["files"])
            self.assertEqual(set(group["placement"]),
                             {"smelly", "semi-smelly", "non-smelly"})
            self.assertEqual(set(group["templates"]),
                             {"stealth", "minimal", "full"})

    def test_semi_smelly_commits_only_the_contract_groups(self):
        committed = {g["id"] for g in zh.FEATURE_GROUPS
                     if g["placement"]["semi-smelly"] == "committed"}
        # python-types commits too: mypy.ini + the exemptions
        # ratchet are contract CI/base-ref comparison needs tracked.
        self.assertEqual(committed, {"editorconfig", "style-guide",
                                     "ci-workflows", "python-types",
                                     "package-profile",
                                     "licenses", "deadcode", "api-diff",
                                     "packaging", "complexity", "mutation",
                                     "flaky"})

    def test_github_only_groups_skip_when_not_smelly(self):
        for gid in ("codeowners", "dependabot"):
            self.assertEqual(zh._placement(gid, "smelly"), "committed")
            self.assertEqual(zh._placement(gid, "semi-smelly"), "skipped")
            self.assertEqual(zh._placement(gid, "non-smelly"), "skipped")
        # CI commits under semi-smelly; the workflow pip-installs
        # zh instead of calling vendored tools/.
        self.assertEqual(zh._placement("ci-workflows", "semi-smelly"),
                         "committed")
        self.assertEqual(zh._placement("ci-workflows", "non-smelly"),
                         "skipped")

    def test_semi_smelly_places_no_machinery_groups(self):
        for gid in ("hooks-wiring", "skill-install", "docs"):
            self.assertEqual(zh._placement(gid, "semi-smelly"),
                             "skipped")
        for dst in ("tools/zh.py", "tools/check_characters.py",
                    ".claude/settings.json", ".codex/hooks.json",
                    "CLAUDE.md", "AGENTS.md", "scripts/zh.sh",
                    ".githooks/pre-commit", ".agents/skills/x",
                    "skills-lock.json"):
            self.assertTrue(zh._semi_banned(dst), dst)
        for dst in ("zh.json", ".editorconfig", "docs/STYLE_GUIDE.md",
                    ".github/workflows/quality.yml"):
            self.assertFalse(zh._semi_banned(dst), dst)

    def test_stealth_template_has_no_visible_machinery_groups(self):
        decisions = zh._template_decisions("stealth")
        for gid in ("ci-workflows", "codeowners", "dependabot",
                    "lockfiles", "docs", "editorconfig",
                    "skill-install"):
            self.assertFalse(decisions[gid])
        self.assertTrue(decisions["hooks-wiring"])

    def test_full_template_enables_everything(self):
        # legacy-warn is stealth-only by design: full keeps
        # health/format strict, so it enables everything else.
        decisions = zh._template_decisions("full")
        self.assertFalse(decisions.pop("legacy-warn"))
        self.assertTrue(all(decisions.values()))

    def test_legacy_decisions_match_pre_24_install(self):
        decisions = zh._legacy_decisions()
        self.assertFalse(decisions["ci-workflows"])
        self.assertTrue(decisions["codeowners"])
        self.assertTrue(decisions["skill-install"])
        # Post-2.4.0 group: legacy adopt must not gain it unagreed.
        self.assertFalse(decisions["python-types"])
        self.assertFalse(decisions["package-profile"])

    def test_semi_editorconfig_pack_machinery_stays_local(self):
        entry = zh._adopt_entry(None, "Directory.Build.props",
                                group="editorconfig")
        self.assertEqual(zh._entry_placement(entry, "semi-smelly"),
                         "local")
        contract = zh._adopt_entry(None, ".editorconfig",
                                   group="editorconfig")
        self.assertEqual(zh._entry_placement(contract, "semi-smelly"),
                         "committed")


class PreferenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.target = pathlib.Path(self.tmp)

    def test_record_preserves_other_zh_json_keys(self):
        (self.target / "zh.json").write_text(
            json.dumps({"languages": ["ar"]}), encoding="utf-8")
        selection = zh._selection("stealth", "non-smelly",
                                  zh._template_decisions("stealth"),
                                  "flags", decided_in="2.4.0")
        self.assertEqual(zh._record_adopt_prefs(self.target, selection), "")
        config = json.loads(
            (self.target / "zh.json").read_text(encoding="utf-8"))
        self.assertEqual(config["languages"], ["ar"])
        self.assertEqual(config["adopt"]["template"], "stealth")
        self.assertEqual(config["adopt"]["smell"], "non-smelly")
        self.assertEqual(config["adopt"]["decided_in"], "2.4.0")
        self.assertFalse(config["adopt"]["features"]["lockfiles"])

    def test_record_refuses_unparseable_zh_json(self):
        (self.target / "zh.json").write_text("{broken", encoding="utf-8")
        selection = zh._selection("full", "smelly",
                                  zh._template_decisions("full"), "flags")
        self.assertIn("does not parse",
                      zh._record_adopt_prefs(self.target, selection))

    def test_pending_groups_are_undecided_ones(self):
        prefs = {"features": {"gitignore": True}}
        pending = {g["id"] for g in zh._pending_groups(prefs)}
        self.assertNotIn("gitignore", pending)
        self.assertIn("editorconfig", pending)
        self.assertEqual(zh._pending_groups(None), [])

    def test_shape_error_rejects_bad_adopt_prefs(self):
        self.assertIn("adopt.smell", zh._zh_config_shape_error(
            {"adopt": {"smell": "funky"}}))
        self.assertIn("adopt.features", zh._zh_config_shape_error(
            {"adopt": {"features": {"gitignore": "yes"}}}))
        self.assertEqual(zh._zh_config_shape_error(
            {"adopt": {"template": "stealth", "smell": "non-smelly",
                       "features": {"gitignore": True}}}), "")


class ResolveSelectionTests(unittest.TestCase):
    def setUp(self):
        self.target = pathlib.Path(tempfile.mkdtemp())

    def test_flags_are_the_agent_path(self):
        selection = zh._resolve_adopt_selection(
            _args(template="stealth", smell="non-smelly"), self.target)
        self.assertEqual(selection["template"], "stealth")
        self.assertEqual(selection["smell"], "non-smelly")
        self.assertFalse(selection["decisions"]["lockfiles"])

    def test_smell_only_defaults_template_by_smell(self):
        selection = zh._resolve_adopt_selection(
            _args(smell="non-smelly"), self.target)
        self.assertEqual(selection["template"], "stealth")

    def test_recorded_preferences_win_without_flags(self):
        zh._record_adopt_prefs(self.target, zh._selection(
            "minimal", "semi-smelly", zh._template_decisions("minimal"),
            "flags", decided_in="2.4.0"))
        selection = zh._resolve_adopt_selection(_args(), self.target)
        self.assertEqual(selection["source"], "recorded")
        self.assertEqual(selection["smell"], "semi-smelly")
        self.assertEqual(selection["decided_in"], "2.4.0")
        self.assertFalse(selection["decisions"]["skill-install"])

    def test_pending_group_defaults_off_from_recorded(self):
        (self.target / "zh.json").write_text(json.dumps({"adopt": {
            "template": "full", "smell": "smelly", "decided_in": "2.3.0",
            "features": {"gitignore": True}}}), encoding="utf-8")
        selection = zh._resolve_adopt_selection(_args(), self.target)
        self.assertTrue(selection["decisions"]["gitignore"])
        self.assertFalse(selection["decisions"]["editorconfig"])

    def test_noninteractive_first_adopt_is_safe_default(self):
        with mock.patch.object(sys.stdin, "isatty", return_value=False):
            selection = zh._resolve_adopt_selection(_args(), self.target)
        self.assertEqual(selection["template"], "stealth")
        self.assertEqual(selection["smell"], "non-smelly")
        self.assertEqual(selection["source"], "safe-default")

    def test_plan_first_adopt_is_safe_default(self):
        selection = zh._resolve_adopt_selection(
            _args(plan=True), self.target)
        self.assertEqual(selection["template"], "stealth")
        self.assertEqual(selection["smell"], "non-smelly")


class LocalizeGitEntriesTests(unittest.TestCase):
    def _entries(self):
        return [
            zh._adopt_entry(None, ".gitignore", group="gitignore",
                            content=b"# header\nbin/\nobj/\n"),
            zh._adopt_entry(None, ".gitattributes", group="gitignore",
                            content=b"* text=auto eol=lf\n"),
            zh._adopt_entry(None, "scripts/zh.sh", group="hooks-wiring",
                            content=b"#!/usr/bin/env bash\n"),
        ]

    def test_smelly_keeps_git_files(self):
        selection = zh._selection("full", "smelly",
                                  zh._template_decisions("full"), "flags")
        entries, exclude, attributes, notes = zh._localize_git_entries(
            self._entries(), selection)
        self.assertEqual(len(entries), 3)
        self.assertEqual(exclude, [])
        self.assertEqual(attributes, [])
        self.assertEqual(notes, [])

    def test_non_smelly_moves_patterns_to_exclude(self):
        selection = zh._selection("stealth", "non-smelly",
                                  zh._template_decisions("stealth"),
                                  "flags")
        entries, exclude, attributes, _notes = zh._localize_git_entries(
            self._entries(), selection)
        self.assertEqual([e["dst"] for e in entries], ["scripts/zh.sh"])
        self.assertEqual(exclude, ["bin/", "obj/"])
        self.assertEqual(attributes, ["* text=auto eol=lf"])


class CheckboxTests(unittest.TestCase):
    def _state(self, page_size=4):
        return zh._checkbox_new(zh._template_decisions("full"), "full",
                                "smelly", page_size=page_size)

    def test_render_shows_cursor_marks_and_window(self):
        lines = zh._checkbox_render(self._state())
        text = "\n".join(lines)
        self.assertIn("> [x] gitignore", text)
        self.assertIn("showing 1-4 of 21", text)
        self.assertIn("template: full", text)
        self.assertIn("smell: smelly", text)

    def test_navigation_clamps_and_paginates(self):
        state = self._state()
        zh._checkbox_key(state, "up")
        self.assertEqual(state["cursor"], 0)
        for _ in range(5):
            zh._checkbox_key(state, "down")
        self.assertEqual(state["cursor"], 5)
        self.assertEqual(zh._checkbox_window(state), (4, 8))
        zh._checkbox_key(state, "pgdn")
        self.assertEqual(state["cursor"], 9)
        zh._checkbox_key(state, "pgdn")
        self.assertEqual(state["cursor"], 13)
        zh._checkbox_key(state, "pgup")
        self.assertEqual(state["cursor"], 9)

    def test_space_toggles_and_clears_pending(self):
        state = zh._checkbox_new({}, "legacy", "smelly",
                                 pending=["gitignore"])
        self.assertIn("[new in 2.4.0]",
                      "\n".join(zh._checkbox_render(state)))
        zh._checkbox_key(state, "space")
        self.assertTrue(state["decisions"]["gitignore"])
        self.assertEqual(state["pending"], set())

    def test_template_and_smell_cycle(self):
        state = self._state()
        zh._checkbox_key(state, "t")
        self.assertEqual(state["template"], "stealth")
        self.assertFalse(state["decisions"]["lockfiles"])
        zh._checkbox_key(state, "s")
        self.assertEqual(state["smell"], "semi-smelly")
        zh._checkbox_key(state, "s")
        self.assertEqual(state["smell"], "non-smelly")
        zh._checkbox_key(state, "s")
        self.assertEqual(state["smell"], "smelly")

    def test_confirm_and_cancel(self):
        state = self._state()
        self.assertEqual(zh._checkbox_key(state, "enter"), "confirm")
        self.assertEqual(zh._checkbox_key(state, "q"), "cancel")
        self.assertEqual(zh._checkbox_key(state, "esc"), "cancel")
        self.assertIsNone(zh._checkbox_key(state, "x"))


class AdoptIntegrationTests(unittest.TestCase):
    def _adopt(self, args):
        tmp = tempfile.mkdtemp()
        source = _fake_pack_source(pathlib.Path(tmp) / "packs")
        target = pathlib.Path(tmp) / "repo"
        (target / ".git" / "info").mkdir(parents=True)
        old_cwd = os.getcwd()
        os.chdir(target)
        self.addCleanup(os.chdir, old_cwd)
        with mock.patch.object(zh, "pack_source", return_value=source), \
             mock.patch.object(zh, "_zh_version", return_value="2.4.0"):
            rc = zh.adopt(args)
        self.assertEqual(rc, 0)
        return target

    def test_stealth_non_smelly_writes_nothing_visible(self):
        target = self._adopt(_args(template="stealth",
                                   smell="non-smelly"))
        self.assertFalse((target / ".gitignore").exists())
        self.assertFalse((target / ".github").exists())
        self.assertFalse((target / "requirements-tools.txt").exists())
        exclude = (target / ".git" / "info" / "exclude").read_text(
            encoding="utf-8")
        self.assertIn("zh.json", exclude)
        self.assertFalse((target / ".claude").exists())
        self.assertFalse((target / ".editorconfig").exists())
        self.assertFalse((target / "Directory.Build.props").exists())
        self.assertFalse((target / "AGENTS.md").exists())
        self.assertIn(".slopthreshold/", exclude)
        self.assertIn("docs/STYLE_GUIDE.md", exclude)
        prefs, error = zh._read_adopt_prefs(target)
        self.assertEqual(error, "")
        self.assertEqual(prefs["smell"], "non-smelly")
        self.assertEqual(prefs["decided_in"], "2.4.0")

    def test_semi_smelly_excludes_machinery_keeps_contract(self):
        target = self._adopt(_args(template="minimal",
                                   smell="semi-smelly"))
        exclude = (target / ".git" / "info" / "exclude").read_text(
            encoding="utf-8")
        self.assertIn("Directory.Build.props", exclude)
        self.assertNotIn("scripts/zh.sh", exclude)
        for banned in ("tools", "scripts", ".claude", ".codex",
                       ".githooks", "CLAUDE.md", "AGENTS.md"):
            self.assertFalse((target / banned).exists(), banned)
        self.assertNotIn("\n.editorconfig\n", exclude)
        self.assertNotIn("docs/STYLE_GUIDE.md", exclude)
        self.assertNotIn("\nzh.json\n", exclude)
        self.assertNotIn(".slopthreshold/profiles", exclude)
        self.assertNotIn("type-exemptions", exclude)
        self.assertNotIn("\n.slopthreshold/\n", exclude)
        self.assertIn(".slopthreshold/baseline.json", exclude)
        self.assertTrue((target / ".editorconfig").is_file())
        self.assertTrue((target / "docs" / "STYLE_GUIDE.md").is_file())

    def test_full_smelly_installs_ci_workflow(self):
        target = self._adopt(_args(template="full", smell="smelly"))
        self.assertTrue(
            (target / ".github" / "workflows" / "quality.yml").is_file())
        self.assertTrue((target / "requirements-tools.txt").is_file())

    def test_full_semi_ci_pip_installs_zh_no_vendored_tools(self):
        target = self._adopt(_args(template="full",
                                   smell="semi-smelly"))
        workflow = (target / ".github" / "workflows"
                    / "quality.yml").read_text(encoding="utf-8")
        self.assertIn("pip install slopthreshold", workflow)
        self.assertIn("zh tags", workflow)
        self.assertNotIn("tools/", workflow)
        self.assertNotIn("pr-comment:", workflow)
        for banned in ("tools", "scripts", ".claude", ".codex",
                       ".githooks", ".agents", "CLAUDE.md",
                       "AGENTS.md", "skills-lock.json"):
            self.assertFalse((target / banned).exists(), banned)

    def test_plan_writes_nothing(self):
        target = self._adopt(_args(template="stealth",
                                   smell="non-smelly", plan=True))
        self.assertFalse((target / "zh.json").exists())
        self.assertFalse((target / ".editorconfig").exists())

    def test_skip_group_turns_groups_off(self):
        selection = zh._selection(
            "full", "smelly", zh._template_decisions("full"), "flags")
        args = _args(skip_group=["editorconfig,skill-install"])
        self.assertEqual(zh._apply_skip_groups(selection, args), "")
        self.assertFalse(selection["decisions"]["editorconfig"])
        self.assertFalse(selection["decisions"]["skill-install"])
        bad = _args(skip_group=["nope"])
        self.assertIn("unknown", zh._apply_skip_groups(selection, bad))

    def test_non_smelly_guard_refuses_build_and_tracked(self):
        target = self._adopt(_args(template="full",
                                   smell="non-smelly"))
        for name in (".editorconfig", "Directory.Build.props",
                     "global.json", "nuget.config"):
            self.assertFalse((target / name).exists(), name)


class DoctorRowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        old_cwd = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(os.chdir, old_cwd)
        self.root = pathlib.Path(self.tmp)

    def _write_prefs(self, template, smell, decisions):
        zh._record_adopt_prefs(self.root, zh._selection(
            template, smell, decisions, "flags", decided_in="2.4.0"))

    def test_preferences_row_without_prefs(self):
        row = zh._doctor_preferences_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("no adoption preferences", row["detail"])

    def test_preferences_row_nags_on_pending(self):
        (self.root / "zh.json").write_text(json.dumps({"adopt": {
            "template": "full", "smell": "smelly", "decided_in": "2.3.0",
            "features": {"gitignore": True}}}), encoding="utf-8")
        row = zh._doctor_preferences_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("pending feature decisions", row["detail"])
        self.assertIn("editorconfig (new in 2.4.0)", row["detail"])

    def test_preferences_row_passes_when_decided(self):
        self._write_prefs("stealth", "non-smelly",
                          zh._template_decisions("stealth"))
        row = zh._doctor_preferences_row()
        self.assertEqual(row["status"], "pass")
        self.assertIn("non-smelly", row["detail"])

    def test_contract_row_skips_when_not_semi(self):
        self._write_prefs("full", "smelly", zh._template_decisions("full"))
        row = zh._doctor_contract_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("not a semi-smelly", row["detail"])

    def test_contract_row_warns_on_missing_contract(self):
        self._write_prefs("minimal", "semi-smelly",
                          zh._template_decisions("minimal"))
        row = zh._doctor_contract_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("contract incomplete", row["detail"])

    def test_contract_row_passes_with_contract_present(self):
        self._write_prefs("minimal", "semi-smelly",
                          zh._template_decisions("minimal"))
        contract = ["docs/STYLE_GUIDE.md", ".editorconfig",
                    zh.LICENSES_REL, zh.API_DIFF_REL, zh.DEADCODE_REL,
                    zh.PACKAGING_REL, zh.COMPLEXITY_REL,
                    zh.MUTATION_REL, zh.FLAKY_REL]
        for rel in contract:
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("{}\n", encoding="utf-8")
        with mock.patch.object(zh, "_tracked_paths",
                               return_value=set(contract)):
            row = zh._doctor_contract_row()
        self.assertEqual(row["status"], "pass")


if __name__ == "__main__":
    unittest.main()
