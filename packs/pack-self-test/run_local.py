#!/usr/bin/env python3
"""Pack self-test runner for the Generalized Style Guide enforcement packs.

Builds scratch projects from the samples in samples/ with the real pack
files copied in, then asserts the expected outcomes:

- violating C# sample fails the build with the mined Sonar/Roslyn codes
- clean C# sample builds with 0 warnings / 0 errors
- NU1903 fires on the vulnerable Newtonsoft.Json 12.0.3 pin
- NU1004 fires when a locked restore sees dependency drift
- bypass-tag validator and health-gate checker unit tests pass
- frontend bad samples fail ESLint/Stylelint with the mapped rules,
  clean samples pass (plus tsc on the clean sample)
- actionlint, hadolint and gitleaks flag the bad fixtures and pass the
  clean ones

The same script runs locally and in CI (.github/workflows/pack-self-test.yml),
so local and CI verdicts cannot drift apart. Exit code 1 when any check
fails. Scratch projects are kept on failure for inspection.

Usage:
  python3 run_local.py [--only id,id] [--keep] [--scratch DIR]
                       [--pack-root DIR] [--list]
"""
import argparse
import hashlib
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request

SELF_DIR = pathlib.Path(__file__).resolve().parent
SAMPLES = SELF_DIR / "samples"

# Downloads are pinned by version AND digest (ST-CI-04): the digest is
# verified before the artifact is extracted or made executable. Tool
# digests are the GitHub release asset digests; the SDK digest is the
# SHA512 Microsoft publishes for the pinned SDK build. Bump the version
# and its digest together.
DOTNET_SDK_VERSION = "10.0.100"
DOTNET_TARBALL_URL = (
    f"https://builds.dotnet.microsoft.com/dotnet/Sdk/{DOTNET_SDK_VERSION}/"
    f"dotnet-sdk-{DOTNET_SDK_VERSION}-linux-x64.tar.gz"
)
DOTNET_TARBALL_SHA512 = (
    "f78dbac30c9af2230d67ff5c224de3a5dbf63f8a78d1c206594dedb80e6909d2cc8a9d865d5105c72c2"
    "fd2aa266fc0c6c77dedac60408cbccf272b116bd11b07"
)
GITLEAKS_VERSION = "8.30.1"
GITLEAKS_SHA256 = "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb"
ACTIONLINT_VERSION = "1.7.12"
ACTIONLINT_SHA256 = "8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8"
HADOLINT_VERSION = "2.15.1"
HADOLINT_SHA256 = "c7187db94eeeeca956519a6af171adc31453941a1e777961f6e680f697c8c507"
GITLEAKS_URL = (
    "https://github.com/gitleaks/gitleaks/releases/download/"
    f"v{GITLEAKS_VERSION}/gitleaks_{GITLEAKS_VERSION}_linux_x64.tar.gz"
)
ACTIONLINT_URL = (
    "https://github.com/rhysd/actionlint/releases/download/"
    f"v{ACTIONLINT_VERSION}/actionlint_{ACTIONLINT_VERSION}_linux_amd64.tar.gz"
)
HADOLINT_URL = (
    "https://github.com/hadolint/hadolint/releases/download/"
    f"v{HADOLINT_VERSION}/hadolint-linux-x86_64"
)


def verify_digest(path, expected, algorithm="sha256"):
    """Raise unless the file at path hashes to the pinned digest."""
    digest = hashlib.new(algorithm)
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    actual = digest.hexdigest()
    if actual != expected:
        raise RuntimeError(
            f"digest mismatch for {path}: expected {algorithm}:{expected}, got {actual}"
        )

REQUIRED_VIOLATING_CODES = ["S2306", "S3776", "S107", "CA1861", "CA2007", "CA1031", "IDE0022"]
EXTRA_VIOLATING_CODES = ["S3358", "IDE0007", "IDE0300", "IDE0161"]


class CheckResult:
    def __init__(self, check_id, title):
        self.id = check_id
        self.title = title
        self.passed = True
        self.details = []

    def fail(self, message):
        self.passed = False
        self.details.append(message)

    def note(self, message):
        self.details.append(message)


def run_cmd(cmd, cwd=None, env=None, timeout=900):
    """Run a command, returning (returncode, combined output)."""
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd) if cwd else None, env=full_env,
            capture_output=True, text=True, timeout=timeout,
        )
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or b"").decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        return -1, out + f"\n[TIMEOUT after {timeout}s: {' '.join(map(str, cmd))}]"
    except FileNotFoundError as exc:
        return -1, f"[command not found: {exc.filename}]"


def tail(text, lines=25):
    rows = text.strip().splitlines()
    return "\n".join(rows[-lines:]) if rows else "(no output)"


def assert_contains(result, output, needles, label):
    missing = [n for n in needles if n not in output]
    if missing:
        result.fail(f"{label}: missing {missing} in output:\n{tail(output, 40)}")
    return not missing


class Runner:
    def __init__(self, pack_root, scratch, keep):
        self.pack_root = pack_root
        self.scratch = scratch
        self.keep = keep
        self.cache = scratch / "cache"
        self.work = scratch / f"run-{time.strftime('%Y%m%d-%H%M%S')}"
        self.dotnet = None
        self.dotnet_env = {}
        self.tools = {}
        self.results = []

    # ---------- environment bootstrap ----------

    def ensure_dotnet(self):
        candidates = []
        on_path = shutil.which("dotnet")
        if on_path:
            candidates.append(pathlib.Path(on_path))
        cached = self.cache / "dotnet" / "dotnet"
        if cached.is_file():
            candidates.append(cached)
        for candidate in candidates:
            rc, out = run_cmd([str(candidate), "--version"], timeout=120)
            version = out.strip().splitlines()[0] if out.strip() else ""
            if rc == 0 and version.startswith("10."):
                self.dotnet = str(candidate)
                break
        if self.dotnet is None:
            dest = self.cache / "dotnet"
            dest.mkdir(parents=True, exist_ok=True)
            tarball = self.cache / "dotnet-sdk.tar.gz"
            print(f"[bootstrap] downloading .NET 10 SDK -> {dest}")
            urllib.request.urlretrieve(DOTNET_TARBALL_URL, tarball)
            verify_digest(tarball, DOTNET_TARBALL_SHA512, algorithm="sha512")
            with tarfile.open(tarball, "r:gz") as tf:
                tf.extractall(dest, filter="data")
            self.dotnet = str(dest / "dotnet")
            rc, out = run_cmd([self.dotnet, "--version"], timeout=120)
            if rc != 0:
                raise RuntimeError(f"downloaded dotnet does not run: {tail(out)}")
        dotnet_root = str(pathlib.Path(self.dotnet).parent)
        self.dotnet_env = {
            "DOTNET_ROOT": dotnet_root,
            "PATH": dotnet_root + os.pathsep + os.environ.get("PATH", ""),
            "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
            "DOTNET_NOLOGO": "1",
            "DOTNET_SKIP_FIRST_TIME_EXPERIENCE": "1",
            "DOTNET_CLI_HOME": str(self.cache / "dotnet-home"),
            "NUGET_PACKAGES": str(self.cache / "nuget-packages"),
            "DOTNET_SYSTEM_GLOBALIZATION_INVARIANT": "1",
        }
        rc, out = run_cmd([self.dotnet, "--version"], env=self.dotnet_env, timeout=120)
        print(f"[bootstrap] dotnet {out.strip()} at {self.dotnet}")

    def ensure_tool(self, name, version, url, sha256, archive_member=None):
        on_path = shutil.which(name)
        if on_path:
            rc, out = run_cmd([on_path, "--version"], timeout=60)
            if version in out:
                self.tools[name] = on_path
                print(f"[bootstrap] {name} {version} from PATH")
                return
        dest_dir = self.cache / "tools"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / name
        if not dest.is_file():
            print(f"[bootstrap] downloading {name} {version}")
            if archive_member:
                archive = dest_dir / f"{name}.tar.gz"
                urllib.request.urlretrieve(url, archive)
                verify_digest(archive, sha256)
                with tarfile.open(archive, "r:gz") as tf:
                    member = tf.getmember(archive_member)
                    src = tf.extractfile(member)
                    dest.write_bytes(src.read())
            else:
                urllib.request.urlretrieve(url, dest)
                verify_digest(dest, sha256)
            dest.chmod(0o755)
        rc, out = run_cmd([str(dest), "--version"], timeout=60)
        if version not in out:
            raise RuntimeError(f"{name} version check failed, expected {version}: {tail(out)}")
        self.tools[name] = str(dest)
        print(f"[bootstrap] {name} {version} at {dest}")

    def ensure_tools(self):
        self.ensure_tool("gitleaks", GITLEAKS_VERSION, GITLEAKS_URL, GITLEAKS_SHA256, archive_member="gitleaks")
        self.ensure_tool("actionlint", ACTIONLINT_VERSION, ACTIONLINT_URL, ACTIONLINT_SHA256, archive_member="actionlint")
        self.ensure_tool("hadolint", HADOLINT_VERSION, HADOLINT_URL, HADOLINT_SHA256)

    # ---------- dotnet helpers ----------

    def make_dotnet_project(self, name, sample_cs, package_versions=None, package_refs=None):
        proj_dir = self.work / name
        proj_dir.mkdir(parents=True, exist_ok=True)
        pack = self.pack_root / "editorconfig-pack"
        for fname in [".editorconfig", "Directory.Build.props", "Directory.Build.targets",
                      "global.json", "nuget.config"]:
            shutil.copy2(pack / fname, proj_dir / fname)
        packages_text = (pack / "Directory.Packages.props").read_text(encoding="utf-8")
        if package_versions:
            items = "".join(
                f'    <PackageVersion Include="{pkg}" Version="{ver}" />\n'
                for pkg, ver in package_versions.items()
            )
            packages_text = packages_text.replace(
                "</Project>", f'  <ItemGroup Label="SelfTest">\n{items}  </ItemGroup>\n</Project>')
        (proj_dir / "Directory.Packages.props").write_text(packages_text, encoding="utf-8")
        refs = ""
        if package_refs:
            refs = "  <ItemGroup>\n" + "".join(
                f'    <PackageReference Include="{pkg}" />\n' for pkg in package_refs
            ) + "  </ItemGroup>\n"
        csproj = (
            '<Project Sdk="Microsoft.NET.Sdk">\n'
            "  <PropertyGroup>\n"
            f"    <AssemblyName>SelfTest.{name}</AssemblyName>\n"
            "    <IsPackable>true</IsPackable>\n"
            "  </PropertyGroup>\n"
            f"{refs}"
            "</Project>\n"
        )
        (proj_dir / f"{name}.csproj").write_text(csproj, encoding="utf-8")
        shutil.copy2(sample_cs, proj_dir / pathlib.Path(sample_cs).name)
        return proj_dir

    def run_dotnet(self, args, cwd, timeout=900):
        return run_cmd([self.dotnet] + args, cwd=cwd, env=self.dotnet_env, timeout=timeout)

    # ---------- checks: dotnet ----------

    def check_dotnet_violating(self):
        result = CheckResult("dotnet-violating", "Violating C# sample fails with mined codes")
        proj = self.make_dotnet_project("Violating", SAMPLES / "dotnet/violating/ViolatingSamples.cs")
        rc, out = self.run_dotnet(["build", "--nologo"], cwd=proj)
        if rc == 0:
            result.fail(f"build unexpectedly succeeded:\n{tail(out)}")
            return result
        found = [c for c in REQUIRED_VIOLATING_CODES + EXTRA_VIOLATING_CODES if re.search(rf"\b{c}\b", out)]
        result.note(f"codes found: {', '.join(found)}")
        assert_contains(result, out, REQUIRED_VIOLATING_CODES, "required violating codes")
        return result

    def check_dotnet_clean(self):
        result = CheckResult("dotnet-clean", "Clean C# sample builds 0 warnings / 0 errors")
        proj = self.make_dotnet_project("Clean", SAMPLES / "dotnet/clean/CleanSamples.cs")
        rc, out = self.run_dotnet(["build", "--nologo"], cwd=proj)
        if rc != 0:
            result.fail(f"clean build failed:\n{tail(out, 60)}")
            return result
        if not re.search(r"\b0 Warning\(s\)", out) or not re.search(r"\b0 Error\(s\)", out):
            result.fail(f"build succeeded but summary is not 0/0:\n{tail(out)}")
        else:
            result.note("build summary: 0 Warning(s), 0 Error(s)")
        return result

    def check_dotnet_nu1903(self):
        result = CheckResult("dotnet-nu1903", "NU1903 fires on Newtonsoft.Json 12.0.3 pin")
        proj = self.make_dotnet_project(
            "Vulnerable", SAMPLES / "dotnet/vulnerable/VulnerableSamples.cs",
            package_versions={"Newtonsoft.Json": "12.0.3"},
            package_refs=["Newtonsoft.Json"],
        )
        rc, out = self.run_dotnet(["restore", "--nologo"], cwd=proj)
        if rc == 0:
            result.fail(f"restore unexpectedly succeeded with vulnerable pin:\n{tail(out)}")
            return result
        assert_contains(result, out, ["NU1903"], "NuGet audit")
        return result

    def check_dotnet_nu1004(self):
        result = CheckResult("dotnet-nu1004", "NU1004 fires on locked-mode drift")
        proj = self.make_dotnet_project("Locked", SAMPLES / "dotnet/clean/CleanSamples.cs")
        rc, out = self.run_dotnet(["restore", "--nologo"], cwd=proj)
        if rc != 0:
            result.fail(f"initial restore failed:\n{tail(out)}")
            return result
        rc, out = self.run_dotnet(["restore", "--locked-mode", "--nologo"], cwd=proj)
        if rc != 0:
            result.fail(f"locked restore failed before drift:\n{tail(out)}")
            return result
        result.note("locked restore passes before drift")
        # Drift: add a package reference without regenerating the lock file.
        csproj = proj / "Locked.csproj"
        text = csproj.read_text(encoding="utf-8").replace(
            "</Project>",
            '  <ItemGroup>\n    <PackageReference Include="Newtonsoft.Json" />\n  </ItemGroup>\n</Project>')
        csproj.write_text(text, encoding="utf-8")
        props = proj / "Directory.Packages.props"
        ptext = props.read_text(encoding="utf-8").replace(
            "</Project>",
            '  <ItemGroup Label="SelfTest">\n'
            '    <PackageVersion Include="Newtonsoft.Json" Version="13.0.3" />\n'
            "  </ItemGroup>\n</Project>")
        props.write_text(ptext, encoding="utf-8")
        rc, out = self.run_dotnet(["restore", "--locked-mode", "--nologo"], cwd=proj)
        if rc == 0:
            result.fail(f"locked restore unexpectedly succeeded after drift:\n{tail(out)}")
            return result
        assert_contains(result, out, ["NU1004"], "locked-mode drift")
        return result

    # ---------- checks: python tools ----------

    def run_unit_tests(self, check_id, title, directory, test_module, min_tests):
        result = CheckResult(check_id, title)
        rc, out = run_cmd(
            [sys.executable, "-m", "unittest", test_module],
            cwd=directory, env={"PYTHONDONTWRITEBYTECODE": "1"}, timeout=300)
        m = re.search(r"Ran (\d+) tests", out)
        count = int(m.group(1)) if m else 0
        result.note(f"ran {count} tests")
        if rc != 0:
            result.fail(f"unit tests failed:\n{tail(out, 40)}")
        elif count < min_tests:
            result.fail(f"only {count} tests ran, expected at least {min_tests} (suite shrank?)")
        return result

    def _tool_dir(self, name):
        # Staging layout keeps tools beside the packs; the StyleGuide repo
        # keeps them in tools/ next to packs/.
        for candidate in (self.pack_root / name, self.pack_root.parent / "tools"):
            if candidate.is_dir():
                return candidate
        return self.pack_root / name

    def check_validator_tests(self):
        return self.run_unit_tests(
            "python-validator-tests", "Bypass-tag validator unit tests pass",
            self._tool_dir("bypass-tag-validator"), "test_validate_guide_tags", 42)

    def check_health_tests(self):
        return self.run_unit_tests(
            "python-health-tests", "Health-gate checker unit tests pass",
            self._tool_dir("health-gate-checker"), "test_check_package_health", 14)

    def check_validator_starters(self):
        result = CheckResult("python-validator-starters", "Project guide starters validate clean")
        validator = self._tool_dir("bypass-tag-validator") / "validate_guide_tags.py"
        generalized = self.pack_root / "generalized-style-guide/STYLE_GUIDE.md"
        if not generalized.is_file():
            generalized = self.pack_root.parent / "docs" / "style-guide.md"
        starters = sorted((self.pack_root / "project-guide-starters").glob("*.md"))
        if not starters:
            result.fail("no starter guides found")
            return result
        for starter in starters:
            rc, out = run_cmd(
                [sys.executable, str(validator), str(starter),
                 "--generalized", str(generalized), "--strict"],
                env={"PYTHONDONTWRITEBYTECODE": "1"}, timeout=120)
            if rc != 0:
                result.fail(f"{starter.name} failed validation:\n{tail(out)}")
            else:
                result.note(f"{starter.name}: {out.strip().splitlines()[-1] if out.strip() else 'ok'}")
        return result

    # ---------- checks: frontend ----------

    def ensure_frontend(self):
        fe_dir = self.cache / "frontend"
        fe_dir.mkdir(parents=True, exist_ok=True)
        pack = self.pack_root / "frontend-lint-pack"
        for fname in ["eslint.config.mjs", "tsconfig.json", "tsconfig.base.json",
                      "tsconfig.app.json", "tsconfig.spec.json",
                      ".stylelintrc.json", ".prettierrc.json", "package.json"]:
            shutil.copy2(pack / fname, fe_dir / fname)
        digest = hashlib.sha256((pack / "package.json").read_bytes()).hexdigest()
        stamp = fe_dir / ".selftest-stamp"
        eslint_bin = fe_dir / "node_modules/.bin/eslint"
        if eslint_bin.is_file() and stamp.is_file() and stamp.read_text().strip() == digest:
            print("[bootstrap] frontend node_modules reused (package.json unchanged)")
        else:
            rc, out = run_cmd(["node", "--version"], timeout=60)
            print(f"[bootstrap] node {out.strip()}; running npm install (first run takes a while)")
            rc, out = run_cmd(
                ["npm", "install", "--no-audit", "--no-fund", "--loglevel=error"],
                cwd=fe_dir, timeout=1800)
            if rc != 0:
                raise RuntimeError(f"npm install failed:\n{tail(out, 60)}")
            stamp.write_text(digest)
        # Sample-side app dependency: the bad sample imports @angular/core
        # like a real Angular workspace. Without it, type-aware rules add
        # no-unsafe-call noise on the unresolved decorators. Major version
        # tracks the pack's angular-eslint pin.
        core_pkg = fe_dir / "node_modules/@angular/core/package.json"
        if not core_pkg.is_file():
            import json
            pack_pkg = json.loads((pack / "package.json").read_text(encoding="utf-8"))
            major = pack_pkg["devDependencies"]["angular-eslint"].split(".")[0]
            rc, out = run_cmd(
                ["npm", "install", "--no-save", "--no-audit", "--no-fund",
                 "--loglevel=error", f"@angular/core@{major}"],
                cwd=fe_dir, timeout=900)
            if rc != 0:
                raise RuntimeError(f"@angular/core install failed:\n{tail(out, 60)}")
            print(f"[bootstrap] @angular/core@{major} installed for samples (--no-save)")
        return fe_dir

    def swap_frontend_src(self, fe_dir, kind):
        src = fe_dir / "src"
        if src.exists():
            shutil.rmtree(src)
        shutil.copytree(SAMPLES / f"frontend/{kind}/src", src)

    def check_frontend_eslint_bad(self):
        result = CheckResult("frontend-eslint-bad", "ESLint flags the bad frontend sample")
        fe_dir = self.ensure_frontend()
        self.swap_frontend_src(fe_dir, "bad")
        rc, out = run_cmd(
            [str(fe_dir / "node_modules/.bin/eslint"), "src/**/*.{ts,html}",
             "--max-warnings=0", "--no-cache"],
            cwd=fe_dir, timeout=900)
        if rc == 0:
            result.fail(f"ESLint unexpectedly passed the bad sample:\n{tail(out)}")
            return result
        assert_contains(result, out, [
            "@typescript-eslint/no-explicit-any",
            "no-restricted-syntax",
            "@angular-eslint/template/prefer-control-flow",
        ], "mapped ESLint rules")
        return result

    def check_frontend_eslint_clean(self):
        result = CheckResult("frontend-eslint-clean", "ESLint passes the clean frontend sample")
        fe_dir = self.ensure_frontend()
        self.swap_frontend_src(fe_dir, "clean")
        rc, out = run_cmd(
            [str(fe_dir / "node_modules/.bin/eslint"), "src/**/*.{ts,html}",
             "--max-warnings=0", "--no-cache"],
            cwd=fe_dir, timeout=900)
        if rc != 0:
            result.fail(f"ESLint failed the clean sample:\n{tail(out, 60)}")
        else:
            result.note("ESLint clean with --max-warnings=0")
        return result

    def check_frontend_stylelint_bad(self):
        result = CheckResult("frontend-stylelint-bad", "Stylelint flags the bad SCSS sample")
        fe_dir = self.ensure_frontend()
        self.swap_frontend_src(fe_dir, "bad")
        rc, out = run_cmd(
            [str(fe_dir / "node_modules/.bin/stylelint"), "src/**/*.scss"],
            cwd=fe_dir, timeout=600)
        if rc == 0:
            result.fail(f"Stylelint unexpectedly passed the bad sample:\n{tail(out)}")
            return result
        assert_contains(result, out, [
            "property-disallowed-list",
            "declaration-no-important",
            "color-no-hex",
        ], "mapped Stylelint rules")
        return result

    def check_frontend_stylelint_clean(self):
        result = CheckResult("frontend-stylelint-clean", "Stylelint passes the clean SCSS sample")
        fe_dir = self.ensure_frontend()
        self.swap_frontend_src(fe_dir, "clean")
        rc, out = run_cmd(
            [str(fe_dir / "node_modules/.bin/stylelint"), "src/**/*.scss"],
            cwd=fe_dir, timeout=600)
        if rc != 0:
            result.fail(f"Stylelint failed the clean sample:\n{tail(out, 60)}")
        else:
            result.note("Stylelint clean")
        return result

    def check_frontend_typecheck_clean(self):
        result = CheckResult("frontend-typecheck-clean", "tsc passes the clean frontend sample")
        fe_dir = self.ensure_frontend()
        self.swap_frontend_src(fe_dir, "clean")
        rc, out = run_cmd(
            [str(fe_dir / "node_modules/.bin/tsc"), "--noEmit", "-p", "tsconfig.app.json"],
            cwd=fe_dir, timeout=600)
        if rc != 0:
            result.fail(f"tsc failed the clean sample:\n{tail(out, 60)}")
        else:
            result.note("tsc --noEmit clean")
        return result

    # ---------- checks: infra linters ----------

    def check_actionlint(self):
        result = CheckResult("infra-actionlint", "actionlint passes the workflow fixtures")
        wf_dir = self.work / "actionlint/.github/workflows"
        wf_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SELF_DIR / ".github/workflows/pack-self-test.yml", wf_dir / "pack-self-test.yml")
        shutil.copy2(self.pack_root / "three-layer-wiring/.github/workflows/quality.yml",
                     wf_dir / "quality.yml")
        # Explicit file arguments: the scratch tree is not a git repository,
        # and actionlint without arguments requires one.
        rc, out = run_cmd(
            [self.tools["actionlint"], str(wf_dir / "pack-self-test.yml"), str(wf_dir / "quality.yml")],
            timeout=300)
        if rc != 0:
            result.fail(f"actionlint reported problems:\n{tail(out, 60)}")
        else:
            result.note("actionlint clean on pack-self-test.yml and quality.yml")
        # S7636 mirror: secrets must never be expanded inside run blocks.
        text = (SELF_DIR / ".github/workflows/pack-self-test.yml").read_text(encoding="utf-8")
        bad_lines = [ln for ln in text.splitlines() if re.search(r"run:.*secrets\.", ln)]
        if bad_lines:
            result.fail(f"secrets expanded in run block (S7636): {bad_lines}")
        return result

    def check_hadolint(self):
        result = CheckResult("infra-hadolint", "hadolint flags bad Dockerfile, passes clean one")
        config = self.pack_root / "three-layer-wiring/.hadolint.yaml"
        bad = SAMPLES / "fixtures/Dockerfile.bad"
        clean = SAMPLES / "fixtures/Dockerfile.clean"
        rc, out = run_cmd([self.tools["hadolint"], "--config", str(config), str(bad)], timeout=120)
        if rc == 0:
            result.fail(f"hadolint unexpectedly passed Dockerfile.bad:\n{tail(out)}")
        else:
            assert_contains(result, out, ["DL3002"], "root-user rule")
        rc, out = run_cmd([self.tools["hadolint"], "--config", str(config), str(clean)], timeout=120)
        if rc != 0:
            result.fail(f"hadolint failed Dockerfile.clean:\n{tail(out)}")
        else:
            result.note("Dockerfile.clean passes")
        return result

    def check_gitleaks(self):
        result = CheckResult("infra-gitleaks", "gitleaks flags secret fixture, passes clean one")
        config = self.pack_root / "three-layer-wiring/.gitleaks.toml"
        bad_dir = self.work / "gitleaks-bad"
        clean_dir = self.work / "gitleaks-clean"
        shutil.copytree(SAMPLES / "fixtures/secret", bad_dir)
        shutil.copytree(SAMPLES / "fixtures/clean-config", clean_dir)
        report = self.work / "gitleaks-bad-report.json"
        rc, out = run_cmd(
            [self.tools["gitleaks"], "detect", "--no-git", "--source", str(bad_dir),
             "--config", str(config), "--redact",
             "--report-format", "json", "--report-path", str(report)],
            timeout=300)
        if rc == 0:
            result.fail(f"gitleaks unexpectedly passed the secret fixture:\n{tail(out)}")
        else:
            found = []
            if report.is_file():
                try:
                    import json
                    found = sorted({f.get("RuleID", "") for f in json.loads(report.read_text())})
                except Exception as exc:
                    result.fail(f"could not parse gitleaks report: {exc}")
            known = [r for r in ["aws-access-token", "github-pat", "generic-api-key"] if r in found]
            if known:
                result.note(f"secret fixture flagged by: {', '.join(known)}")
            else:
                result.fail(f"gitleaks flagged without a known rule id (found {found}):\n{tail(out, 40)}")
        rc, out = run_cmd(
            [self.tools["gitleaks"], "detect", "--no-git", "--source", str(clean_dir),
             "--config", str(config), "--redact"],
            timeout=300)
        if rc != 0:
            result.fail(f"gitleaks failed the clean fixture:\n{tail(out, 40)}")
        else:
            result.note("clean fixture passes")
        return result

    # ---------- orchestration ----------

    def all_checks(self):
        return [
            ("dotnet-violating", self.check_dotnet_violating),
            ("dotnet-clean", self.check_dotnet_clean),
            ("dotnet-nu1903", self.check_dotnet_nu1903),
            ("dotnet-nu1004", self.check_dotnet_nu1004),
            ("python-validator-tests", self.check_validator_tests),
            ("python-health-tests", self.check_health_tests),
            ("python-validator-starters", self.check_validator_starters),
            ("frontend-eslint-bad", self.check_frontend_eslint_bad),
            ("frontend-eslint-clean", self.check_frontend_eslint_clean),
            ("frontend-stylelint-bad", self.check_frontend_stylelint_bad),
            ("frontend-stylelint-clean", self.check_frontend_stylelint_clean),
            ("frontend-typecheck-clean", self.check_frontend_typecheck_clean),
            ("infra-actionlint", self.check_actionlint),
            ("infra-hadolint", self.check_hadolint),
            ("infra-gitleaks", self.check_gitleaks),
        ]

    def run(self, only):
        checks = self.all_checks()
        if only:
            unknown = set(only) - {cid for cid, _ in checks}
            if unknown:
                print(f"unknown check ids: {sorted(unknown)}", file=sys.stderr)
                return 2
            checks = [(cid, fn) for cid, fn in checks if cid in only]
        ids = {cid for cid, _ in checks}
        self.work.mkdir(parents=True, exist_ok=True)
        try:
            if any(cid.startswith("dotnet-") for cid in ids):
                self.ensure_dotnet()
            if any(cid.startswith("infra-") for cid in ids):
                self.ensure_tools()
        except Exception as exc:  # bootstrap failure fails every selected check honestly
            print(f"[bootstrap] FAILED: {exc}", file=sys.stderr)
            return 1
        for cid, fn in checks:
            print(f"\n=== {cid} ===")
            try:
                result = fn()
            except Exception as exc:
                result = CheckResult(cid, cid)
                result.fail(f"runner exception: {exc!r}")
            self.results.append(result)
            status = "PASS" if result.passed else "FAIL"
            print(f"[{status}] {result.title}")
            for detail in result.details:
                print(f"  {detail}")
        print("\n=== summary ===")
        failed = 0
        for result in self.results:
            print(f"  {'PASS' if result.passed else 'FAIL'}  {result.id}")
            failed += 0 if result.passed else 1
        print(f"{len(self.results) - failed}/{len(self.results)} checks passed")
        if failed:
            print(f"scratch kept for inspection: {self.work}")
            return 1
        if not self.keep:
            shutil.rmtree(self.work, ignore_errors=True)
            print("scratch work directory removed (cache kept; pass --keep to retain)")
        else:
            print(f"scratch kept: {self.work}")
        return 0


def find_pack_root(arg):
    candidates = []
    if arg:
        candidates.append(pathlib.Path(arg).expanduser())
    env_root = os.environ.get("PACK_ROOT")
    if env_root:
        candidates.append(pathlib.Path(env_root).expanduser())
    candidates.append(SELF_DIR.parent)
    candidates.append(SELF_DIR)
    for candidate in candidates:
        if (candidate / "editorconfig-pack").is_dir():
            return candidate.resolve()
    return None


def default_scratch():
    env_scratch = os.environ.get("PACK_SELF_TEST_SCRATCH")
    if env_scratch:
        return pathlib.Path(env_scratch).expanduser()
    workspace = pathlib.Path.home() / "workspace"
    if workspace.is_dir():
        return workspace / ".scratch-selftest"
    runner_temp = os.environ.get("RUNNER_TEMP")
    if runner_temp:
        return pathlib.Path(runner_temp) / "pack-self-test"
    return SELF_DIR / ".scratch-selftest"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the style-guide pack self-test.")
    parser.add_argument("--only", help="comma-separated check ids to run (default: all)")
    parser.add_argument("--keep", action="store_true", help="keep scratch work directory on success")
    parser.add_argument("--scratch", help="scratch directory (default: ~/workspace/.scratch-selftest)")
    parser.add_argument("--pack-root", help="directory containing editorconfig-pack/ etc.")
    parser.add_argument("--list", action="store_true", help="list check ids and exit")
    args = parser.parse_args(argv)

    pack_root = find_pack_root(args.pack_root)
    if pack_root is None:
        print("ERROR: could not locate packs (editorconfig-pack/ not found). "
              "Pass --pack-root or set PACK_ROOT.", file=sys.stderr)
        return 2
    scratch = pathlib.Path(args.scratch).expanduser() if args.scratch else default_scratch()
    scratch.mkdir(parents=True, exist_ok=True)
    runner = Runner(pack_root, scratch.resolve(), args.keep)
    if args.list:
        for cid, _ in runner.all_checks():
            print(cid)
        return 0
    print(f"pack root: {pack_root}")
    print(f"scratch:   {scratch.resolve()}")
    only = [s.strip() for s in args.only.split(",") if s.strip()] if args.only else None
    return runner.run(only)


if __name__ == "__main__":
    raise SystemExit(main())
