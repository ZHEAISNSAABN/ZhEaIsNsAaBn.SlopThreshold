"""Security Tier 2: CODEOWNERS-in-adopt (ST-CI-06) + Dependabot cooldown."""
import pathlib
import tempfile
import unittest
from unittest import mock

import zh


class CodeownersTests(unittest.TestCase):
    def test_block_covers_workflows_and_wiring(self):
        block = zh._codeowners_block("octo")
        self.assertIn("/.github/workflows/ @octo", block)
        self.assertIn("/.githooks/ @octo", block)
        self.assertIn("/requirements-tools.txt @octo", block)

    def test_merge_preserves_adopter_lines(self):
        existing = b"* @team\n/docs/ @writers\n"
        incoming = ("\n".join(zh._codeowners_block("octo")) + "\n").encode()
        merged, _notes = zh._merge_codeowners(existing, incoming)
        text = merged.decode()
        self.assertTrue(text.startswith("* @team\n/docs/ @writers\n"))
        self.assertIn("/.github/workflows/ @octo", text)

    def test_merge_skips_adopter_covered_paths(self):
        existing = b"/.github/workflows/ @maintainers\n"
        incoming = ("\n".join(zh._codeowners_block("octo")) + "\n").encode()
        merged, notes = zh._merge_codeowners(existing, incoming)
        text = merged.decode()
        self.assertEqual(text.count("/.github/workflows/"), 1)
        self.assertTrue(any("already covers" in n for n in notes))

    def test_merge_idempotent(self):
        incoming = ("\n".join(zh._codeowners_block("octo")) + "\n").encode()
        once, _ = zh._merge_codeowners(b"* @team\n", incoming)
        twice, _ = zh._merge_codeowners(once, incoming)
        self.assertEqual(once, twice)

    def test_owner_from_remote(self):
        with mock.patch.object(
                zh, "run",
                return_value=(0, "git@github.com:ZHEAISNSAABN/repo.git\n")):
            self.assertEqual(zh._git_remote_owner(pathlib.Path()),
                             "ZHEAISNSAABN")
        with mock.patch.object(
                zh, "run",
                return_value=(0, "https://github.com/octo/repo.git\n")):
            self.assertEqual(zh._git_remote_owner(pathlib.Path()), "octo")
        with mock.patch.object(zh, "run", return_value=(1, "")):
            self.assertIsNone(zh._git_remote_owner(pathlib.Path()))


class DependabotTests(unittest.TestCase):
    def test_ecosystems_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "App.csproj").write_text("<Project/>\n", encoding="utf-8")
            (root / "package.json").write_text("{}\n", encoding="utf-8")
            self.assertEqual(zh._dependabot_ecosystems(root),
                             ["github-actions", "nuget", "npm"])

    def test_content_has_cooldown(self):
        text = zh._dependabot_content(["github-actions", "nuget"]).decode()
        self.assertEqual(text.count("cooldown:"), 2)
        self.assertIn("default-days: 5", text)

    def test_existing_yaml_never_rewritten(self):
        existing = b"version: 2\nupdates: []\n"
        merged, notes = zh._merge_dependabot(existing, b"incoming")
        self.assertEqual(merged, existing)
        self.assertTrue(any("cooldown" in n for n in notes))

    def test_existing_cooldown_recognized(self):
        existing = b"version: 2\nupdates:\n  - cooldown:\n      default-days: 7\n"
        merged, notes = zh._merge_dependabot(existing, b"incoming")
        self.assertEqual(merged, existing)
        self.assertTrue(any("already configured" in n for n in notes))


class PlanTests(unittest.TestCase):
    def test_plan_writes_both_files_with_owner(self):
        entries, notes = [], []
        with mock.patch.object(zh, "_git_remote_owner", return_value="octo"):
            zh._plan_security_files(entries, target=pathlib.Path(),
                                    notes=notes)
        dsts = [e["dst"] for e in entries]
        self.assertIn(".github/CODEOWNERS", dsts)
        self.assertIn(".github/dependabot.yml", dsts)

    def test_plan_without_owner_notes_skip(self):
        entries, notes = [], []
        with mock.patch.object(zh, "_git_remote_owner", return_value=None):
            zh._plan_security_files(entries, target=pathlib.Path(),
                                    notes=notes)
        dsts = [e["dst"] for e in entries]
        self.assertNotIn(".github/CODEOWNERS", dsts)
        self.assertIn(".github/dependabot.yml", dsts)
        self.assertTrue(any("ST-CI-06" in n for n in notes))
        # The manual note must name every path the block would
        # cover, not only workflows, and the enforcement caveat.
        note = next(n for n in notes if "codeowners" in n)
        for path in zh.CODEOWNERS_PATHS:
            self.assertIn(path, note)
        self.assertIn("branch protection", note)

    def test_block_note_requests_not_enforces(self):
        text = "\n".join(zh._codeowners_block("octo"))
        self.assertIn("branch protection", text)
        self.assertIn("only requests", text)

    def test_merger_routing(self):
        self.assertIs(zh._merger_for(".github/CODEOWNERS"),
                      zh._merge_codeowners)
        self.assertIs(zh._merger_for(".github/dependabot.yml"),
                      zh._merge_dependabot)


if __name__ == "__main__":
    unittest.main()
