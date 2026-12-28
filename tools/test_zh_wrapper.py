"""Coverage for the global zh wrapper: generated delegating script,
self-install/self-uninstall, update isolation, doctor row and
--version source. Unittest style (CI runs unittest)."""

import contextlib
import io
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import zh  # noqa: E402


class _Args:
    force = False
    purge = False
    local = False
    to_version = None


def _fake_exe(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + text, encoding="utf-8", newline="\n")
    path.chmod(0o755)
    return path


class WrapperScriptTests(unittest.TestCase):
    def test_unix_script_delegates_and_guards_loop(self):
        script = zh._wrapper_script_unix("/home/u/.zh/venv/bin/zh",
                                         "/home/u/.zh/version")
        self.assertIn(zh.WRAPPER_MARKER, script)
        self.assertIn(".venv-tools/bin/zh", script)
        self.assertIn("ZH_WRAPPER=1", script)
        self.assertIn("ZH_ANSWERED_BY", script)
        self.assertIn("no repo pin found; using global zh", script)
        self.assertIn("/home/u/.zh/venv/bin/zh", script)
        self.assertIn("exit 2", script)

    def test_windows_script_delegates_and_guards_loop(self):
        script = zh._wrapper_script_windows(
            r"C:\Users\u\.zh\venv\Scripts\zh.exe",
            r"C:\Users\u\.zh\version")
        self.assertIn(zh.WRAPPER_MARKER, script)
        self.assertIn(r".venv-tools\Scripts\zh.exe", script)
        self.assertIn("ZH_WRAPPER", script)
        self.assertIn("ZH_ANSWERED_BY", script)
        self.assertIn("exit /b %ERRORLEVEL%", script)
        self.assertIn("exit /b 2", script)

    def test_wrapper_paths_per_platform(self):
        env = {"LOCALAPPDATA": r"C:\Users\u\AppData\Local"}
        win = zh._wrapper_path(env, windows=True)
        self.assertEqual(win.name, "zh.cmd")
        self.assertIn("WindowsApps", str(win))
        unix = zh._wrapper_path({}, windows=False)
        self.assertEqual(unix.name, "zh")
        self.assertIn(".local", str(unix))
        override = zh._wrapper_path({"ZH_WRAPPER_DIR": "/tmp/bin"},
                                    windows=False)
        self.assertEqual(override, pathlib.Path("/tmp/bin/zh"))

    def test_global_exe_paths(self):
        self.assertEqual(
            zh._global_zh_exe("/home/u/.zh", windows=False),
            pathlib.Path("/home/u/.zh/venv/bin/zh"))
        win = zh._global_zh_exe(r"C:\Users\u\.zh", windows=True)
        self.assertEqual(win.name, "zh.exe")
        self.assertIn("Scripts", str(win))


class ResolutionTests(unittest.TestCase):
    def test_find_repo_zh_walks_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            exe = _fake_exe(root / ".venv-tools" / "bin" / "zh",
                            "echo repo\n")
            deep = root / "a" / "b"
            deep.mkdir(parents=True)
            self.assertEqual(zh._find_repo_zh(deep, windows=False),
                             exe.resolve())

    def test_find_repo_zh_none_outside_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(
                zh._find_repo_zh(pathlib.Path(tmp), windows=False))

    def test_pinned_version_parse(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            self.assertEqual(zh._pinned_zh_version(root), "")
            (root / "requirements-tools.txt").write_text(
                "# pin\nslopthreshold==2.3.2\n", encoding="utf-8")
            self.assertEqual(zh._pinned_zh_version(root), "2.3.2")

    def test_pinned_version_backslash_continuation(self):
        # Hash-pinned shape: the version token must stop at the
        # line-continuation backslash, not read "2.3.2 \".
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "requirements-tools.txt").write_text(
                "slopthreshold==2.3.2 \\\n"
                "    --hash=sha256:aaaa\n", encoding="utf-8")
            self.assertEqual(zh._pinned_zh_version(root), "2.3.2")

    def test_pinned_version_companion_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "requirements-tools.txt").write_text(
                "zheaisnsaabn==2.3.2 \\\n"
                "    --hash=sha256:aaaa\n", encoding="utf-8")
            self.assertEqual(zh._pinned_zh_version(root), "2.3.2")

    def test_pin_line_lookalikes_do_not_match(self):
        self.assertIsNone(zh._pin_line_match("slopthreshold-review==1"))
        self.assertIsNone(zh._pin_line_match("zheaisnsaabn.foo==1"))
        self.assertEqual(
            zh._pin_line_match("slopthreshold==2.3.2 \\"),
            ("slopthreshold", "2.3.2"))


class SelfInstallTests(unittest.TestCase):
    def _env(self, tmp):
        root = pathlib.Path(tmp)
        return {"ZH_HOME": str(root / "zh-home"),
                "ZH_WRAPPER_DIR": str(root / "bin")}

    def test_write_wrapper_and_refuse_clobber(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = self._env(tmp)
            target, error = zh._write_wrapper(env, windows=False)
            self.assertEqual(error, "")
            self.assertTrue(target.is_file())
            self.assertTrue(os.access(target, os.X_OK))
            target.write_text("#!/bin/sh\necho mine\n", encoding="utf-8")
            _target, error = zh._write_wrapper(env, windows=False)
            self.assertIn("not a zh wrapper", error)
            _target, error = zh._write_wrapper(env, windows=False,
                                               force=True)
            self.assertEqual(error, "")
            self.assertIn(zh.WRAPPER_MARKER,
                          target.read_text(encoding="utf-8"))

    def test_self_install_and_uninstall_with_fake_global(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = self._env(tmp)
            home = pathlib.Path(env["ZH_HOME"])
            _fake_exe(home / "venv" / "bin" / "zh",
                      "echo 'zh 9.9.9 (global)'\n")
            with mock.patch.dict(os.environ, env):
                with mock.patch.object(
                        zh, "run",
                        return_value=(0, "zh 9.9.9 (global)")), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(zh.cmd_self_install(_Args()), 0)
                wrapper = pathlib.Path(env["ZH_WRAPPER_DIR"]) / "zh"
                self.assertTrue(wrapper.is_file())
                self.assertEqual(zh._global_zh_version(home), "9.9.9")
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(zh.cmd_self_uninstall(_Args()), 0)
                self.assertFalse(wrapper.exists())
                self.assertTrue(home.is_dir())
                args = _Args()
                args.purge = True
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(zh.cmd_self_uninstall(args), 0)
                self.assertFalse(home.exists())

    def test_update_never_touches_repo_venv(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = self._env(tmp)
            home = pathlib.Path(env["ZH_HOME"])
            _fake_exe(home / "venv" / "bin" / "zh",
                      "echo 'zh 9.9.9 (global)'\n")
            repo = pathlib.Path(tmp) / "repo"
            repo.mkdir()
            (repo / "requirements-tools.txt").write_text(
                "slopthreshold==2.3.2\n", encoding="utf-8")
            calls = []

            def fake_run(cmd, cwd=None):
                calls.append([str(c) for c in cmd])
                return 0, "zh 9.9.9 (global)"

            old_cwd = os.getcwd()
            os.chdir(repo)
            try:
                with mock.patch.dict(os.environ, env), mock.patch.object(zh, "run", fake_run):
                    out = io.StringIO()
                    with contextlib.redirect_stdout(out):
                        self.assertEqual(zh.cmd_update(_Args()), 0)
            finally:
                os.chdir(old_cwd)
            self.assertIn("zh update --local", out.getvalue())
            self.assertIn("2.3.2", out.getvalue())
            for call in calls:
                self.assertNotIn(".venv-tools", " ".join(call))
            pip_calls = [c for c in calls if "install" in c]
            self.assertTrue(pip_calls)
            self.assertIn("--upgrade", pip_calls[0])


@unittest.skipIf(os.name == "nt", "unix wrapper smoke")
class DelegationSmokeTests(unittest.TestCase):
    def test_wrapper_delegates_to_repo_then_global(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            env = {"ZH_HOME": str(root / "zh-home"),
                   "ZH_WRAPPER_DIR": str(root / "bin")}
            home = pathlib.Path(env["ZH_HOME"])
            _fake_exe(home / "venv" / "bin" / "zh",
                      "echo \"global zh $@ $ZH_ANSWERED_BY\"\n")
            (home / "version").parent.mkdir(parents=True, exist_ok=True)
            (home / "version").write_text("9.9.9\n", encoding="utf-8")
            wrapper, error = zh._write_wrapper(env, windows=False)
            self.assertEqual(error, "")
            repo = root / "repo"
            _fake_exe(repo / ".venv-tools" / "bin" / "zh",
                      "echo \"repo zh $@ $ZH_ANSWERED_BY\"\nexit 7\n")
            deep = repo / "src" / "deep"
            deep.mkdir(parents=True)
            proc = subprocess.run([str(wrapper), "doctor"], cwd=deep,
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 7)
            self.assertIn("repo zh doctor repo pin:", proc.stdout)
            outside = root / "outside"
            outside.mkdir()
            proc = subprocess.run([str(wrapper), "--version"],
                                  cwd=outside, capture_output=True,
                                  text=True)
            self.assertEqual(proc.returncode, 0)
            self.assertIn("global zh --version global:", proc.stdout)
            self.assertIn("using global zh 9.9.9", proc.stderr)

    def test_wrapper_bootstrap_bypasses_old_pin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            env = {"ZH_HOME": str(root / "zh-home"),
                   "ZH_WRAPPER_DIR": str(root / "bin")}
            home = pathlib.Path(env["ZH_HOME"])
            _fake_exe(home / "venv" / "bin" / "zh",
                      "echo \"global zh $@\"\n")
            (home / "version").parent.mkdir(parents=True, exist_ok=True)
            (home / "version").write_text("9.9.9\n", encoding="utf-8")
            wrapper, error = zh._write_wrapper(env, windows=False)
            self.assertEqual(error, "")
            repo = root / "repo"
            _fake_exe(repo / ".venv-tools" / "bin" / "zh",
                      "echo \"repo zh $@\"\n")
            (repo / "requirements-tools.txt").write_text(
                "slopthreshold==2.3.2\n", encoding="utf-8")
            for cmd in ("update", "self-install", "--version"):
                proc = subprocess.run([str(wrapper), cmd], cwd=repo,
                                      capture_output=True, text=True)
                self.assertIn(f"global zh {cmd}", proc.stdout)
                self.assertIn("predates", proc.stderr)
            proc = subprocess.run([str(wrapper), "doctor"], cwd=repo,
                                  capture_output=True, text=True)
            self.assertIn("repo zh doctor", proc.stdout)
            (repo / "requirements-tools.txt").write_text(
                "slopthreshold==2.5.0\n", encoding="utf-8")
            proc = subprocess.run([str(wrapper), "--version"], cwd=repo,
                                  capture_output=True, text=True)
            self.assertIn("repo zh --version", proc.stdout)
            # Hash-pinned continuation backslash must not poison
            # the parsed pin version.
            (repo / "requirements-tools.txt").write_text(
                "slopthreshold==2.5.0 \\\n"
                "    --hash=sha256:aaaa\n", encoding="utf-8")
            proc = subprocess.run([str(wrapper), "--version"], cwd=repo,
                                  capture_output=True, text=True)
            self.assertIn("repo zh --version", proc.stdout)

    def test_update_local_vendored_names_readopt_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "tools").mkdir()
            (root / "tools" / "zh.py").write_text("# vendored\n",
                                                 encoding="utf-8")
            err = io.StringIO()
            old_cwd = os.getcwd()
            os.chdir(root)
            try:
                with contextlib.redirect_stderr(err):
                    code = zh.cmd_update_local(_Args())
            finally:
                os.chdir(old_cwd)
            self.assertEqual(code, 2)
            self.assertIn("vendored zh tools", err.getvalue())
            self.assertIn("zh adopt --template", err.getvalue())

    def test_wrapper_missing_global_names_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            env = {"ZH_HOME": str(root / "zh-home"),
                   "ZH_WRAPPER_DIR": str(root / "bin")}
            wrapper, error = zh._write_wrapper(env, windows=False)
            self.assertEqual(error, "")
            proc = subprocess.run([str(wrapper), "doctor"], cwd=root,
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("global fallback missing at", proc.stderr)
            self.assertIn("zh-home", proc.stderr)


class DoctorAndVersionTests(unittest.TestCase):
    def test_doctor_wrapper_row_states(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            env = {"ZH_HOME": str(root / "zh-home"),
                   "ZH_WRAPPER_DIR": str(root / "bin")}
            repo = root / "repo"
            repo.mkdir()
            (repo / "requirements-tools.txt").write_text(
                "slopthreshold==2.3.2\n", encoding="utf-8")
            old_cwd = os.getcwd()
            os.chdir(repo)
            try:
                with mock.patch.dict(os.environ, env), \
                        mock.patch.object(zh, "_zh_path_shadow",
                                          return_value=""):
                    row = zh._doctor_wrapper_row()
                    self.assertEqual(row["status"], "skip")
                    self.assertIn("self-install", row["detail"])
                    zh._write_wrapper(env, windows=False)
                    home = pathlib.Path(env["ZH_HOME"])
                    home.mkdir(parents=True)
                    (home / "version").write_text("9.9.9\n",
                                                  encoding="utf-8")
                    row = zh._doctor_wrapper_row()
                    self.assertEqual(row["status"], "skip")
                    self.assertIn("!= repo pin 2.3.2", row["detail"])
                    (home / "version").write_text("2.3.2\n",
                                                  encoding="utf-8")
                    row = zh._doctor_wrapper_row()
                    self.assertEqual(row["status"], "pass")
            finally:
                os.chdir(old_cwd)

    def test_version_shows_answered_by(self):
        with mock.patch.dict(os.environ,
                             {"ZH_ANSWERED_BY": "repo pin: /x/zh"}):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(zh.cmd_version(_Args()), 0)
            self.assertIn("(repo pin: /x/zh)", out.getvalue())

    def test_main_version_flag(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(zh.main(["--version"]), 0)
        self.assertIn("zh ", out.getvalue())


class UpdateLocalTests(unittest.TestCase):
    def _repo(self, tmp, pin_text, smell=None, global_version="2.4.0"):
        root = pathlib.Path(tmp)
        repo = root / "repo"
        repo.mkdir()
        (repo / "requirements-tools.txt").write_text(pin_text,
                                                     encoding="utf-8")
        if smell:
            (repo / "zh.json").write_text(
                '{"adopt": {"template": "stealth", "smell": "'
                + smell + '", "features": {}}}', encoding="utf-8")
        home = root / "zh-home"
        home.mkdir()
        if global_version:
            (home / "version").write_text(global_version + "\n",
                                          encoding="utf-8")
        env = {"ZH_HOME": str(home),
               "ZH_WRAPPER_DIR": str(root / "bin")}
        return repo, env

    def _run_local(self, repo, env, args, tracked=(), hashes=None):
        calls = []

        def fake_run(cmd, cwd=None):
            calls.append([str(c) for c in cmd])
            if cmd[:2] == ["git", "rev-parse"]:
                return 0, str(repo)
            return 0, ""

        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(zh, "run", fake_run), \
                mock.patch.object(zh, "_tracked_paths",
                                  return_value=set(tracked)), \
                mock.patch.object(zh, "_fetch_pypi_hashes",
                                  return_value=hashes), \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = zh.cmd_update(args)
        return code, out.getvalue(), err.getvalue(), calls

    def test_local_updates_pin_to_global_and_reinstalls(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, env = self._repo(tmp, "slopthreshold==2.3.2\n",
                                   smell="smelly")
            args = _Args()
            args.local = True
            code, out, _err, calls = self._run_local(
                repo, env, args, tracked={"requirements-tools.txt"})
            self.assertEqual(code, 0)
            self.assertEqual(
                (repo / "requirements-tools.txt").read_text(
                    encoding="utf-8"),
                "slopthreshold==2.4.0\n")
            self.assertIn("2.3.2 -> 2.4.0", out)
            self.assertIn("commit the pin diff", out)
            self.assertTrue(any("pip" in " ".join(c) for c in calls))

    def test_local_explicit_to_and_non_smelly_invisible(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, env = self._repo(tmp, "slopthreshold==2.3.2\n",
                                   smell="non-smelly")
            args = _Args()
            args.local = True
            args.to_version = "2.3.1"
            code, out, _err, _calls = self._run_local(repo, env, args)
            self.assertEqual(code, 0)
            self.assertIn("2.3.2 -> 2.3.1", out)
            self.assertIn("stays invisible in git", out)

    def test_local_same_version_noop(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, env = self._repo(tmp, "slopthreshold==2.4.0\n")
            args = _Args()
            args.local = True
            code, out, _err, calls = self._run_local(repo, env, args)
            self.assertEqual(code, 0)
            self.assertIn("already", out)
            self.assertEqual(
                [c for c in calls if "pip" in " ".join(c)], [])

    def test_local_hashed_pin_rewrites_hashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            pin = ("slopthreshold==2.3.2 \\\n"
                   "    --hash=sha256:aaaa \\\n"
                   "    --hash=sha256:bbbb\n"
                   "other==1.0\n")
            repo, env = self._repo(tmp, pin, smell="semi-smelly")
            args = _Args()
            args.local = True
            code, out, _err, _calls = self._run_local(
                repo, env, args, tracked={"requirements-tools.txt"},
                hashes=["cccc", "dddd"])
            self.assertEqual(code, 0)
            text = (repo / "requirements-tools.txt").read_text(
                encoding="utf-8")
            self.assertIn("slopthreshold==2.4.0", text)
            self.assertIn("--hash=sha256:cccc", text)
            self.assertIn("--hash=sha256:dddd", text)
            self.assertNotIn("aaaa", text)
            self.assertIn("other==1.0", text)
            self.assertIn("commit the pin diff", out)

    def test_local_hashed_pin_stops_when_hashes_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            pin = ("slopthreshold==2.3.2 \\\n"
                   "    --hash=sha256:aaaa\n")
            repo, env = self._repo(tmp, pin)
            args = _Args()
            args.local = True
            code, _out, err, _calls = self._run_local(
                repo, env, args, hashes=None)
            self.assertEqual(code, 2)
            self.assertIn("unhashed pin", err)
            self.assertEqual(
                (repo / "requirements-tools.txt").read_text(
                    encoding="utf-8"), pin)

    def test_local_moves_companion_pin_with_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            pin = ("slopthreshold==2.3.2\n"
                   "zheaisnsaabn==2.3.2\n"
                   "other==1.0\n")
            repo, env = self._repo(tmp, pin)
            args = _Args()
            args.local = True
            code, out, _err, _calls = self._run_local(repo, env, args)
            self.assertEqual(code, 0)
            text = (repo / "requirements-tools.txt").read_text(
                encoding="utf-8")
            self.assertIn("slopthreshold==2.4.0", text)
            self.assertIn("zheaisnsaabn==2.4.0", text)
            self.assertIn("other==1.0", text)
            self.assertIn("companion", out)

    def test_local_stale_companion_alone_still_moves(self):
        # slopthreshold already at target beside an old companion
        # is unsatisfiable, not "nothing to do".
        with tempfile.TemporaryDirectory() as tmp:
            pin = ("slopthreshold==2.4.0\n"
                   "zheaisnsaabn==2.3.2\n")
            repo, env = self._repo(tmp, pin)
            args = _Args()
            args.local = True
            code, out, _err, _calls = self._run_local(repo, env, args)
            self.assertEqual(code, 0)
            self.assertNotIn("already", out)
            text = (repo / "requirements-tools.txt").read_text(
                encoding="utf-8")
            self.assertIn("zheaisnsaabn==2.4.0", text)

    def test_local_hashed_companion_gets_own_hashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            pin = ("slopthreshold==2.3.2 \\\n"
                   "    --hash=sha256:aaaa\n"
                   "zheaisnsaabn==2.3.2 \\\n"
                   "    --hash=sha256:bbbb\n")
            repo, env = self._repo(tmp, pin)
            args = _Args()
            args.local = True
            calls = []

            def fake_run(cmd, cwd=None):
                calls.append(cmd)
                if cmd[:2] == ["git", "rev-parse"]:
                    return 0, str(repo)
                return 0, ""

            def fake_hashes(version, package="slopthreshold"):
                return {"slopthreshold": ["cccc"],
                        "zheaisnsaabn": ["dddd"]}[package]

            out = io.StringIO()
            with mock.patch.dict(os.environ, env), \
                    mock.patch.object(zh, "run", fake_run), \
                    mock.patch.object(zh, "_tracked_paths",
                                      return_value=set()), \
                    mock.patch.object(zh, "_fetch_pypi_hashes",
                                      side_effect=fake_hashes), \
                    contextlib.redirect_stdout(out):
                code = zh.cmd_update(args)
            self.assertEqual(code, 0)
            text = (repo / "requirements-tools.txt").read_text(
                encoding="utf-8")
            self.assertIn(
                "slopthreshold==2.4.0 \\\n    --hash=sha256:cccc",
                text)
            self.assertIn(
                "zheaisnsaabn==2.4.0 \\\n    --hash=sha256:dddd",
                text)

    def test_merge_requirements_moves_companion_no_orphan_hash(self):
        existing = (b"slopthreshold==2.3.2 \\\n"
                    b"    --hash=sha256:aaaa\n"
                    b"zheaisnsaabn==2.3.2 \\\n"
                    b"    --hash=sha256:bbbb\n"
                    b"other==1.0 \\\n"
                    b"    --hash=sha256:eeee\n")
        merged, notes = zh._merge_requirements(
            existing, b"slopthreshold==2.4.0\n")
        text = merged.decode()
        self.assertIn("slopthreshold==2.4.0", text)
        self.assertIn("zheaisnsaabn==2.4.0", text)
        self.assertNotIn("aaaa", text)
        self.assertNotIn("bbbb", text)
        self.assertIn("--hash=sha256:eeee", text)
        self.assertTrue(any("companion" in n for n in notes))
        self.assertTrue(any("hash" in n for n in notes))

    def test_local_without_global_version_or_to_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, env = self._repo(tmp, "slopthreshold==2.3.2\n",
                                   global_version=None)
            args = _Args()
            args.local = True
            code, _out, err, _calls = self._run_local(repo, env, args)
            self.assertEqual(code, 2)
            self.assertIn("--to", err)


if __name__ == "__main__":
    unittest.main()
