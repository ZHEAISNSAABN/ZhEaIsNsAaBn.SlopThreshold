import json
import os
import pathlib
import sys
import tempfile
import types as _types
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import zh


def _args(command="resolver"):
    return _types.SimpleNamespace(
        staged=False, diff=False, base=None, command=command)


CSPROJ = (
    '<Project Sdk="Microsoft.NET.Sdk">\n'
    "  <PropertyGroup>\n"
    "    <RestorePackagesWithLockFile>true"
    "</RestorePackagesWithLockFile>\n"
    "  </PropertyGroup>\n"
    "  <ItemGroup>\n"
    '    <PackageReference Include="Newtonsoft.Json" '
    'Version="13.0.3" />\n'
    "  </ItemGroup>\n"
    "</Project>\n")

PACKAGES_LOCK = json.dumps({
    "version": 1,
    "dependencies": {
        "net8.0": {
            "Newtonsoft.Json": {
                "type": "Direct",
                "requested": "[13.0.3, )",
                "resolved": "13.0.3",
                "contentHash": "abc123",
            },
        },
    },
})

NUGET_TWO_FEEDS_MAPPED = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    "<configuration>\n"
    "  <packageSources>\n"
    "    <clear />\n"
    '    <add key="nuget.org" '
    'value="https://api.nuget.org/v3/index.json" />\n'
    '    <add key="house" '
    'value="https://nuget.pkg.github.com/house/index.json" />\n'
    "  </packageSources>\n"
    "  <packageSourceMapping>\n"
    '    <packageSource key="nuget.org">\n'
    '      <package pattern="*" />\n'
    "    </packageSource>\n"
    '    <packageSource key="house">\n'
    '      <package pattern="ZhEaIsNsAaBn.*" />\n'
    "    </packageSource>\n"
    "  </packageSourceMapping>\n"
    "</configuration>\n")

PACKAGE_JSON = json.dumps({
    "name": "app",
    "version": "1.0.0",
    "private": True,
    "dependencies": {"left-pad": "1.3.0"},
})

PACKAGE_LOCK = json.dumps({
    "name": "app",
    "version": "1.0.0",
    "lockfileVersion": 3,
    "requires": True,
    "packages": {
        "": {
            "name": "app",
            "version": "1.0.0",
            "dependencies": {"left-pad": "1.3.0"},
        },
        "node_modules/left-pad": {
            "version": "1.3.0",
            "resolved": "https://registry.npmjs.org/left-pad/"
                        "-/left-pad-1.3.0.tgz",
            "integrity": "sha512-YWJjZA==",
        },
    },
})

WORKFLOW_LOCKED = (
    "name: CI\n"
    "on: [push]\n"
    "jobs:\n"
    "  build:\n"
    "    runs-on: ubuntu-latest\n"
    "    steps:\n"
    "      - run: dotnet restore --locked-mode\n"
    "      - run: npm ci\n")


class _TmpRepo(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.getcwd()
        os.chdir(self._tmp.name)
        self._config = zh.ZH_CONFIG
        zh.ZH_CONFIG = {}

    def tearDown(self):
        zh.ZH_CONFIG = self._config
        os.chdir(self._old)
        self._tmp.cleanup()

    def write(self, name, text):
        path = pathlib.Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def dotnet_app(self, csproj=CSPROJ, lock=PACKAGES_LOCK,
                   workflow=WORKFLOW_LOCKED):
        self.write("src/App/App.csproj", csproj)
        if lock is not None:
            self.write("src/App/packages.lock.json", lock)
        if workflow is not None:
            self.write(".github/workflows/ci.yml", workflow)

    def npm_app(self, package=PACKAGE_JSON, lock=PACKAGE_LOCK,
                workflow=WORKFLOW_LOCKED):
        self.write("package.json", package)
        if lock is not None:
            self.write("package-lock.json", lock)
        if workflow is not None:
            self.write(".github/workflows/ci.yml", workflow)

    def python_app(self, pyproject=None, lock=None):
        self.write("pyproject.toml", pyproject or (
            '[project]\nname = "app"\nversion = "1.0.0"\n'
            'dependencies = ["requests==2.32.3"]\n'))
        if lock is not None:
            self.write("uv.lock", lock)


UV_LOCK = (
    "version = 1\n"
    "[[package]]\n"
    'name = "app"\n'
    'version = "1.0.0"\n'
    'source = { editable = "." }\n'
    "[[package]]\n"
    'name = "requests"\n'
    'version = "2.32.3"\n'
    'source = { registry = "https://pypi.org/simple" }\n'
    'sdist = { url = "https://files.pythonhosted.org/'
    'requests.tar.gz", hash = "sha256:abc", size = 1 }\n')


class ResolverOptIn(_TmpRepo):
    def test_no_manifests_skips_with_position(self):
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "skip")
        self.assertIn("no NuGet, npm or Python manifests",
                      row["detail"])
        self.assertIn("source mapping", row["detail"])
        self.assertIn("static and offline", row["detail"])

    def test_pr_skips_until_declared(self):
        self.dotnet_app()
        row = zh.check_resolver(_args(command="pr"))
        self.assertEqual(row["status"], "skip")
        self.assertIn("opt-in, default off", row["detail"])
        self.assertIn("resolver", row["detail"])

    def test_declared_block_grades_in_pr(self):
        zh.ZH_CONFIG = {"resolver": {}}
        self.dotnet_app(lock=None)
        row = zh.check_resolver(_args(command="pr"))
        self.assertEqual(row["status"], "fail")
        self.assertIn("packages.lock.json", row["detail"])

    def test_enabled_false_skips_in_pr(self):
        zh.ZH_CONFIG = {"resolver": {"enabled": False}}
        self.dotnet_app(lock=None)
        row = zh.check_resolver(_args(command="pr"))
        self.assertEqual(row["status"], "skip")

    def test_gate_in_pr_not_check(self):
        self.assertIn("resolver", zh.GRANULAR)
        self.assertIn("resolver", zh.COMPOSITES["pr"])
        self.assertNotIn("resolver", zh.COMPOSITES["check"])

    def test_malformed_config_fails_named(self):
        cases = [
            ({"resolver": {"strict": True}},
             "unknown key(s) strict"),
            ({"resolver": {"enabled": "yes"}},
             "enabled must be true or false"),
            ({"resolver": []}, "must be an object"),
        ]
        for config, fragment in cases:
            with self.subTest(fragment=fragment):
                zh.ZH_CONFIG = config
                row = zh.check_resolver(_args())
                self.assertEqual(row["status"], "fail")
                self.assertIn(fragment, row["detail"])

    def test_test_fixture_manifests_not_graded(self):
        self.write("tests/fixtures/package.json", PACKAGE_JSON)
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "skip")


class NuGetBinding(_TmpRepo):
    def test_bound_project_passes(self):
        self.dotnet_app()
        self.write("nuget.config", NUGET_TWO_FEEDS_MAPPED)
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "pass")
        self.assertIn("resolver binding holds", row["detail"])
        self.assertIn("2 enabled source(s)", row["detail"])

    def test_missing_lockfile_fails(self):
        self.dotnet_app(lock=None)
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("no src/App/packages.lock.json",
                      row["detail"])
        self.assertIn("ST-DEP-07", row["detail"])

    def test_stale_lock_missing_direct_fails(self):
        self.dotnet_app(lock=json.dumps(
            {"version": 1, "dependencies": {"net8.0": {}}}))
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("stale", row["detail"])
        self.assertIn("Newtonsoft.Json", row["detail"])

    def test_stale_lock_version_mismatch_fails(self):
        lock = json.loads(PACKAGES_LOCK)
        entry = lock["dependencies"]["net8.0"]["Newtonsoft.Json"]
        entry["resolved"] = "13.0.1"
        self.dotnet_app(lock=json.dumps(lock))
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("declares 13.0.3", row["detail"])
        self.assertIn("lock resolves 13.0.1", row["detail"])

    def test_stale_lock_extra_direct_fails(self):
        lock = json.loads(PACKAGES_LOCK)
        lock["dependencies"]["net8.0"]["Serilog"] = {
            "type": "Direct", "resolved": "4.0.0"}
        self.dotnet_app(lock=json.dumps(lock))
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("Serilog is locked but no longer declared",
                      row["detail"])

    def test_unparsable_lock_fails_named(self):
        self.dotnet_app(lock="{not json")
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("does not parse as JSON", row["detail"])

    def test_cpm_pin_binds_versionless_reference(self):
        self.write("Directory.Packages.props",
                   "<Project><ItemGroup>"
                   '<PackageVersion Include="Newtonsoft.Json" '
                   'Version="13.0.3" />'
                   "</ItemGroup></Project>\n")
        csproj = CSPROJ.replace(' Version="13.0.3"', "")
        self.dotnet_app(csproj=csproj)
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "pass")

    def test_unbound_reference_fails(self):
        csproj = CSPROJ.replace(' Version="13.0.3"', "")
        self.dotnet_app(csproj=csproj)
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("declares no Version", row["detail"])

    def test_floating_version_warns(self):
        csproj = CSPROJ.replace('Version="13.0.3"',
                                'Version="13.*"')
        lock = json.loads(PACKAGES_LOCK)
        entry = lock["dependencies"]["net8.0"]["Newtonsoft.Json"]
        entry["requested"] = "[13.*, )"
        self.dotnet_app(csproj=csproj, lock=json.dumps(lock))
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("floats at '13.*'", row["detail"])

    def test_lock_without_restore_property_warns(self):
        csproj = CSPROJ.replace(
            "    <RestorePackagesWithLockFile>true"
            "</RestorePackagesWithLockFile>\n", "")
        self.dotnet_app(csproj=csproj)
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("RestorePackagesWithLockFile is not true",
                      row["detail"])

    def test_multi_source_without_mapping_fails(self):
        self.dotnet_app()
        config = NUGET_TWO_FEEDS_MAPPED.split(
            "  <packageSourceMapping>")[0] + "</configuration>\n"
        self.write("nuget.config", config)
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("no packageSourceMapping", row["detail"])
        self.assertIn("ST-DEP-09", row["detail"])

    def test_mapping_unknown_source_fails(self):
        self.dotnet_app()
        config = NUGET_TWO_FEEDS_MAPPED.replace(
            'key="house">\n      <package',
            'key="ghost">\n      <package')
        self.write("nuget.config", config)
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("'ghost' which is not an enabled",
                      row["detail"])

    def test_single_source_needs_no_mapping(self):
        self.dotnet_app()
        self.write("nuget.config",
                   "<configuration><packageSources><clear />"
                   '<add key="nuget.org" value="https://'
                   'api.nuget.org/v3/index.json" />'
                   "</packageSources></configuration>\n")
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "pass")

    def test_missing_clear_warns(self):
        self.dotnet_app()
        self.write("nuget.config",
                   "<configuration><packageSources>"
                   '<add key="nuget.org" value="https://'
                   'api.nuget.org/v3/index.json" />'
                   "</packageSources></configuration>\n")
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("no <clear />", row["detail"])

    def test_cleartext_password_fails_without_echo(self):
        self.dotnet_app()
        self.write("nuget.config",
                   "<configuration><packageSources><clear />"
                   '<add key="house" value="https://example'
                   '.invalid/feed" /></packageSources>'
                   "<packageSourceCredentials><house>"
                   '<add key="Username" value="bot" />'
                   '<add key="ClearTextPassword" '
                   'value="hunter2secret" />'
                   "</house></packageSourceCredentials>"
                   "</configuration>\n")
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("ClearTextPassword", row["detail"])
        self.assertNotIn("hunter2secret", row["detail"])

    def test_http_source_fails_localhost_passes(self):
        self.dotnet_app()
        self.write("nuget.config",
                   "<configuration><packageSources><clear />"
                   '<add key="local" value="http://localhost'
                   ':5000/feed" /></packageSources>'
                   "</configuration>\n")
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "pass")
        self.write("nuget.config",
                   "<configuration><packageSources><clear />"
                   '<add key="remote" value="http://example'
                   '.invalid/feed" /></packageSources>'
                   "</configuration>\n")
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("plain http", row["detail"])

    def test_source_url_password_fails_without_echo(self):
        self.dotnet_app()
        self.write("nuget.config",
                   "<configuration><packageSources><clear />"
                   '<add key="house" value="https://bot:'
                   'hunter2secret@example.invalid/feed" />'
                   "</packageSources></configuration>\n")
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("embeds a password", row["detail"])
        self.assertNotIn("hunter2secret", row["detail"])


class NpmBinding(_TmpRepo):
    def test_bound_package_passes(self):
        self.npm_app()
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "pass")
        self.assertIn("1 npm package(s)", row["detail"])

    def test_missing_lockfile_fails(self):
        self.npm_app(lock=None)
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("no package-lock.json is committed",
                      row["detail"])
        self.assertIn("ST-FE-DEP-03", row["detail"])

    def test_yarn_lock_warns_not_graded(self):
        self.npm_app(lock=None)
        self.write("yarn.lock", "# yarn lockfile v1\n")
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("yarn.lock present instead", row["detail"])

    def test_old_lockfile_version_fails(self):
        lock = json.loads(PACKAGE_LOCK)
        lock["lockfileVersion"] = 1
        self.npm_app(lock=json.dumps(lock))
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("lockfileVersion is 1", row["detail"])

    def test_stale_root_spec_fails(self):
        lock = json.loads(PACKAGE_LOCK)
        lock["packages"][""]["dependencies"]["left-pad"] = "1.2.0"
        self.npm_app(lock=json.dumps(lock))
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("stale vs package.json", row["detail"])

    def test_missing_direct_entry_fails(self):
        lock = json.loads(PACKAGE_LOCK)
        del lock["packages"]["node_modules/left-pad"]
        self.npm_app(lock=json.dumps(lock))
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("has no node_modules/left-pad",
                      row["detail"])

    def test_entry_without_integrity_fails(self):
        lock = json.loads(PACKAGE_LOCK)
        del lock["packages"]["node_modules/left-pad"]["integrity"]
        self.npm_app(lock=json.dumps(lock))
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("lacks integrity", row["detail"])

    def test_entry_without_resolved_fails(self):
        lock = json.loads(PACKAGE_LOCK)
        del lock["packages"]["node_modules/left-pad"]["resolved"]
        self.npm_app(lock=json.dumps(lock))
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("lacks resolved", row["detail"])

    def test_http_resolved_fails(self):
        lock = json.loads(PACKAGE_LOCK)
        entry = lock["packages"]["node_modules/left-pad"]
        entry["resolved"] = entry["resolved"].replace(
            "https://", "http://")
        self.npm_app(lock=json.dumps(lock))
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("plain http", row["detail"])

    def test_malformed_integrity_fails(self):
        lock = json.loads(PACKAGE_LOCK)
        lock["packages"]["node_modules/left-pad"]["integrity"] = \
            "md5-deadbeef"
        self.npm_app(lock=json.dumps(lock))
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("not a sha512/sha1 digest", row["detail"])

    def test_floating_spec_warns(self):
        package = json.loads(PACKAGE_JSON)
        package["dependencies"]["left-pad"] = "^1.3.0"
        lock = json.loads(PACKAGE_LOCK)
        lock["packages"][""]["dependencies"]["left-pad"] = \
            "^1.3.0"
        self.npm_app(package=json.dumps(package),
                     lock=json.dumps(lock))
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("floats at '^1.3.0'", row["detail"])

    def test_latest_spec_warns(self):
        package = json.loads(PACKAGE_JSON)
        package["dependencies"]["left-pad"] = "latest"
        lock = json.loads(PACKAGE_LOCK)
        lock["packages"][""]["dependencies"]["left-pad"] = \
            "latest"
        self.npm_app(package=json.dumps(package),
                     lock=json.dumps(lock))
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("floats at 'latest'", row["detail"])

    def test_npmrc_http_registry_fails(self):
        self.npm_app()
        self.write(".npmrc",
                   "registry=http://registry.example.invalid/\n")
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn(".npmrc:1 registry uses plain http",
                      row["detail"])

    def test_npmrc_literal_token_fails_without_echo(self):
        self.npm_app()
        self.write(".npmrc",
                   "//registry.npmjs.org/:_authToken="
                   "npm_hunter2secret\n")
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("literal npm credential", row["detail"])
        self.assertNotIn("hunter2secret", row["detail"])

    def test_npmrc_env_token_passes(self):
        self.npm_app()
        self.write(".npmrc",
                   "registry=https://registry.npmjs.org/\n"
                   "//registry.npmjs.org/:_authToken="
                   "${NPM_TOKEN}\n")
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "pass")

    def test_no_dependencies_needs_no_lock(self):
        self.npm_app(package=json.dumps(
            {"name": "app", "version": "1.0.0",
             "private": True}), lock=None)
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "pass")


class PythonBinding(_TmpRepo):
    def test_bound_python_passes(self):
        self.python_app(lock=UV_LOCK)
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "pass")
        self.assertIn("1 Python root(s)", row["detail"])
        self.assertIn("uv.lock present (static", row["detail"])

    def test_missing_lock_for_app_fails(self):
        zh.ZH_CONFIG = {"kind": "app"}
        self.python_app()
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("no lockfile for an app", row["detail"])

    def test_stale_uv_lock_fails(self):
        lock = UV_LOCK.replace('name = "requests"',
                               'name = "httpx"')
        self.python_app(lock=lock)
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("uv.lock is stale: requests",
                      row["detail"])

    def test_http_registry_in_lock_fails(self):
        lock = UV_LOCK.replace("https://pypi.org/simple",
                               "http://pypi.example.invalid/simple")
        self.python_app(lock=lock)
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("plain http", row["detail"])

    def test_lock_without_hashes_warns(self):
        lock = UV_LOCK.replace(', hash = "sha256:abc"', "")
        self.python_app(lock=lock)
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("records no artifact hashes",
                      row["detail"])

    def test_floating_pyproject_spec_warns(self):
        self.python_app(
            pyproject='[project]\nname = "app"\n'
                      'version = "1.0.0"\n'
                      'dependencies = ["requests>=2.32"]\n',
            lock=UV_LOCK)
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("requests floats at 'requests>=2.32'",
                      row["detail"])

    def test_pinned_requirements_without_hash_warns(self):
        self.write("requirements.txt", "requests==2.32.3\n")
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("pinned without --hash", row["detail"])

    def test_hashed_requirements_pass(self):
        self.write(
            "requirements.txt",
            "requests==2.32.3 \\\n"
            "    --hash=sha256:0123456789abcdef\n")
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "pass")

    def test_partial_hashes_fail(self):
        self.write(
            "requirements.txt",
            "requests==2.32.3 \\\n"
            "    --hash=sha256:0123456789abcdef\n"
            "httpx==0.27.0\n")
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("hashes are all-or-nothing", row["detail"])
        self.assertIn("httpx", row["detail"])

    def test_extra_index_url_fails(self):
        self.write(
            "requirements.txt",
            "--extra-index-url https://example.invalid/simple\n"
            "requests==2.32.3 --hash=sha256:abc\n")
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("--extra-index-url", row["detail"])
        self.assertIn("dependency confusion", row["detail"])

    def test_http_index_url_fails(self):
        self.write(
            "requirements.txt",
            "--index-url http://example.invalid/simple\n"
            "requests==2.32.3 --hash=sha256:abc\n")
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("plain http", row["detail"])

    def test_pip_conf_extra_index_fails(self):
        self.python_app(lock=UV_LOCK)
        self.write("pip.conf",
                   "[global]\n"
                   "extra-index-url = "
                   "https://example.invalid/simple\n")
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("extra-index-url", row["detail"])

    def test_static_lockfile_findings_run_no_uv(self):
        declared = {"main": {"requests"}, "dev": set(),
                    "optional": set(), "req_files": [],
                    "project_name": "app", "purposes": {}}
        self.write("uv.lock", UV_LOCK)
        problems, notes, state = zh._lockfile_findings(
            ".", declared, quiet=True, static=True)
        self.assertEqual(problems, [])
        self.assertEqual(state, "uv.lock")
        self.assertIn("uv lock --check not run",
                      "; ".join(notes))


class CiLockedMode(_TmpRepo):
    def test_unlocked_restore_fails(self):
        self.dotnet_app(workflow=WORKFLOW_LOCKED.replace(
            "dotnet restore --locked-mode", "dotnet restore"))
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("restores without --locked-mode",
                      row["detail"])
        self.assertIn("ci.yml:7", row["detail"])

    def test_build_without_locked_mode_fails(self):
        self.dotnet_app(workflow=WORKFLOW_LOCKED.replace(
            "dotnet restore --locked-mode",
            "dotnet build -c Release"))
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("without --locked-mode", row["detail"])

    def test_no_restore_build_passes(self):
        workflow = WORKFLOW_LOCKED.replace(
            "      - run: npm ci\n",
            "      - run: dotnet build --no-restore\n")
        self.dotnet_app(workflow=workflow)
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "pass")

    def test_restore_locked_mode_env_passes(self):
        workflow = WORKFLOW_LOCKED.replace(
            "jobs:\n", "env:\n  RestoreLockedMode: true\njobs:\n")
        workflow = workflow.replace(
            "dotnet restore --locked-mode", "dotnet restore")
        self.dotnet_app(workflow=workflow)
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "pass")

    def test_npm_install_in_ci_fails(self):
        self.npm_app(workflow=WORKFLOW_LOCKED.replace(
            "npm ci", "npm install"))
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("runs 'npm install'", row["detail"])

    def test_no_workflows_warns_unverified(self):
        self.dotnet_app(workflow=None)
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("no CI workflows found", row["detail"])

    def test_workflow_without_dotnet_warns(self):
        self.dotnet_app(workflow=(
            "name: CI\non: [push]\njobs:\n  docs:\n"
            "    runs-on: ubuntu-latest\n    steps:\n"
            "      - run: echo docs\n"))
        row = zh.check_resolver(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("locked-mode restore is unverified",
                      row["detail"])


if __name__ == "__main__":
    unittest.main()
