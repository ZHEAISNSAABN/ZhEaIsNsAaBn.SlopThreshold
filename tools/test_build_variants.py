"""Coverage for skill/slopthreshold_review/build_variants.py and the PyPI
package assemblers, using fake source trees in temp dirs. Unittest style."""

import contextlib
import importlib.util
import io
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = pathlib.Path(__file__).resolve().parent
ROOT = TOOLS.parent


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


bv = load_module("build_variants", ROOT / "skill" / "slopthreshold_review" / "build_variants.py")

GUIDE = """# Guide

## 0. Libraries \u2014 must use house packages

- **ST-LIB-01 [REQUIRED]** use `ZhEaIsNsAaBn.LayerResponse` and --zh-* tokens

## 1. Naming

- **ST-NAM-01 [DEFAULT]** names (ST-LIB-01)
"""

SKILL = """# Review

Load [the guide](references/style-guide.md) and [dotnet](references/dotnet.md).
External: [site](https://example.com) and [anchor](#top).
Local: [connector](/home/user/docs/CONNECTOR.md).

<!-- muse-only -->
Muse only line.
<!-- /muse-only -->
<!-- standard-only -->
Standard only line.
<!-- /standard-only -->
""" + bv._SONAR_MODE_BLOCK + bv._HOUSE_MODE_BLOCK


class BuildVariantsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.here = pathlib.Path(self.tmp) / "skill"
        (self.here / "references").mkdir(parents=True)
        (self.here / "modules").mkdir()
        (self.here / "references" / "style-guide.md").write_text(GUIDE, encoding="utf-8")
        (self.here / "SKILL.source.md").write_text(SKILL, encoding="utf-8")
        for ref in bv.CORE_REFERENCES:
            (self.here / "references" / ref).write_text(f"# {ref}\n", encoding="utf-8")
        (self.here / "modules" / "sonar.md").write_text("# sonar\n", encoding="utf-8")
        (self.here / "modules" / "house-libraries.md").write_text("# house\n", encoding="utf-8")
        self._patch = mock.patch.multiple(bv, HERE=self.here, DIST=self.here / "dist")
        self._patch.start()

    def tearDown(self):
        self._patch.stop()

    def test_build_all_variants(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(bv.build(), 0)
        dist = self.here / "dist"
        core = dist / "core" / "slopthreshold_review"
        self.assertTrue((core / "skill.yaml").is_file())
        self.assertFalse((core / "modules").exists())
        guide = (core / "references" / "style-guide.md").read_text(encoding="utf-8")
        self.assertNotIn("ZhEaIsNsAaBn", guide)
        self.assertIn("ST-LIB-01", guide)
        skill = (core / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("Muse only line.", skill)
        self.assertNotIn("Standard only line.", skill)
        self.assertNotIn("SonarQube mode", skill)
        self.assertIn("connector", skill)
        self.assertNotIn("/home/user", skill)
        zh = dist / "zheaisnsaabn" / "slopthreshold_review_zheaisnsaabn"
        self.assertTrue((zh / "modules" / "house-libraries.md").is_file())
        std = dist / "standard" / "slopthreshold-review"
        body = (std / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(body.startswith("---\nname: slopthreshold-review"))
        self.assertIn("Standard only line.", body)
        self.assertNotIn("Muse only line.", body)
        self.assertIn("All variants built", buf.getvalue())

    def test_muse_editions_name_their_own_folder(self):
        (self.here / "SKILL.source.md").write_text(
            SKILL + "\n<!-- muse-only -->\nRefs: `~/workspace/custom-skills/slopthreshold_review/references/`\n<!-- /muse-only -->\n",
            encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(bv.build(), 0)
        dist = self.here / "dist"
        core = (dist / "core" / "slopthreshold_review" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("custom-skills/slopthreshold_review/references/", core)
        zh = (dist / "zheaisnsaabn" / "slopthreshold_review_zheaisnsaabn" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("custom-skills/slopthreshold_review_zheaisnsaabn/references/", zh)
        self.assertNotIn("custom-skills/slopthreshold_review/references/", zh)

    def test_house_token_leak_fails(self):
        (self.here / "references" / "dotnet.md").write_text("uses ZhEaIsNsAaBn.Sql\n", encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(bv.build(), 1)
        self.assertIn("house token", buf.getvalue())

    def test_missing_link_fails(self):
        (self.here / "SKILL.source.md").write_text(SKILL + "\n[missing](references/nope.md)\n", encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(bv.build(), 1)
        self.assertIn("links missing file", buf.getvalue())

    def test_undefined_rule_reference_fails(self):
        (self.here / "references" / "style-guide.md").write_text(
            GUIDE.replace("(ST-LIB-01)", "(ST-XXX-99)"), encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(bv.build(), 1)
        self.assertIn("undefined rule", buf.getvalue())

    def test_strip_blocks_and_yaml(self):
        md = "a\n<!-- muse-only -->\nx\n<!-- /muse-only -->\nb\n"
        self.assertNotIn("x", bv.strip_blocks(md, "standard"))
        self.assertIn("x", bv.strip_blocks(md, "muse"))
        self.assertEqual(bv.skill_yaml("n", "d"), "name: n\ndescription: >-\n  d\n")

    def test_identity_yaml_round_trip(self):
        description = "Review diffs or pull requests: applies a tiered guide"
        failures = []
        bv._check_identity_yaml("t", bv.skill_yaml("n", description), "n", description, failures)
        self.assertEqual(failures, [])
        parsed = bv._parse_identity_yaml(bv.skill_yaml("n", description))
        self.assertEqual(parsed, {"name": "n", "description": description})

    def test_identity_yaml_rejects_plain_colon_scalar(self):
        failures = []
        bv._check_identity_yaml("t", "name: n\ndescription: has: colon\n", "n", "has: colon", failures)
        self.assertTrue(any("plain YAML scalar" in f for f in failures))

    def test_standard_frontmatter_is_block_scalar(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(bv.build(), 0)
        body = (self.here / "dist" / "standard" / "slopthreshold-review-zheaisnsaabn" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("description: >-\n  SlopThreshold Review (ZhEaIsNsAaBn Libraries):", body)
        self.assertIn("against the ZhEaIsNsAaBn Generalized Style Guide", body)

    def test_validate_standard_identity(self):
        failures = []
        bv._validate_standard_identity("Bad Name!", "x" * 2000, failures)
        self.assertEqual(len(failures), 2)


class BuildPackageTests(unittest.TestCase):
    def test_assemble_slopthreshold(self):
        bp = load_module("build_package", ROOT / "pypi" / "build_package.py")
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "VERSION").write_text("9.9.9\n", encoding="utf-8")
            (root / "tools").mkdir()
            for tool in ["zh.py", "validate_guide_tags.py", "check_package_health.py",
                         "check_sonar_drift.py", "mine_sonar_metrics.py",
                         "check_characters.py", "check_ci_config.py",
                         "check_git_hygiene.py",
                         "codeql_report.py", "http_util.py", "safe_paths.py"]:
                (root / "tools" / tool).write_text("# tool\n", encoding="utf-8")
            (root / "tools" / "gitignore_catalog.json").write_text(
                '{"schema": "slopthreshold.gitignore-adoption-catalog/1"}\n',
                encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs" / "style-guide.md").write_text("# guide\n", encoding="utf-8")
            for pack in ["editorconfig-pack", "frontend-lint-pack", "three-layer-wiring", "project-guide-starters", "ai-hooks-pack"]:
                (root / "packs" / pack).mkdir(parents=True)
                (root / "packs" / pack / "file.txt").write_text("x\n", encoding="utf-8")
                (root / "packs" / pack / "test_skip.py").write_text("x\n", encoding="utf-8")
            profile = root / "profiles" / "zheaisnsaabn"
            profile.mkdir(parents=True)
            (profile / "profile.json").write_text("{}\n", encoding="utf-8")
            (profile / "usage.md").write_text("# usage\n", encoding="utf-8")
            pkg = root / "pypi" / "src" / "slopthreshold"
            with mock.patch.object(bp, "ROOT", root), mock.patch.object(bp, "PKG", pkg), \
                 mock.patch.dict(os.environ, {}, clear=True):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    self.assertEqual(bp.main(), 0)
            self.assertIn('__version__ = "9.9.9"', (pkg / "__init__.py").read_text(encoding="utf-8"))
            self.assertTrue((pkg / "zh.py").is_file())
            self.assertTrue((pkg / "gitignore_catalog.json").is_file())
            self.assertTrue((pkg / "tools" / "validate_guide_tags.py").is_file())
            self.assertTrue((pkg / "guide" / "STYLE_GUIDE.md").is_file())
            self.assertTrue((pkg / "packs" / "editorconfig-pack" / "file.txt").is_file())
            self.assertTrue((pkg / "packs" / "ai-hooks-pack" / "file.txt").is_file())
            self.assertTrue((pkg / "profiles" / "zheaisnsaabn" / "profile.json").is_file())
            self.assertTrue((pkg / "profiles" / "zheaisnsaabn" / "usage.md").is_file())
            self.assertFalse((pkg / "packs" / "editorconfig-pack" / "test_skip.py").exists())

    def test_meta_package_init(self):
        init = load_module("zheaisnsaabn_meta", ROOT / "pypi-prefix" / "src" / "zheaisnsaabn" / "__init__.py")
        self.assertEqual(init.PACKAGES, ["slopthreshold"])
        self.assertTrue(init.__version__)


if __name__ == "__main__":
    unittest.main()
