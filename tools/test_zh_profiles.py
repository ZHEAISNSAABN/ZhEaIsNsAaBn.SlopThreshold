"""Package profiles: lookup, copy-whole adopt, stamps, hand-edit
protection, doctor rows, on-touch matching and purge. Unittest style
(CI runs unittest)."""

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


def _write_profile(root, name, version=1, packages=None):
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    data = {"name": name, "version": version,
            "description": f"{name} profile",
            "packages": packages or [{
                "id": "Contoso.Result", "version": "1.2.3",
                "ecosystem": "nuget", "purpose": "Result pattern",
                "namespaces": ["Contoso.Result"],
                "status": "stable"}]}
    (folder / "profile.json").write_text(
        json.dumps(data, indent=2) + "\n", encoding="utf-8")
    sections = "\n".join(f"## {pkg['id']}\n- Rule for {pkg['id']}.\n"
                         for pkg in data["packages"])
    (folder / "usage.md").write_text(f"# {name}\n\n{sections}",
                                     encoding="utf-8")
    return folder


class ProfileTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.target = self.root / "repo"
        self.target.mkdir()
        self.home = self.root / "zh-home"
        env = mock.patch.dict(os.environ, {"ZH_HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)

    def _args(self, **overrides):
        base = {"profile": None, "update": False, "plan": False,
                "force": False}
        base.update(overrides)
        return types.SimpleNamespace(**base)

    def _selection(self, template="minimal", smell="semi-smelly"):
        return zh._selection(template, smell,
                             zh._template_decisions(template), "flags")


class LookupTests(ProfileTestCase):
    def test_builtin_profile_resolves_with_thirteen_packages(self):
        resolved, error = zh._resolve_profile("zheaisnsaabn", self.target)
        self.assertEqual(error, "")
        self.assertEqual(resolved["source"], "builtin")
        self.assertEqual(len(resolved["data"]["packages"]), 13)
        self.assertEqual(resolved["data"]["version"], 3)
        statuses = [pkg["status"]
                    for pkg in resolved["data"]["packages"]]
        self.assertEqual(statuses.count("stable"), 6)
        self.assertEqual(statuses.count("planned"), 7)

    def test_builtin_stable_ids_match_published_packages(self):
        # The six stable entries are the nuget.org-published
        # Essentials set, exact IDs and preferred versions;
        # LayerResponse's namespace is ZhEaIsNsAaBn.Utilities.
        resolved, error = zh._resolve_profile("zheaisnsaabn",
                                              self.target)
        self.assertEqual(error, "")
        stable = {pkg["id"]: pkg
                  for pkg in resolved["data"]["packages"]
                  if pkg["status"] == "stable"}
        self.assertEqual(
            {pid: pkg["version"] for pid, pkg in stable.items()},
            {"ZhEaIsNsAaBn.LayerResponse": "0.9.3",
             "ZhEaIsNsAaBn.AspNetCore.APIResponses": "0.9.3",
             "ZhEaIsNsAaBn.AspNetCore.ExceptionHandlers": "0.9.1",
             "ZhEaIsNsAaBn.Serilog.BasicLog": "0.9.0",
             "ZhEaIsNsAaBn.OpenAPI.Basics": "0.9.0",
             "ZhEaIsNsAaBn.Domain": "0.9.0"})
        self.assertEqual(
            stable["ZhEaIsNsAaBn.LayerResponse"]["namespaces"],
            ["ZhEaIsNsAaBn.Utilities"])

    def test_project_profile_wins_over_global(self):
        _write_profile(self.home / "profiles", "work", version=1)
        _write_profile(self.target / "profiles", "work", version=2)
        resolved, error = zh._resolve_profile("work", self.target)
        self.assertEqual(error, "")
        self.assertEqual(resolved["source"], "project")
        self.assertEqual(resolved["data"]["version"], 2)

    def test_global_profile_resolves(self):
        _write_profile(self.home / "profiles", "work")
        resolved, error = zh._resolve_profile("work", self.target)
        self.assertEqual(error, "")
        self.assertEqual(resolved["source"], "global")

    def test_unknown_profile_lists_available(self):
        _write_profile(self.home / "profiles", "work")
        resolved, error = zh._resolve_profile("nope", self.target)
        self.assertIsNone(resolved)
        self.assertIn("unknown profile", error)
        self.assertIn("work", error)
        self.assertIn("zheaisnsaabn", error)

    def test_invalid_profile_name_refused(self):
        resolved, error = zh._resolve_profile("../escape", self.target)
        self.assertIsNone(resolved)
        self.assertIn("invalid profile name", error)


class AdoptProfileTests(ProfileTestCase):
    def test_group_defaults_stealth_off_minimal_full_on(self):
        self.assertFalse(
            zh._template_decisions("stealth")["package-profile"])
        self.assertTrue(
            zh._template_decisions("minimal")["package-profile"])
        self.assertTrue(
            zh._template_decisions("full")["package-profile"])
        self.assertEqual(zh._placement("package-profile", "smelly"),
                         "committed")
        # Semi-smelly commits the copy: CI needs gate contract
        # tracked, not local-only beside an "on" zh.json stamp.
        self.assertEqual(zh._placement("package-profile", "semi-smelly"),
                         "committed")
        self.assertEqual(zh._placement("package-profile", "non-smelly"),
                         "local")

    def test_prepare_defaults_to_builtin_when_group_on(self):
        args = self._args()
        error = zh._prepare_profiles(args, self.target,
                                     self._selection(), force=False)
        self.assertEqual(error, "")
        self.assertEqual([r["name"] for r in args._resolved_profiles],
                         ["zheaisnsaabn"])

    def test_explicit_profile_opt_in_under_stealth(self):
        _write_profile(self.home / "profiles", "work")
        args = self._args(profile=["work", "zheaisnsaabn"])
        error = zh._prepare_profiles(
            args, self.target, self._selection("stealth", "non-smelly"),
            force=False)
        self.assertEqual(error, "")
        self.assertEqual([r["name"] for r in args._resolved_profiles],
                         ["work", "zheaisnsaabn"])

    def test_plan_entries_copy_whole_side_by_side(self):
        _write_profile(self.home / "profiles", "work")
        args = self._args(profile=["work", "zheaisnsaabn"])
        zh._prepare_profiles(args, self.target, self._selection(),
                             force=False)
        entries = []
        zh._plan_profiles(entries, args._resolved_profiles)
        self.assertEqual(
            sorted(e["dst"] for e in entries),
            [".slopthreshold/profiles/work/profile.json",
             ".slopthreshold/profiles/work/usage.md",
             ".slopthreshold/profiles/zheaisnsaabn/profile.json",
             ".slopthreshold/profiles/zheaisnsaabn/usage.md"])
        self.assertTrue(all(e["group"] == "package-profile"
                            for e in entries))

    def test_stamp_merges_and_preserves_other_profiles(self):
        selection = self._selection()
        zh._record_adopt_prefs(self.target, selection, stamps=[
            {"name": "work", "source": "global", "copiedVersion": 1}])
        zh._record_adopt_prefs(self.target, selection, stamps=[
            {"name": "zheaisnsaabn", "source": "builtin",
             "copiedVersion": 1}])
        stamps = zh._profile_stamps(self.target)
        self.assertEqual([s["name"] for s in stamps],
                         ["work", "zheaisnsaabn"])
        zh._record_adopt_prefs(self.target, selection, stamps=[
            {"name": "work", "source": "global", "copiedVersion": 2}])
        stamps = {s["name"]: s for s in zh._profile_stamps(self.target)}
        self.assertEqual(stamps["work"]["copiedVersion"], 2)
        self.assertEqual(stamps["zheaisnsaabn"]["copiedVersion"], 1)

    def _adopt_copy(self, name="work"):
        source = _write_profile(self.home / "profiles", name)
        copy = self.target / ".slopthreshold" / "profiles" / name
        copy.mkdir(parents=True)
        for filename in ("profile.json", "usage.md"):
            (copy / filename).write_bytes((source / filename).read_bytes())
        return copy

    def test_hand_edited_copy_kept_on_readopt(self):
        copy = self._adopt_copy()
        (copy / "usage.md").write_text("# mine\n", encoding="utf-8")
        args = self._args(profile=["work"])
        error = zh._prepare_profiles(args, self.target,
                                     self._selection(), force=False)
        self.assertEqual(error, "")
        self.assertEqual(args._resolved_profiles, [])
        self.assertEqual((copy / "usage.md").read_text(encoding="utf-8"),
                         "# mine\n")

    def test_update_refuses_hand_edits_without_force(self):
        copy = self._adopt_copy()
        (copy / "usage.md").write_text("# mine\n", encoding="utf-8")
        args = self._args(profile=["work"], update=True)
        error = zh._prepare_profiles(args, self.target,
                                     self._selection(), force=False)
        self.assertIn("--force", error)
        args = self._args(profile=["work"], update=True)
        error = zh._prepare_profiles(args, self.target,
                                     self._selection(), force=True)
        self.assertEqual(error, "")
        self.assertEqual(len(args._resolved_profiles), 1)

    def test_diff_summary_names_changes(self):
        old = {"packages": [{"id": "A", "version": "1"},
                            {"id": "B", "version": "1"}]}
        new = {"packages": [{"id": "A", "version": "2"},
                            {"id": "C", "version": "1"}]}
        summary = zh._profile_diff_summary(old, new)
        self.assertIn("+C 1", summary)
        self.assertIn("-B", summary)
        self.assertIn("A 1 -> 2", summary)


class DoctorAndTouchTests(ProfileTestCase):
    def _copied(self):
        folder = self.target / ".slopthreshold" / "profiles" / "work"
        _write_profile(folder.parent, "work")
        (self.target / "zh.json").write_text(json.dumps({
            "profiles": [{"name": "work", "source": "global",
                          "copiedVersion": 1}]}), encoding="utf-8")
        return zh._copied_profiles(self.target)

    def test_doctor_rows_pass_for_copied_profile(self):
        self._copied()
        with mock.patch.object(pathlib.Path, "cwd",
                               return_value=self.target):
            rows = zh._doctor_profile_rows()
        self.assertEqual([r["check"] for r in rows],
                         ["profile", "profile packages",
                          "profile wiring"])
        self.assertEqual(rows[0]["status"], "pass")
        self.assertIn("work (global v1)", rows[0]["detail"])
        self.assertIn("absent (preference", rows[1]["detail"])
        self.assertEqual(rows[2]["status"], "pass")

    def test_doctor_warns_on_update_available(self):
        self._copied()
        _write_profile(self.home / "profiles", "work", version=2)
        with mock.patch.object(pathlib.Path, "cwd",
                               return_value=self.target):
            rows = zh._doctor_profile_rows()
        self.assertEqual(rows[0]["status"], "warn")
        self.assertIn("update available (v1 -> v2", rows[0]["detail"])

    def test_doctor_wiring_warns_on_section_drift(self):
        copied = self._copied()
        usage = copied[0]["dir"] / "usage.md"
        usage.write_text("# work\n\n## Other.Package\n- x\n",
                         encoding="utf-8")
        row = zh._doctor_profile_wiring_row(zh._copied_profiles(
            self.target))
        self.assertEqual(row["status"], "warn")
        self.assertIn("no usage section", row["detail"])

    def test_on_touch_matches_import_and_manifest_only(self):
        copied = self._copied()
        self.assertEqual(
            zh._profile_touch_matches(
                copied, {"A.cs": "using Contoso.Result;\n"}),
            [("work", "Contoso.Result")])
        self.assertEqual(
            zh._profile_touch_matches(
                copied, {"Directory.Packages.props":
                         '<PackageVersion Include="Contoso.Result" '
                         'Version="1.2.3" />'}),
            [("work", "Contoso.Result")])
        self.assertEqual(
            zh._profile_touch_matches(
                copied, {"A.cs": "using System;\n"}), [])

    def test_usage_sections_extracted_by_heading(self):
        sections = zh._usage_sections(
            "# t\n\n## A.B\n- one\n\n## C.D\n- two\n")
        self.assertEqual(sections, {"A.B": "- one", "C.D": "- two"})


class PurgeProfileTests(ProfileTestCase):
    def test_purge_items_include_copy_and_stamp(self):
        folder = self.target / ".slopthreshold" / "profiles" / "work"
        _write_profile(folder.parent, "work")
        (self.target / "zh.json").write_text(json.dumps({
            "adopt": {"template": "stealth", "smell": "non-smelly",
                      "features": {"package-profile": False}},
            "profiles": [{"name": "work", "source": "global"}]}),
            encoding="utf-8")
        items, _smell = zh._purge_items(self.target)
        paths = {(i["group"], i["path"]) for i in items}
        self.assertIn(("package-profile",
                       ".slopthreshold/profiles/work"), paths)
        outcome = zh._purge_adopt_key(self.target, "zh.json")
        self.assertEqual(outcome, "deleted")
        self.assertFalse((self.target / "zh.json").exists())

    def test_purge_never_lists_global_profiles(self):
        _write_profile(self.home / "profiles", "work")
        items, _smell = zh._purge_items(self.target)
        self.assertFalse(any("zh-home" in i["path"] for i in items))


if __name__ == "__main__":
    unittest.main()
