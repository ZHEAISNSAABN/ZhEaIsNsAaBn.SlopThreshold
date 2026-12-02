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
            "env:\n"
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
        p = self._file('# example: -Dsonar.projectKey=MyProject\n')
        self.assertEqual(check_file(p), [])

    def test_main_exit_codes(self):
        good = self._file("name: CI\n")
        self.assertEqual(main([str(good)]), 0)
        bad = self._file("SONAR_TOKEN: squ_1234567890\n")
        self.assertEqual(main([str(bad)]), 1)


if __name__ == "__main__":
    unittest.main()
