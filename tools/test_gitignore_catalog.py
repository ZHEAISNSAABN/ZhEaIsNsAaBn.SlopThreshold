"""Coverage for the catalog-driven zh adopt .gitignore merge.

Unittest style: the CI tool unit-test step runs unittest without pytest.
The merge contract under test: adopter lines are never edited,
reordered or deleted; adoption appends only uncovered patterns inside
marker blocks, skips negation conflicts, and is idempotent.
"""

import importlib.util
import json
import pathlib
import shutil
import subprocess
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


def _incoming(profile="dotnet-angular-monorepo", neutral=False):
    catalog = zh._load_gitignore_catalog()
    return zh._render_gitignore_incoming(catalog, profile, neutral).encode()


class CatalogShapeTests(unittest.TestCase):
    def test_catalog_loads_with_profiles_and_categories(self):
        catalog = zh._load_gitignore_catalog()
        self.assertIsNotNone(catalog)
        category_ids = {c["id"] for c in catalog["categories"]}
        for profile, spec in catalog["repo_profiles"].items():
            for category_id in spec["apply_sections"]:
                self.assertIn(category_id, category_ids,
                              f"{profile} references unknown {category_id}")

    def test_no_guarded_pattern_is_adopted(self):
        catalog = zh._load_gitignore_catalog()
        guarded = set(catalog["do_not_ignore"])
        for category in catalog["categories"]:
            for entry in category["adopt_patterns"]:
                self.assertNotIn(entry["pattern"], guarded)

    def test_auto_categories_have_patterns_and_provenance(self):
        catalog = zh._load_gitignore_catalog()
        for category in catalog["categories"]:
            if category["adoption_mode"] not in zh._AUTO_MODES:
                continue
            self.assertTrue(category["adopt_patterns"], category["id"])
            block = category["comment_block_to_write"]
            self.assertTrue(block[0].startswith(zh.GITIGNORE_BLOCK_BEGIN))
            self.assertTrue(any("Provenance" in ln for ln in block))


class ProfileDetectionTests(unittest.TestCase):
    def _profile(self, files):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for rel in files:
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("x\n", encoding="utf-8")
            return zh._gitignore_profile(root, zh._load_gitignore_catalog())

    def test_dotnet_backend(self):
        self.assertEqual(self._profile(["src/App/App.csproj"]),
                         "dotnet-backend")

    def test_dotnet_angular_monorepo(self):
        self.assertEqual(
            self._profile(["src/App/App.csproj",
                           "Front/Web/angular.json",
                           "Front/Web/package.json"]),
            "dotnet-angular-monorepo")

    def test_angular_frontend(self):
        self.assertEqual(self._profile(["angular.json", "package.json"]),
                         "angular-frontend")

    def test_python_tooling(self):
        self.assertEqual(self._profile(["pyproject.toml"]), "python-tooling")

    def test_any_repo_fallback(self):
        self.assertEqual(self._profile(["README.md"]), "any-repo")

    def test_skip_dirs_do_not_trigger_markers(self):
        self.assertEqual(
            self._profile(["node_modules/pkg/package.json"]), "any-repo")


class MergeTests(unittest.TestCase):
    def test_append_only_preserves_adopter_bytes(self):
        existing = b"# mine\ncustom/\n"
        merged, _notes = zh._merge_gitignore(existing, _incoming())
        self.assertTrue(merged.startswith(existing))
        self.assertIn(b"dist/", merged)

    def test_missing_final_newline_gets_one_newline(self):
        existing = b"custom/"
        merged, _notes = zh._merge_gitignore(existing, _incoming())
        self.assertTrue(merged.startswith(b"custom/\n# >>> zh adopt"))

    def test_existing_unanchored_dist_covers_adopt(self):
        existing = b"dist/\n"
        merged, notes = zh._merge_gitignore(existing, _incoming())
        self.assertEqual(merged.count(b"\ndist/\n"), 0)
        self.assertTrue(any("frontend-build-output" in n and "covered" in n
                            for n in notes))

    def test_root_anchored_dist_does_not_cover_monorepo(self):
        existing = b"/dist\n"
        merged, _notes = zh._merge_gitignore(existing, _incoming())
        self.assertIn(b"\ndist/\n", merged)

    def test_negation_conflict_skips_pattern(self):
        existing = b"!dist/keep.txt\n"
        merged, notes = zh._merge_gitignore(existing, _incoming())
        self.assertNotIn(b"\ndist/\n", merged)
        self.assertTrue(any("skipped dist/" in n for n in notes))

    def test_env_example_negation_is_not_a_conflict(self):
        existing = b""
        merged, _notes = zh._merge_gitignore(existing, _incoming())
        self.assertIn(b".env.*", merged)
        self.assertIn(b"!.env.example", merged)

    def test_merge_is_idempotent(self):
        existing = b"# mine\ncustom/\n"
        once, _ = zh._merge_gitignore(existing, _incoming())
        twice, _ = zh._merge_gitignore(once, _incoming())
        self.assertEqual(twice, once)

    def test_readopt_shrinks_block_when_adopter_covers(self):
        once, _ = zh._merge_gitignore(b"", _incoming())
        self.assertIn(b"\nbin/\n", once)
        edited = b"bin/\n" + once
        twice, _ = zh._merge_gitignore(edited, _incoming())
        self.assertEqual(twice.count(b"\nbin/\n"), 0)
        self.assertTrue(twice.startswith(b"bin/\n"))

    def test_legacy_incoming_keeps_append_behavior(self):
        merged, notes = zh._merge_gitignore(
            b"bin/\n", zh.GITATTRIBUTES_BASELINE.encode())
        self.assertIn(b"* text=auto eol=lf", merged)
        self.assertTrue(any("appended" in n for n in notes))

    def test_neutral_render_omits_tooling_block(self):
        incoming = _incoming(neutral=True)
        self.assertNotIn(b"slopthreshold-tooling", incoming)
        self.assertIn(b"slopthreshold-tooling", _incoming(neutral=False))


class PlanAndReportTests(unittest.TestCase):
    def test_plan_renders_detected_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "App.csproj").write_text("<Project/>\n", encoding="utf-8")
            entries, notes = [], []
            zh._plan_git_files(entries, target=root, notes=notes)
            gitignore = [e for e in entries if e["dst"] == ".gitignore"][0]
            content = zh._entry_bytes(gitignore).decode()
            self.assertIn("# zh-gitignore-profile: dotnet-backend", content)
            self.assertTrue(any("profile dotnet-backend" in n for n in notes))

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_tracked_ignore_commands_report_only(self):
        git_bin = shutil.which("git")
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            subprocess.run([git_bin, "init", "-q"], cwd=root, check=True)
            (root / ".gitignore").write_text(".idea/\n", encoding="utf-8")
            idea = root / ".idea"
            idea.mkdir()
            (idea / "x.txt").write_text("x\n", encoding="utf-8")
            subprocess.run([git_bin, "add", "-f", ".idea/x.txt", ".gitignore"],
                           cwd=root, check=True)
            commands = zh._tracked_ignore_commands(root)
            self.assertIn("git rm --cached -- .idea/x.txt", commands)
            listed = subprocess.run([git_bin, "ls-files"], cwd=root,
                                    capture_output=True, text=True)
            self.assertIn(".idea/x.txt", listed.stdout)

    @unittest.skipIf(sys.platform.startswith("win"), "POSIX modes only")
    def test_copied_shell_scripts_land_executable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            entry = zh._adopt_entry(None, "scripts/zh.sh",
                                    content=b"#!/usr/bin/env bash\n")
            zh._apply_entry(entry, "new", None, root, False)
            mode = (root / "scripts" / "zh.sh").stat().st_mode
            self.assertTrue(mode & 0o111)

    def test_git_exclude_append_is_deduped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / ".git" / "info").mkdir(parents=True)
            first = zh._write_git_exclude(root, [".venv-tools/"])
            second = zh._write_git_exclude(root, [".venv-tools/"])
            self.assertEqual(len(first), 1)
            self.assertEqual(second, [])


if __name__ == "__main__":
    unittest.main()
