import pathlib
import tempfile
import unittest
from unittest import mock

from check_ci_config import PINNED, check_file, is_action_file, iter_props, iter_workflows, main, verify_pins

SHA = "3d3c42e5aac5ba805825da76410c181273ba90b1"
SUBPATH_REF = f"ZHEAISNSAABN/ZhEaIsNsAaBn.BuildReports/.github/actions/build-reports@{SHA}"
REUSABLE_REF = f"ZHEAISNSAABN/ZhEaIsNsAaBn.BuildReports/.github/workflows/publish-reports.yml@{SHA}"


class TestCiConfig(unittest.TestCase):
    def _file(self, content):
        d = tempfile.mkdtemp()
        p = pathlib.Path(d) / "ci.yml"
        p.write_text(content, encoding="utf-8")
        return p

    def _action_file(self, content, name="demo"):
        d = tempfile.mkdtemp()
        p = pathlib.Path(d) / ".github" / "actions" / name / "action.yml"
        p.parent.mkdir(parents=True)
        p.write_text(content, encoding="utf-8")
        return p

    def _repo(self, files):
        d = tempfile.mkdtemp()
        root = pathlib.Path(d)
        for rel, content in files.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
        return root

    def _named_file(self, name, content):
        d = tempfile.mkdtemp()
        p = pathlib.Path(d) / name
        p.write_text(content, encoding="utf-8")
        return p

    def test_azure_no_permissions_demand_but_persist_credentials_fails(self):
        p = self._named_file("azure-pipelines.yml",
                             "trigger:\n  - main\npool:\n  vmImage: ubuntu-latest\n"
                             "steps:\n  - checkout: self\n    persistCredentials: true\n")
        findings = check_file(p)
        text = " ".join(m for _p, _l, m in findings)
        self.assertIn("ST-CI-08", text)
        self.assertNotIn("ST-CI-02", text)

    def test_azure_persist_true_with_marker_passes(self):
        base = ("trigger:\n  - main\npool:\n  vmImage: ubuntu-latest\n"
                "steps:\n  - checkout: self\n    persistCredentials: true\n")
        same_line = base.replace(
            "persistCredentials: true",
            "persistCredentials: true # zh-persist-credentials-ok: sync job pushes")
        on_checkout = base.replace(
            "- checkout: self",
            "- checkout: self # zh-persist-credentials-ok: sync job pushes")
        above_step = base.replace(
            "  - checkout: self",
            "  # zh-persist-credentials-ok: sync job pushes\n  - checkout: self")
        for marked in (same_line, on_checkout, above_step):
            p = self._named_file("azure-pipelines.yml", marked)
            self.assertFalse(
                any("ST-CI-08" in m for _p, _l, m in check_file(p)), marked)

    def test_azure_marker_on_other_step_does_not_excuse(self):
        p = self._named_file(
            "azure-pipelines.yml",
            "trigger:\n  - main\npool:\n  vmImage: ubuntu-latest\nsteps:\n"
            "  - checkout: self # zh-persist-credentials-ok: sync job pushes\n"
            "    persistCredentials: true\n"
            "  - checkout: other\n    persistCredentials: true\n")
        findings = [m for _p, _l, m in check_file(p) if "ST-CI-08" in m]
        self.assertEqual(len(findings), 1)

    def test_azure_inline_secret_fails(self):
        p = self._named_file("azure-pipelines.yml",
                             "trigger:\n  - main\nvariables:\n  - name: apiToken\n    value: abc123literal\n")
        findings = check_file(p)
        self.assertTrue(any("ST-SEC-15" in m for _p, _l, m in findings))

    def test_compose_rules(self):
        p = self._named_file("docker-compose.yml",
                             "services:\n  api:\n    image: myapi:latest\n"
                             "    privileged: true\n    environment:\n"
                             "      - DB_PASSWORD=hunter2\n")
        findings = check_file(p)
        text = " ".join(m for _p, _l, m in findings)
        for rule in ("ST-COMPOSE-01", "ST-COMPOSE-02", "ST-COMPOSE-03",
                     "ST-COMPOSE-04", "ST-COMPOSE-05"):
            self.assertIn(rule, text)

    def test_compose_clean_passes(self):
        p = self._named_file("docker-compose.yml",
                             "services:\n  api:\n    image: myapi:1.2.3\n"
                             "    restart: unless-stopped\n"
                             "    healthcheck:\n      test: [\"CMD\", \"true\"]\n"
                             "    environment:\n      - DB_PASSWORD=${DB_PASSWORD}\n")
        findings = check_file(p)
        self.assertEqual(findings, [])

    def test_vars_pass(self):
        p = self._file(
            "permissions: {}\nenv:\n"
            "  SONAR_TOKEN: ${{ secrets.SONAR_TOKEN }}\n"
            "  SONAR_HOST_URL: ${{ vars.SONAR_HOST_URL }}\n"
            "args: -Dsonar.projectKey=${{ vars.SONAR_PROJECT_KEY }}\n")
        self.assertEqual(check_file(p), [])

    def test_inline_project_key_fails(self):
        p = self._file("args: -Dsonar.projectKey=ZHEAISNSAABN_MyProject_1234\n")
        self.assertTrue(check_file(p))

    def test_inline_host_fails(self):
        p = self._file("SONAR_HOST_URL: https://sonar.example.dev\n")
        self.assertTrue(check_file(p))

    def test_scanner_k_fails(self):
        p = self._file('run: dotnet sonarscanner begin /k:"MyProject"\n')
        self.assertTrue(check_file(p))

    def test_comment_ignored(self):
        p = self._file('permissions: {}\n# example: -Dsonar.projectKey=MyProject\n')
        self.assertEqual(check_file(p), [])

    def test_unpinned_action_fails(self):
        p = self._file("permissions: {}\nsteps:\n  - uses: actions/checkout@v4\n")
        self.assertTrue(any("ST-CI-01" in m for _, _, m in check_file(p)))

    def test_pinned_action_passes(self):
        p = self._file("permissions: {}\nconcurrency:\n  group: ci-${{ github.ref }}\n  cancel-in-progress: true\njobs:\n  build:\n    timeout-minutes: 10\n    steps:\n      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1\n        with:\n          persist-credentials: false\n")
        self.assertEqual(check_file(p), [])

    def test_missing_concurrency_warns(self):
        p = self._file("permissions: {}\njobs:\n  build:\n    timeout-minutes: 10\n    steps:\n      - run: echo ok\n")
        self.assertTrue(any("ST-CI-05" in m and "concurrency" in m
                            for _, _, m in check_file(p)))

    def test_job_level_concurrency_passes(self):
        p = self._file("permissions: {}\njobs:\n  build:\n    timeout-minutes: 10\n    concurrency:\n      group: build-${{ github.ref }}\n      cancel-in-progress: true\n    steps:\n      - run: echo ok\n")
        self.assertFalse(any("concurrency" in m for _, _, m in check_file(p)))

    def test_checkout_without_persist_credentials_fails(self):
        p = self._file("permissions: {}\njobs:\n  build:\n    timeout-minutes: 10\n    steps:\n      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1\n")
        self.assertTrue(any("ST-CI-08" in m for _, _, m in check_file(p)))

    def test_checkout_persist_true_needs_marker(self):
        base = "permissions: {}\njobs:\n  build:\n    timeout-minutes: 10\n    steps:\n      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1\n        with:\n          persist-credentials: true\n"
        self.assertTrue(any("ST-CI-08" in m for _, _, m in check_file(self._file(base))))
        marked = base.replace("persist-credentials: true", "persist-credentials: true # zh-persist-credentials-ok: release job pushes the tag")
        self.assertFalse(any("ST-CI-08" in m for _, _, m in check_file(self._file(marked))))

    def test_template_injection_in_run_block_fails(self):
        p = self._file("permissions: {}\njobs:\n  build:\n    timeout-minutes: 10\n    steps:\n      - run: |\n          echo \"${{ github.event.issue.title }}\"\n")
        self.assertTrue(any("ST-CI-09" in m for _, _, m in check_file(p)))

    def test_template_injection_inline_run_fails(self):
        p = self._file("permissions: {}\njobs:\n  build:\n    timeout-minutes: 10\n    steps:\n      - run: echo ${{ github.ref_name }}\n")
        self.assertTrue(any("ST-CI-09" in m for _, _, m in check_file(p)))

    def test_untrusted_context_in_env_passes(self):
        p = self._file("permissions: {}\njobs:\n  build:\n    timeout-minutes: 10\n    steps:\n      - env:\n          TITLE: ${{ github.event.issue.title }}\n        run: echo \"$TITLE\"\n")
        self.assertFalse(any("ST-CI-09" in m for _, _, m in check_file(p)))

    def test_safe_context_in_run_passes(self):
        p = self._file("permissions: {}\njobs:\n  build:\n    timeout-minutes: 10\n    steps:\n      - run: echo ${{ github.sha }} ${{ vars.CHANNEL }}\n")
        self.assertFalse(any("ST-CI-09" in m for _, _, m in check_file(p)))

    def test_pack_workflows_are_scanned(self):
        clean = ("permissions: {}\njobs:\n  build:\n    timeout-minutes: 10\n    steps:\n"
                 f"      - uses: actions/checkout@{SHA} # v7.0.1\n        with:\n          persist-credentials: false\n")
        violating = ("permissions: {}\njobs:\n  build:\n    timeout-minutes: 10\n    steps:\n"
                     f"      - uses: actions/checkout@{SHA} # v7.0.1\n")
        root = self._repo({
            ".github/workflows/ci.yml": clean,
            "packs/demo/.github/workflows/demo.yml": violating,
        })
        scanned = {str(p) for p in iter_workflows([root])}
        self.assertTrue(any(s.endswith("packs/demo/.github/workflows/demo.yml") for s in scanned), scanned)
        findings = [f for p in iter_workflows([root]) for f in check_file(p)]
        self.assertTrue(any("ST-CI-08" in m and "demo.yml" in str(path) for path, _, m in findings), findings)

    def test_venv_tools_props_are_not_scanned(self):
        # The pip model's venv bundles the house packs (with their own
        # props files); a consumer repo must not be judged on them.
        root = self._repo({
            ".github/workflows/ci.yml": "permissions: {}\n",
            "Directory.Packages.props": "<Project>\n  <ItemGroup>\n    <PackageVersion Include=\"X\" Version=\"1.0\" />\n  </ItemGroup>\n</Project>\n",
            ".venv-tools/lib/site-packages/slopthreshold/packs/editorconfig-pack/Directory.Packages.props":
                "<Project>\n  <ItemGroup>\n    <PackageVersion Update=\"X\" VersionOverride=\"1.0\" />\n  </ItemGroup>\n</Project>\n",
        })
        self.assertEqual([str(p) for p in iter_props([str(root)])], [str(root / "Directory.Packages.props")])

    def test_run_key_parse(self):
        from check_ci_config import _run_key
        self.assertEqual(_run_key("      - run: echo hi"), "echo hi")
        self.assertEqual(_run_key("        run: |"), "|")
        self.assertEqual(_run_key("run: make"), "make")
        self.assertIsNone(_run_key("    - name: x"))
        self.assertIsNone(_run_key("  runner: y"))
        self.assertEqual(_run_key("        run:"), "")
        self.assertIsNone(_run_key("      -run: echo"))

    def test_expressions_scan(self):
        from check_ci_config import _expressions
        self.assertEqual(_expressions("echo ${{ github.sha }} ${{ vars.X }}"), [" github.sha ", " vars.X "])
        self.assertEqual(_expressions("plain text"), [])
        self.assertEqual(_expressions("${{ unterminated"), [])
        self.assertEqual(_expressions("${{ a }} ${{ b"), [" a "])
        self.assertEqual(_expressions("${{" + "x" * 50000), [])

    def test_secret_in_run_fails(self):
        p = self._file("permissions: {}\njobs:\n  build:\n    timeout-minutes: 10\n    steps:\n      - run: curl -H \"Authorization: ${{ secrets.API_TOKEN }}\" https://example.dev\n")
        self.assertTrue(any("ST-CI-09" in m for _, _, m in check_file(p)))

    def test_version_override_fails(self):
        root = self._repo({
            ".github/workflows/ci.yml": "permissions: {}\n",
            "Directory.Packages.props": "<Project>\n  <ItemGroup>\n    <PackageVersion Update=\"X\" VersionOverride=\"1.0\" />\n  </ItemGroup>\n</Project>\n",
        })
        self.assertEqual([str(p) for p in iter_props([str(root)])], [str(root / "Directory.Packages.props")])
        self.assertEqual(main([str(root)]), 1)

    def test_clean_props_pass(self):
        root = self._repo({
            ".github/workflows/ci.yml": "permissions: {}\n",
            "Directory.Packages.props": "<Project>\n  <ItemGroup>\n    <PackageVersion Include=\"X\" Version=\"1.0\" />\n  </ItemGroup>\n</Project>\n",
        })
        self.assertEqual(main([str(root)]), 0)

    def test_missing_permissions_fails(self):
        p = self._file("name: CI\non: push\njobs:\n  build:\n    runs-on: ubuntu-latest\n")
        self.assertTrue(any("ST-CI-02" in m for _, _, m in check_file(p)))

    def test_curl_pipe_bash_fails(self):
        p = self._file("permissions: {}\nrun: curl -fsSL https://example.dev/install.sh | bash\n")
        self.assertTrue(any("ST-CI-04" in m for _, _, m in check_file(p)))

    def test_pr_target_head_fails(self):
        p = self._file("permissions: {}\non: pull_request_target\nref: ${{ github.event.pull_request.head.sha }}\n")
        self.assertTrue(any("ST-CI-03" in m for _, _, m in check_file(p)))

    def test_duplicate_key_fails(self):
        p = self._file("permissions: {}\njobs:\n  a:\n    timeout-minutes: 20\n    timeout-minutes: 30\n")
        self.assertTrue(any("duplicate" in m for _, _, m in check_file(p)))

    def test_run_block_flags_are_not_duplicate_keys(self):
        # Block scalar content is literal shell text: repeated -d: flags
        # are not YAML keys, and $VAR token references are not literals.
        p = self._file(
            "permissions: {}\nconcurrency:\n  group: ci-${{ github.ref }}\n  cancel-in-progress: true\njobs:\n  build:\n    timeout-minutes: 10\n    steps:\n"
            "      - name: Sonar begin\n"
            "        env:\n"
            "          SONAR_TOKEN: ${{ secrets.SONAR_TOKEN }}\n"
            "        run: |\n"
            "          dotnet sonarscanner begin \\\n"
            "            -d:sonar.projectKey=$SONAR_PROJECT_KEY \\\n"
            "            -d:sonar.token=$SONAR_TOKEN \\\n"
            "            -d:sonar.host.url=$SONAR_HOST_URL\n"
            "      - name: Sonar end\n"
            "        run: dotnet sonarscanner end -d:sonar.token=\"$SONAR_TOKEN\"\n")
        self.assertEqual(check_file(p), [])

    def test_literal_sonar_token_in_run_block_fails(self):
        p = self._file(
            "permissions: {}\njobs:\n  build:\n    timeout-minutes: 10\n    steps:\n"
            "      - run: dotnet sonarscanner end -d:sonar.token=sqa_1234567890\n")
        self.assertTrue(any("hardcoded Sonar token" in m for _, _, m in check_file(p)))

    def test_main_exit_codes(self):
        good = self._file("name: CI\npermissions: {}\n")
        self.assertEqual(main([str(good)]), 0)
        bad = self._file("SONAR_TOKEN: squ_1234567890\n")
        self.assertEqual(main([str(bad)]), 1)

    def test_subpath_pin_passes_pinned(self):
        self.assertTrue(PINNED.match(SUBPATH_REF))
        self.assertTrue(PINNED.match(REUSABLE_REF))
        p = self._file(
            "permissions: {}\nconcurrency:\n  group: ci-${{ github.ref }}\n  cancel-in-progress: true\njobs:\n  build:\n    timeout-minutes: 10\n    steps:\n"
            f"      - uses: {SUBPATH_REF} # v1\n")
        self.assertEqual(check_file(p), [])

    def test_reusable_workflow_pin_passes(self):
        p = self._file(
            "permissions: {}\nconcurrency:\n  group: ci-${{ github.ref }}\n  cancel-in-progress: true\njobs:\n  reports:\n    timeout-minutes: 10\n"
            f"    uses: {REUSABLE_REF}\n")
        self.assertEqual(check_file(p), [])

    def test_subpath_unpinned_fails(self):
        p = self._file("permissions: {}\nsteps:\n  - uses: ZHEAISNSAABN/ZhEaIsNsAaBn.BuildReports/.github/actions/build-reports@v1\n")
        self.assertTrue(any("ST-CI-01" in m for _, _, m in check_file(p)))

    def test_verify_pins_subpath_url(self):
        p = self._file(f"permissions: {{}}\nsteps:\n  - uses: {SUBPATH_REF}\n  - uses: {REUSABLE_REF}\n")
        seen_urls = []

        def fake_urlopen(req, timeout=None):
            seen_urls.append(req.full_url)
            resp = mock.MagicMock()
            resp.read.return_value = b'{"sha": "ok"}'
            resp.__enter__ = mock.MagicMock(return_value=resp)
            resp.__exit__ = mock.MagicMock(return_value=False)
            return resp

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            findings = verify_pins([p])
        self.assertEqual(findings, [])
        # Both refs share owner/repo+SHA, so exactly one lookup, on the repo.
        self.assertEqual(
            seen_urls,
            [f"https://api.github.com/repos/ZHEAISNSAABN/ZhEaIsNsAaBn.BuildReports/commits/{SHA}"])

    def test_verify_pins_subpath_unresolvable_fails(self):
        p = self._file(f"permissions: {{}}\nsteps:\n  - uses: {SUBPATH_REF}\n")
        with mock.patch("urllib.request.urlopen", side_effect=OSError("404")):
            findings = verify_pins([p])
        self.assertTrue(any(SUBPATH_REF in m and "ST-CI-01" in m for _, _, m in findings))

    def _http_404(self):
        import urllib.error
        return urllib.error.HTTPError("https://api.github.com/x", 404, "Not Found", None, None)

    def test_verify_pins_private_same_org_404_warns(self):
        p = self._file(f"permissions: {{}}\nsteps:\n  - uses: {SUBPATH_REF}\n")
        env = {"GITHUB_REPOSITORY_OWNER": "ZHEAISNSAABN"}
        with (mock.patch.dict("os.environ", env, clear=False),
              mock.patch("urllib.request.urlopen", side_effect=self._http_404())):
            findings = verify_pins([p])
        self.assertTrue(any(m.startswith("WARN") and SUBPATH_REF in m for _, _, m in findings))
        self.assertFalse(any(m.startswith("ERROR") for _, _, m in findings))

    def test_verify_pins_private_same_org_404_with_gh_token_fails(self):
        p = self._file(f"permissions: {{}}\nsteps:\n  - uses: {SUBPATH_REF}\n")
        env = {"GITHUB_REPOSITORY_OWNER": "ZHEAISNSAABN", "GH_TOKEN": "test-token"}
        with (mock.patch.dict("os.environ", env, clear=False),
              mock.patch("urllib.request.urlopen", side_effect=self._http_404())):
            findings = verify_pins([p])
        self.assertTrue(any(m.startswith("ERROR") and SUBPATH_REF in m for _, _, m in findings))

    def test_verify_pins_other_org_404_fails(self):
        ref = f"actions/checkout@{SHA}"
        p = self._file(f"permissions: {{}}\nsteps:\n  - uses: {ref}\n")
        env = {"GITHUB_REPOSITORY_OWNER": "ZHEAISNSAABN"}
        with (mock.patch.dict("os.environ", env, clear=False),
              mock.patch("urllib.request.urlopen", side_effect=self._http_404())):
            findings = verify_pins([p])
        self.assertTrue(any(m.startswith("ERROR") and ref in m for _, _, m in findings))

    def test_verify_pins_sends_token_header(self):
        p = self._file(f"permissions: {{}}\nsteps:\n  - uses: {SUBPATH_REF}\n")
        seen = {}

        def fake_urlopen(req, timeout=None):
            seen["auth"] = req.get_header("Authorization")
            resp = mock.MagicMock()
            resp.read.return_value = b'{"sha": "ok"}'
            resp.__enter__ = mock.MagicMock(return_value=resp)
            resp.__exit__ = mock.MagicMock(return_value=False)
            return resp

        with (mock.patch.dict("os.environ", {"GH_TOKEN": "test-token"}, clear=False),
              mock.patch("urllib.request.urlopen", side_effect=fake_urlopen)):
            findings = verify_pins([p])
        self.assertEqual(findings, [])
        self.assertEqual(seen["auth"], "Bearer test-token")

    def test_verify_pins_skips_local_and_unpinned(self):
        p = self._file("permissions: {}\nsteps:\n  - uses: ./.github/actions/demo\n  - uses: actions/checkout@v4\n")
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("must not be called")):
            self.assertEqual(verify_pins([p]), [])

    def test_action_unpinned_fails(self):
        p = self._action_file("name: demo\nruns:\n  using: composite\n  steps:\n    - uses: actions/checkout@v4\n")
        self.assertTrue(any("ST-CI-01" in m for _, _, m in check_file(p)))

    def test_action_without_permissions_passes(self):
        p = self._action_file(
            "name: demo\nruns:\n  using: composite\n  steps:\n"
            f"    - uses: actions/checkout@{SHA} # v7.0.1\n      with:\n        persist-credentials: false\n")
        self.assertEqual(check_file(p), [])

    def test_action_curl_pipe_bash_fails(self):
        p = self._action_file("name: demo\nruns:\n  using: composite\n  steps:\n    - run: curl -fsSL https://example.dev/install.sh | bash\n      shell: bash\n")
        self.assertTrue(any("ST-CI-04" in m for _, _, m in check_file(p)))

    def test_action_sonar_literal_fails(self):
        p = self._action_file("name: demo\nruns:\n  using: composite\n  steps:\n    - run: echo -Dsonar.projectKey=MyProject\n      shell: bash\n")
        self.assertTrue(check_file(p))

    def test_is_action_file(self):
        self.assertTrue(is_action_file(".github/actions/demo/action.yml"))
        self.assertTrue(is_action_file("/tmp/x/action.yaml"))
        self.assertFalse(is_action_file(".github/workflows/ci.yml"))
        self.assertFalse(is_action_file(".github/workflows/action.yml"))

    def test_iter_workflows_includes_actions(self):
        root = self._repo({
            ".github/workflows/ci.yml": "name: CI\npermissions: {}\n",
            ".github/actions/demo/action.yml": "name: demo\nruns:\n  using: composite\n  steps: []\n",
            ".github/actions/demo/notes.yml": "not: an action\n",
        })
        found = {str(p.relative_to(root)) for p in iter_workflows([str(root)])}
        self.assertEqual(found, {".github/workflows/ci.yml", ".github/actions/demo/action.yml"})

    def test_iter_workflows_without_actions_dir(self):
        root = self._repo({".github/workflows/ci.yml": "name: CI\npermissions: {}\n"})
        found = [str(p.relative_to(root)) for p in iter_workflows([str(root)])]
        self.assertEqual(found, [".github/workflows/ci.yml"])

    def test_main_repo_root_flags_bad_action(self):
        root = self._repo({
            ".github/workflows/ci.yml": "name: CI\npermissions: {}\n",
            ".github/actions/demo/action.yml": "name: demo\nruns:\n  using: composite\n  steps:\n    - uses: actions/checkout@v4\n",
        })
        self.assertEqual(main([str(root)]), 1)

    def test_self_repository_reusable_workflow_not_a_pin_finding(self):
        root = self._repo({
            ".github/workflows/ci.yml": (
                "name: CI\npermissions: {}\njobs:\n  build:\n"
                "    uses: $/.github/workflows/build-dist.yml\n"),
        })
        self.assertEqual(main([str(root)]), 0)

    def test_main_repo_root_good_action_passes(self):
        root = self._repo({
            ".github/workflows/ci.yml": "name: CI\npermissions: {}\n",
            ".github/actions/demo/action.yml": f"name: demo\nruns:\n  using: composite\n  steps:\n    - uses: actions/checkout@{SHA}\n      with:\n        persist-credentials: false\n",
        })
        self.assertEqual(main([str(root)]), 0)


if __name__ == "__main__":
    unittest.main()
