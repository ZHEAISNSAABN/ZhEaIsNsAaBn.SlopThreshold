"""Store bundle manifest stays in sync with VERSION.

The skill-store catalog lists .claude-plugin/plugin.json's version;
VERSION drives the PyPI packages. They must never drift: a release
bump updates both, and this test fails the PR that forgets either.
"""

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PluginManifestTests(unittest.TestCase):
    def test_plugin_version_matches_version_file(self):
        manifest = json.loads(
            (ROOT / ".claude-plugin" / "plugin.json").read_text(
                encoding="utf-8"
            )
        )
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(manifest["version"], version)

    def test_plugin_name_matches_core_skill_folder(self):
        manifest = json.loads(
            (ROOT / ".claude-plugin" / "plugin.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(manifest["name"], "slopthreshold-review")
        skill = ROOT / "skills" / manifest["name"] / "SKILL.md"
        self.assertTrue(skill.is_file())

    def test_plugin_required_fields_present(self):
        manifest = json.loads(
            (ROOT / ".claude-plugin" / "plugin.json").read_text(
                encoding="utf-8"
            )
        )
        for field in (
            "name",
            "version",
            "description",
            "author",
            "homepage",
            "repository",
            "license",
        ):
            self.assertTrue(manifest.get(field), field)


if __name__ == "__main__":
    unittest.main()
