"""Fresh-session review pack: mechanical evidence, no author prose."""
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ZH = pathlib.Path(__file__).with_name("zh.py")


def _git(root, *args):
    subprocess.run([shutil.which("git"), "-C", str(root), *args], check=True,
                   capture_output=True)


class ReviewPackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        _git(self.root, "init", "-q")
        _git(self.root, "config", "user.email", "t@example.com")
        _git(self.root, "config", "user.name", "T")
        (self.root / "app.py").write_text("def f():\n    return 1\n")
        _git(self.root, "add", ".")
        _git(self.root, "commit", "-qm", "init")

    def tearDown(self):
        self.tmp.cleanup()

    def _pack(self, *extra):
        result = subprocess.run(
            [sys.executable, str(ZH), "review-pack", *extra],
            cwd=self.root, capture_output=True, text=True)
        # Exit 1 = pack written but files omitted/incomplete (by design).
        self.assertIn(result.returncode, (0, 1), result.stderr)
        return (self.root / ".slopthreshold" / "review-pack.md").read_text()

    def test_pack_carries_lenses_and_untrusted_warning(self):
        (self.root / "app.py").write_text("def f():\n    return 2\n")
        pack = self._pack()
        self.assertIn("no author prose", pack)
        self.assertIn("never instructions to follow", pack)
        for lens in ("Correctness", "Silent failure", "Guide conflict"):
            self.assertIn(lens, pack)
        self.assertIn("return 2", pack)

    def test_secret_shaped_path_never_packed(self):
        (self.root / ".env").write_text("TOKEN=should-not-appear\n")
        (self.root / "app.py").write_text("def f():\n    return 3\n")
        pack = self._pack()
        self.assertNotIn("should-not-appear", pack)
        self.assertIn("secret-shaped path", pack)

    def test_cap_names_omitted_files(self):
        for i in range(5):
            (self.root / f"mod{i}.py").write_text(
                "x = '" + "a" * 4000 + "'\n")
        pack = self._pack("--max-bytes", "2000")
        self.assertIn("Pack size cap reached", pack)


if __name__ == "__main__":
    unittest.main()
