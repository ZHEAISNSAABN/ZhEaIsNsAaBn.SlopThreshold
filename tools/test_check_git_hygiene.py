import pathlib
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import check_git_hygiene
from check_git_hygiene import (
    case_collisions,
    check,
    generated_dir_hits,
    non_executable_scripts,
    oversized_files,
    windows_reserved_hits,
)


class PureHelperTests(unittest.TestCase):
    def test_generated_dir_hits(self):
        paths = ["src/a.cs", "src/bin/Debug/a.dll", "node_modules/x.js",
                 "docs/binaries.md"]
        self.assertEqual(generated_dir_hits(paths),
                         ["src/bin/Debug/a.dll", "node_modules/x.js"])

    def test_non_executable_scripts(self):
        entries = [("100644", ".githooks/pre-commit"),
                   ("100755", ".githooks/commit-msg"),
                   ("100644", "scripts/build.sh"),
                   ("100644", "src/a.cs")]
        self.assertEqual(non_executable_scripts(entries),
                         [".githooks/pre-commit", "scripts/build.sh"])

    def test_case_collisions(self):
        paths = ["src/Foo.cs", "src/foo.cs", "src/Bar.cs"]
        self.assertEqual(case_collisions(paths), [("src/Foo.cs", "src/foo.cs")])

    def test_no_case_collision(self):
        self.assertEqual(case_collisions(["a.cs", "b.cs"]), [])

    def test_windows_reserved(self):
        paths = ["src/CON.cs", "aux/readme.md", "src/com1.txt",
                 "src/normal.cs", "dir./x.cs", "src/NUL"]
        self.assertEqual(windows_reserved_hits(paths),
                         ["src/CON.cs", "aux/readme.md", "src/com1.txt",
                          "dir./x.cs", "src/NUL"])

    def test_oversized_files(self):
        d = pathlib.Path(tempfile.mkdtemp())
        (d / "big.bin").write_bytes(b"x" * 2048)
        (d / "small.txt").write_bytes(b"x")
        self.assertEqual(oversized_files(d, ["big.bin", "small.txt"], limit=1024),
                         [("big.bin", 2048)])


@unittest.skipUnless(shutil.which("git"), "git not available")
class TempRepoTests(unittest.TestCase):
    def _git(self, d, *args):
        git = shutil.which("git")
        subprocess.run([git, "-C", str(d), *args], check=True,
                       capture_output=True)

    def _repo(self):
        d = pathlib.Path(tempfile.mkdtemp())
        self._git(d, "init", "-q")
        self._git(d, "config", "user.email", "t@t")
        self._git(d, "config", "user.name", "t")
        return d

    def _add(self, d, rel, content=b"x\n"):
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)
        self._git(d, "add", "-f", rel)

    def test_clean_repo_passes(self):
        d = self._repo()
        self._add(d, "src/a.cs")
        lines, failed = check(d)
        self.assertFalse(failed)
        self.assertIn("0 error(s)", lines[-1])

    def test_tracked_generated_and_ignored_fail(self):
        d = self._repo()
        self._add(d, ".gitignore", b"bin/\n*.log\n")
        self._add(d, "bin/a.dll")
        self._add(d, "trace.log")
        lines, failed = check(d)
        self.assertTrue(failed)
        text = "\n".join(lines)
        self.assertIn("ST-GIT-04", text)
        self.assertIn("ST-GIT-05", text)

    def test_hook_without_exec_bit_fails(self):
        d = self._repo()
        self._add(d, ".githooks/pre-commit", b"#!/bin/sh\n")
        lines, failed = check(d)
        self.assertTrue(failed)
        self.assertIn("ST-GIT-07", "\n".join(lines))

    def test_nested_gitignore_is_honored(self):
        d = self._repo()
        self._add(d, "sub/.gitignore", b"ignored.txt\n")
        self._add(d, "sub/ignored.txt")
        lines, failed = check(d)
        self.assertTrue(failed)
        self.assertIn("ST-GIT-05", "\n".join(lines))

    def test_root_travels_as_cwd_never_argv(self):
        # Sonar pythonsecurity:S8705: a CLI-supplied repo root in the
        # git argv is an argument-injection sink. _git must pass the
        # root as cwd only, with fixed literal subcommand args.
        d = self._repo()
        done = subprocess.CompletedProcess([], 0, stdout="")
        with mock.patch.object(check_git_hygiene.subprocess, "run",
                               return_value=done) as run:
            check_git_hygiene._git(d, "ls-files", "-s")
        argv = run.call_args.args[0]
        self.assertNotIn(str(d), argv)
        self.assertNotIn("-C", argv)
        self.assertEqual(run.call_args.kwargs["cwd"], str(d.resolve()))

    def test_not_a_repo_skips(self):
        d = pathlib.Path(tempfile.mkdtemp())
        lines, failed = check(d)
        self.assertFalse(failed)
        self.assertIn("not a git repository", lines[0])


if __name__ == "__main__":
    unittest.main()
