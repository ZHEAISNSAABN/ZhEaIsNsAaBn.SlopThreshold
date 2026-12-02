import pathlib
import tempfile
import unittest

from check_ci_config import check_file, main


class TestCiConfig(unittest.TestCase):
    def _file(self, content):
        d = tempfile.mkdtemp()
        p = pathlib.Path(d) / "ci.yml"
        p.write_text(content, encoding="utf-8")
        return p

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
        self.assertTrue(any("SG-CI-01" in m for _, _, m in check_file(p)))

    def test_pinned_action_passes(self):
        p = self._file("permissions: {}\njobs:\n  build:\n    timeout-minutes: 10\n    steps:\n      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1\n")
        self.assertEqual(check_file(p), [])

    def test_missing_permissions_fails(self):
        p = self._file("name: CI\n")
        self.assertTrue(any("SG-CI-02" in m for _, _, m in check_file(p)))

    def test_curl_pipe_bash_fails(self):
        p = self._file("permissions: {}\nrun: curl -fsSL https://example.dev/install.sh | bash\n")
        self.assertTrue(any("SG-CI-04" in m for _, _, m in check_file(p)))

    def test_pr_target_head_fails(self):
        p = self._file("permissions: {}\non: pull_request_target\nref: ${{ github.event.pull_request.head.sha }}\n")
        self.assertTrue(any("SG-CI-03" in m for _, _, m in check_file(p)))

    def test_duplicate_key_fails(self):
        p = self._file("permissions: {}\njobs:\n  a:\n    timeout-minutes: 20\n    timeout-minutes: 30\n")
        self.assertTrue(any("duplicate" in m for _, _, m in check_file(p)))

    def test_main_exit_codes(self):
        good = self._file("name: CI\npermissions: {}\n")
        self.assertEqual(main([str(good)]), 0)
        bad = self._file("SONAR_TOKEN: squ_1234567890\n")
        self.assertEqual(main([str(bad)]), 1)


if __name__ == "__main__":
    unittest.main()
