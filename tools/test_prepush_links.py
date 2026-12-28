"""Pre-push must never delete the real node_modules.

The hook links node_modules into its grading worktree. Git for Windows
before 2.54 follows junctions in `git worktree remove` and empties
their target, so the links have to go first. Runs the real hook on
Linux and Windows; the simulated class covers that git on Linux."""

import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOOK = ROOT / "packs" / "three-layer-wiring" / ".githooks" / "pre-push"
GIT = shutil.which("git") or "git"
BASH = shutil.which("bash")
# Stands in for zh: 3 when the linked packages are not visible.
STUB_ZH = ('git --version\n'
           'test -f node_modules/pkg/keep.txt || exit 3\n'
           'test -f web/node_modules/pkg/keep.txt || exit 3\n'
           'exit "${STUB_RC:-0}"\n')


@unittest.skipUnless(BASH, "git hooks need bash")
class PrePushLinkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = pathlib.Path(tmp.name).resolve()
        self.repo = self.base / "repo with space"
        self.temp = self.base / "tmp"
        self.temp.mkdir()
        self.env = {**os.environ, "TMPDIR": self.temp.as_posix()}
        self.env.pop("ZH_HOOKS", None)
        self.kept = []
        for folder in ("", "web"):
            self.write(f"{folder}/package.json", "{}\n")
            self.write(f"{folder}/node_modules/pkg/keep.txt", "keep\n")
            self.kept.append(
                self.repo / folder / "node_modules/pkg/keep.txt")
        self.write(".gitignore", "node_modules/\n")
        self.write("scripts/zh.sh", STUB_ZH)
        self.git("init", "-q", "-b", "Dev")
        self.git("add", "-A")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com",
                 "commit", "-qm", "feat: init")
        self.sha = self.git("rev-parse", "HEAD")

    def write(self, rel, text):
        path = self.repo / rel.lstrip("/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def git(self, *args):
        return subprocess.run([GIT, *args], cwd=self.repo, check=True,
                              capture_output=True, text=True).stdout.strip()

    def run_hook(self, **env):
        line = f"refs/heads/Dev {self.sha} refs/heads/Dev {'0' * 40}\n"
        proc = subprocess.run(
            [BASH, HOOK.as_posix(), "origin", "url"], cwd=self.repo,
            env={**self.env, **env}, input=line.encode(),
            capture_output=True, check=False)
        return proc.returncode, (proc.stdout + proc.stderr).decode(
            "utf-8", "replace")

    def assert_packages_kept(self, out):
        for path in self.kept:
            self.assertTrue(path.is_file(), f"{path} was deleted\n{out}")

    def test_packages_survive_passing_and_failing_grades(self):
        for expected in (0, 1):
            with self.subTest(exit=expected):
                code, out = self.run_hook(STUB_RC=str(expected))
                self.assertEqual(code, expected, out)
                # CI names the git it put on PATH; the hook must use it.
                self.assertIn(os.environ.get("ZH_TEST_GIT_VERSION",
                                             "git version"), out)
                self.assert_packages_kept(out)
                self.assertEqual(list(self.temp.iterdir()), [], out)
                self.assertEqual(
                    self.git("worktree", "list", "--porcelain")
                    .count("worktree "), 1)


@unittest.skipIf(os.name == "nt", "simulates Windows; the class above runs there")
class SimulatedOldGitForWindowsTests(PrePushLinkTests):
    """OSTYPE=msys with stub cmd/cygpath, and a git that follows links
    on worktree removal as Git for Windows before 2.54 does."""

    def setUp(self):
        super().setUp()
        stubs = self.base / "stubs"
        stubs.mkdir()
        real_git = shutil.which("git")
        for name, body in {
            "cygpath": 'echo "$2"\n',
            "cmd": ('case "$2" in\n'
                    'mklink) ln -s "$5" "$4" ;;\n'
                    'rmdir) [ -z "${NO_UNLINK:-}" ] && rm "$3" ;;\n'
                    'esac\n'),
            "git": ('if [ "$1 $2" = "worktree remove" ]; then\n'
                    '  find "$4" -name node_modules -type l | '
                    'while read -r l; do\n'
                    '    find "$l/" -mindepth 1 -delete\n'
                    '  done\n'
                    'fi\n'
                    f'exec "{real_git}" "$@"\n'),
        }.items():
            path = stubs / name
            path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
            path.chmod(0o755)
        self.env["PATH"] = f"{stubs}{os.pathsep}{self.env['PATH']}"
        self.env["OSTYPE"] = "msys"

    def test_failed_unlink_leaves_the_worktree_and_says_so(self):
        code, out = self.run_hook(NO_UNLINK="1")
        self.assertEqual(code, 0, out)
        self.assert_packages_kept(out)
        self.assertIn("could not unlink", out)
        self.assertEqual(len(list(self.temp.iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
