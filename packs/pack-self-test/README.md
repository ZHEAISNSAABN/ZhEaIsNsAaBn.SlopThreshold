# Pack self-test — Generalized Style Guide v1.1

Regression gate for the enforcement packs in this staging area. It builds
scratch projects from the samples in `samples/` with the **real** pack
files copied in, then asserts the outcomes the packs promise. If a pack
edit silently stops a rule from firing — or starts flagging clean code —
this test fails before the change reaches a project.

One runner serves both environments: `run_local.py` executes every check
locally and in CI (`.github/workflows/pack-self-test.yml` is a thin shell
around it), so local and CI verdicts cannot drift apart.

## What it proves

| Check id | Assertion | Pack surface covered |
|---|---|---|
| `dotnet-violating` | Build **fails**; output contains S2306, S3776, S107, CA1861, CA2007, CA1031, IDE0022 (extras S3358/IDE0007/IDE0300/IDE0161 reported) | `editorconfig-pack` severities + SonarAnalyzer/Meziantou/Roslynator pins, `TreatWarningsAsErrors`, code style in build |
| `dotnet-clean` | Build succeeds with `0 Warning(s)` / `0 Error(s)` | Same pack against code written to the guide (expression bodies, `ConfigureAwait(false)`, specific catch, collection expressions, XML docs, auto-property) |
| `dotnet-nu1903` | Restore fails with NU1903 on Newtonsoft.Json 12.0.3 | ST-DEP-08 NuGet audit (`NuGetAuditMode=all`, NU1903/04 as errors) |
| `dotnet-nu1004` | Locked restore passes, then fails with NU1004 after a package is added without regenerating the lock file | ST-DEP-07 lock files + `--locked-mode` |
| `python-validator-tests` | Bypass-tag validator unit tests pass (42 tests) | `bypass-tag-validator` |
| `python-health-tests` | Health-gate checker unit tests pass (14 tests) | `health-gate-checker` grading (ST-DEP-01..05) |
| `python-validator-starters` | All three project guide starters validate `--strict` clean against the real guide (279 rules) | `project-guide-starters` + generalized guide |
| `frontend-eslint-bad` | ESLint fails with `@typescript-eslint/no-explicit-any`, `no-restricted-syntax` (enum, *Dto, web storage, `@Input`, default export), `@angular-eslint/template/prefer-control-flow` | `frontend-lint-pack` ESLint flat config (ST-FE-TS-02/04/06/08, ST-FE-API-05, ST-FE-NG-04/05) |
| `frontend-eslint-clean` | ESLint passes with `--max-warnings=0` | Same config against guide-clean TS + built-in control-flow template |
| `frontend-stylelint-bad` | Stylelint fails with `property-disallowed-list`, `declaration-no-important`, `color-no-hex` | `.stylelintrc.json` (ST-FE-I18N-02, ST-FE-STYLE-01/03) |
| `frontend-stylelint-clean` | Stylelint passes | Logical properties, `--zh-*` tokens, rem font sizes |
| `frontend-typecheck-clean` | `tsc --noEmit -p tsconfig.app.json` passes | Strict tsconfigs (ST-FE-TS-01) |
| `infra-actionlint` | actionlint passes `pack-self-test.yml` and `quality.yml`; no `secrets.` expansion inside `run:` (S7636 mirror) | `three-layer-wiring` workflow conventions |
| `infra-hadolint` | Bad Dockerfile flagged (DL3002 root user), clean one passes | `.hadolint.yaml` (ST-BUILD-06) |
| `infra-gitleaks` | Secret fixture flagged (aws-access-token, github-pat, generic-api-key), clean fixture passes | `.gitleaks.toml` |

Out of scope on purpose: live health-gate grading against registries and
the SonarQube quality gate stay in `three-layer-wiring`'s `quality.yml`
(they need network tokens and a registered project). This self-test is
deterministic pack regression only.

## Run locally

```text
python3 run_local.py                 # all checks
python3 run_local.py --list          # check ids
python3 run_local.py --only dotnet-violating,dotnet-clean
python3 run_local.py --keep          # retain scratch on success
./run-local.sh --only infra-gitleaks # same, via the shell wrapper
```

Prerequisites: Python 3.10+, Node 24 (frontend checks), internet on first
run (SDK, NuGet, npm and linter downloads). Everything else is
bootstrapped into the scratch cache:

- .NET: uses a .NET 10 SDK from `PATH` when present; otherwise downloads
  the SDK tarball into `<scratch>/cache/dotnet`. NuGet packages and the
  CLI home also live in the cache, so the home directory stays clean.
- Linters: gitleaks 8.30.1, actionlint 1.7.12, hadolint 2.15.1 (same
  pins as `quality.yml`), downloaded into `<scratch>/cache/tools` when
  not already on `PATH` at the pinned version.
- Frontend: `npm install` of the lint pack into `<scratch>/cache/frontend`
  (reused while the pack `package.json` is unchanged), plus
  `@angular/core` at the pack's angular-eslint major via `--no-save` —
  the bad sample imports it like a real Angular workspace, which keeps
  type-aware rules from adding unresolved-import noise.

Scratch defaults to `~/workspace/.scratch-selftest` (CI: `$RUNNER_TEMP`);
override with `--scratch` or `PACK_SELF_TEST_SCRATCH`. Pack location
defaults to the parent of this folder; override with `--pack-root` or
`PACK_ROOT`. On failure the per-run work directory is kept and its path
printed — inspect the scratch project there before touching a pack.

## Run in CI

Copy `.github/workflows/pack-self-test.yml` to the repository root
`.github/workflows/`. The workflow assumes the packs live under
`stack-code-review-install/`; adjust the path prefix (and the
`global-json-file` path) if your layout differs. Actions are pinned by
commit SHA (checkout v7.0.1, setup-dotnet v6.1.0, setup-node v7.1.0),
permissions are least-privilege (`contents: read` on the single job), and
no secrets are needed: restores use nuget.org/npm public feeds only.

Note on actionlint + shellcheck: GitHub-hosted runners preinstall
shellcheck, so actionlint also shellchecks `run:` blocks in CI. Both
workflow fixtures keep their `run:` blocks shellcheck-clean; if you add
shell to a workflow, keep it that way or the `infra-actionlint` check
fails in CI while passing on a machine without shellcheck.

## Samples

`samples/` holds the inputs; the runner copies pack files around them at
run time, so samples never carry their own copies of pack config.

- `samples/dotnet/violating/ViolatingSamples.cs` — one member per mined
  rule (file name matches the type: Meziantou MA0048 is part of the pack).
- `samples/dotnet/clean/CleanSamples.cs` — guide-clean library code.
- `samples/dotnet/vulnerable/VulnerableSamples.cs` — built against the
  Newtonsoft.Json 12.0.3 pin the runner injects.
- `samples/frontend/bad|clean/src/` — `main.ts`, template, SCSS per side.
- `samples/fixtures/` — `Dockerfile.bad|clean`, `secret/config.txt`
  (fake but rule-shaped credentials; the AWS key uses the base32
  `[A-Z2-7]` suffix gitleaks 8.30 requires), `clean-config/config.txt`.

When a check fails, fix the sample only if the sample is wrong. A pack
change that breaks a check is the self-test doing its job — fix the pack
(or record an OVERRIDE/BYPASS decision in the project guide), never
weaken the assertion to go green.

## Version pins

Pack version tracks the guide: v1.1 (2026-12-02). Analyzer pins live in
`editorconfig-pack/Directory.Packages.props`, frontend pins in
`frontend-lint-pack/package.json`, linter pins in `run_local.py` (mirroring
`three-layer-wiring/.github/workflows/quality.yml`). Re-check quarterly
with the health gate (ST-DEP-05); a pin bump that changes rule behavior
should show up here first.
