# Mutation testing + SBOM (Stryker.NET + CycloneDX)

Two release-quality mechanisms from the Generalized Style Guide, wired as
copy-in files: **mutation testing** grades whether tests actually catch
behaviour changes, and an **SBOM** records exactly which dependencies a
release shipped.

## Guide rules implemented

| Rule | Text (abridged) | Where it lands |
| --- | --- | --- |
| **SG-TEST-11 [DEFAULT]** | "Mutation testing (Stryker.NET) grades test quality on critical paths: diff-scoped runs on pull requests, full runs nightly. Surviving mutants on auth, money or access-control paths become tests; 100% is not the target." | `stryker-config.json` (`mutate` scopes to critical-path folders), `mutation.yml` PR job (`--since` diff run) + nightly job (full run) |
| **SG-TEST-07 [REQUIRED]** | Behaviour-preserving refactor protocol includes a mutation check: "every mutant must fail a test", repeated after the refactor. | Stricter than the standing gate — run scoped with `-b 100` (see "Refactor protocol" below) |
| **SG-TEST-06 [REQUIRED]** / **SG-GATE-01 [REQUIRED]** | Coverage on new code at least 80% as a floor; quality gate on new code: coverage at least 80%. | Mutation `thresholds.break = 80` mirrors the 80% floor for changed/critical code |
| **SG-DEP-10 [DEFAULT]** | "Releases generate an SBOM (CycloneDX or SPDX) from the locked dependency graph and keep it with the release artifacts." | `sbom.yml`: CycloneDX JSON generated on release, uploaded as workflow artifact and attached to the GitHub release |
| **SG-DEP-07 [REQUIRED]** | Commit `packages.lock.json`; CI restores with `--locked-mode`. | Both workflows restore locked first; CycloneDX reuses that restore (`-dpr`) so the SBOM describes the locked graph, not a fresh resolution |
| **SG-BUILD-02 [REQUIRED]** | Exact version pins; no floating versions. | Tool versions pinned (`dotnet-stryker 5.2.0`, `CycloneDX 6.3.2`); every action SHA-pinned |
| **SG-DEP-04 [DEFAULT]** | Every pin carries evidence: checked date, last release, licence. | Evidence comments beside each pin in the workflows |

## Files

| File | Copy to | Purpose |
| --- | --- | --- |
| `stryker-config.json` | test project folder (e.g. `tests/YourProject.Tests/`) | Stryker.NET configuration: thresholds, reporters, critical-path scope, diff (`since`) settings |
| `.github/workflows/mutation.yml` | `.github/workflows/` | PR diff-mode mutation run + nightly full run; uploads the HTML report artifact |
| `.github/workflows/sbom.yml` | `.github/workflows/` | CycloneDX SBOM on release; workflow artifact + release asset |

## Thresholds: why 90 / 80 / 80

Stryker scores a run as *killed ÷ (killed + survived + no-coverage)* mutants
and compares it to three thresholds: `high` (good), `low` (acceptable floor)
and `break` (below this, Stryker exits non-zero and the job fails).

- **`break: 80`** — the same 80% floor SG-TEST-06 / SG-GATE-01 set for new
  code, applied to mutation score on the code in scope. On a PR the scope is
  the diff, so the gate judges new/changed code exactly like the coverage
  gate does.
- **`low: 80`** — below 80 the report shows red even before the break check.
- **`high: 90`** — "good" starts at 90, deliberately not 100: SG-TEST-11 says
  100% is not the target. Equivalent mutants and untestable defensive code
  make a standing 100% gate noise, not signal.

The one place 100% *is* required is the SG-TEST-07 refactor protocol
("every mutant must fail a test") — that is a scoped, temporary bar, not the
standing gate. See "Refactor protocol" below.

Adopting on a codebase whose critical paths currently score below 80? Start
with `break` at today's score (rounded down), keep `high`/`low` as shipped,
and ratchet `break` up as surviving mutants become tests. Record the starting
point and the ratchet in the project guide — a lowered `break` without a
note is a silent gate weakening.

## Scope: critical paths only

`mutate` in `stryker-config.json` includes only critical-path folders
(`Auth`, `Authorization`, `AccessControl`, `Money`, `Billing`, `Payments`)
and excludes generated code, EF migrations and build output. Edit the
include globs to match your folders. To mutate the whole project instead,
delete the include patterns and keep the `!` exclusions — expect longer runs
and a lower starting score, and re-tune `break` per the ratchet note above.

`ignore-methods` skips mutations inside logging calls (`*Log`,
`Console.Write*`): a mutant that only changes a log message rarely deserves a
test, and SG-TEST-11 spends the budget on auth/money/access-control
behaviour. Extend the list sparingly and with a reason in the project guide.

## Adoption

### Mutation testing

1. Copy `stryker-config.json` into the test project folder and
   `mutation.yml` into `.github/workflows/`.
2. In `stryker-config.json` set:
   - `solution` — path to the solution, relative to the test project folder
     (`.sln`, `.slnx` and `.slnf` all work);
   - `project` — the project-under-test **file name** (e.g.
     `YourProject.csproj`), not a path. Required when the test project
     references more than one project;
   - `test-projects` — the test project path(s), relative to the folder
     Stryker runs from. With a single test project, run Stryker from that
     test project's folder (the shipped value is the bare file name). With
     several test projects covering one project under test, list them all
     here (paths relative to the project-under-test folder) and run Stryker
     from that folder instead (Stryker's documented layout) — adjust
     `TEST_PROJECT_DIR` in `mutation.yml` to that folder;
   - `mutate` — your critical-path folders;
   - `since.target` — your integration branch (`Dev` in the Dev → UAT → Prod
     flow). The PR job overrides this with the merge-base SHA of the PR's
     base branch, so the config value is the local-run default.
3. In `mutation.yml` set `TEST_PROJECT_DIR` and `SOLUTION_PATH`.
4. Make the PR job a required status check once its first runs are stable.
   Until then it reports without blocking merges.

Local runs (from the test project folder):

```bash
dotnet tool install --global dotnet-stryker --version 5.2.0

# Full run on the configured critical paths
dotnet stryker --output StrykerOutput

# Diff-scoped run against your integration branch (what the PR job does,
# with the merge-base SHA as target)
dotnet stryker --since:Dev --output StrykerOutput
dotnet stryker --since:$(git merge-base HEAD origin/Dev) --output StrykerOutput

# Nightly-equivalent run (Advanced mutations)
dotnet stryker --mutation-level Advanced --output StrykerOutput
```

Open `StrykerOutput/reports/mutation-report.html` for the HTML report;
`mutation-report.json` and `mutation-report.md` sit beside it. Stryker exits
non-zero when the score is below `thresholds.break` — locally and in CI the
same config decides.

Notes on `--since`: it needs real git history for the diff target, which is
why the PR job checks out with `fetch-depth: 0` and fetches the base branch.
A shallow clone makes `--since` fail or silently scope wrong. The target
must be a full commit SHA or a local branch name: on Stryker 5.2.0, `HEAD`
and remote-tracking refs such as `origin/Dev` fail with "No branch or tag or
commit found" (verified), which is why the PR job passes the merge-base SHA.
Mutants outside the diff are reported as Ignored, so the score judges the
changed area only. The PR job is also path-filtered to
`*.cs`/`*.csproj`/config changes so docs-only PRs do not start a mutation
run with an empty diff.

### Refactor protocol (SG-TEST-07)

Before and after a behaviour-preserving refactor, every mutant in the
refactored code must fail a test. Scope the run to the refactored files and
raise the bar to 100 for that run only:

```bash
dotnet stryker -m "**/RefactoredFile.cs" -b 100 --threshold-low 100 --threshold-high 100
```

A surviving mutant here means a characterization test is missing — write it
against today's behaviour (fix the test, not the code), commit tests alone,
green, then refactor. The one legitimate exception is a proven equivalent
mutant (the mutation cannot change observable behaviour — e.g. `<= 1` vs
`< 1` where both branches return the same value at the boundary): prove the
equivalence, note it in the PR, and proceed; do not contort a test to kill
it.

### Triaging surviving mutants

- **Auth / money / access-control survivor** → write the test that kills it.
  This is the SG-TEST-11 loop; the nightly report is the backlog.
- **Equivalent mutant** (the mutation cannot change observable behaviour) →
  leave the code, note it in the PR or project guide. Do not widen
  assertions or add sleeps to kill it (SG-TEST-14).
- **NoCoverage mutant** → the code is untested, not just weakly tested.
  Treat it as a coverage gap first (SG-TEST-06).
- **Timeout mutant** → usually an infinite-loop mutation; it counts as
  killed. A cluster of timeouts suggests a test that hangs instead of
  failing — fix the test.

### SBOM

1. Copy `sbom.yml` into `.github/workflows/` and set `SOLUTION_PATH`.
2. Prerequisite: SG-DEP-07 lock files (`RestorePackagesWithLockFile` +
   committed `packages.lock.json`). The workflow restores with
   `--locked-mode`, then runs CycloneDX with `--disable-package-restore`
   (`-dpr`) so the SBOM is built from the locked restore assets
   (`project.assets.json`) instead of a fresh, possibly drifted resolution.
3. On `release: published` the SBOM is generated, validated (parses as
   CycloneDX JSON with at least one component — an empty SBOM fails the
   job), uploaded as a workflow artifact (`sbom-<version>`, 90-day
   retention) and attached to the GitHub release as
   `sbom-<version>.cdx.json` via `gh release upload` (preinstalled on
   runners; no third-party release action). Manual `workflow_dispatch` runs
   produce the artifact only.
4. Test projects are excluded (`-t`): the release SBOM covers shipped code.
   Drop `-t` if your consumers want the full graph including test-only
   dependencies.

Local run (mirrors the workflow):

```bash
dotnet restore YourSolution.sln --locked-mode
dotnet tool install --global CycloneDX --version 6.3.2
dotnet CycloneDX YourSolution.sln -o sbom -F Json -fn bom.json -t -dpr -c Release -sv 1.0.0
```

CLI note (CycloneDX 6.x): `--json` is deprecated; `-F Json`
(`--output-format Json`) is the current form. The default spec version is
CycloneDX 1.7; pin `-spv` if a consumer needs an older spec. SG-DEP-10 also
allows SPDX — CycloneDX is the choice here because the .NET tool reads the
locked NuGet graph directly.

Permissions: the generate job is read-only; only the attach job gets
`contents: write`, and only on release events. Secrets reach steps through
`env:` only, matching the house CI convention.

## Verification

Verified 2026-12-02 on .NET SDK 10.0.404 with `dotnet-stryker 5.2.0` and
`CycloneDX 6.3.2` against a scratch solution (money + auth code, NUnit
tests, one deliberately weak test area):

- **SBOM** — locked restore (`--locked-mode`) then
  `dotnet CycloneDX Verify.slnx -o sbom -F Json -fn bom.json -t -dpr -c Release -sv 1.0.0`
  produced CycloneDX 1.7 JSON; the workflow's validation check passed
  (parses, `bomFormat=CycloneDX`, 1 component: `Newtonsoft.Json 13.0.3` with
  purl, metadata version `1.0.0`). The same run without `-t` listed 15
  components including NUnit/Test.Sdk, confirming `-t` excludes test-only
  dependencies.
- **Stryker** — real runs from the test project folder with the shipped
  config (only `solution`/`project`/`test-projects` path values adapted to
  the scratch layout; thresholds, `mutate` globs, reporters and `since`
  settings unchanged):
  - Full run (Standard): 34 mutants created, 20 killed, 5 survived,
    4 NoCoverage — score **68.97%**, below `break: 80`, exit code 2. Every
    survivor was in the deliberately weak shipping tests; the auth and
    discount code scored 100% of tested mutants. HTML, JSON and Markdown
    reports were generated under `StrykerOutput/reports/`.
  - After the surviving mutants became tests (SG-TEST-11 loop): **96.55%**,
    exit 0. The single remaining survivor is a proven equivalent mutant
    (`weightKg < 1m` vs `<= 1m` — both branches return 5 at the boundary),
    which is exactly why SG-TEST-11 does not target 100%.
  - Nightly command (`--mutation-level Advanced`): 96.55%, exit 0 (this
    codebase has no regex/math/string-method mutations for Advanced to add).
  - Diff mode (`--since:<merge-base SHA>` and `--since:Dev` after adding a
    method + tests): 100% over the changed area; mutants in unchanged files
    reported Ignored. `--since:HEAD` and `--since:origin/Dev` fail target
    resolution on 5.2.0 — hence the merge-base SHA in `mutation.yml`.
  - Refactor-protocol bar (`-m "**/ShippingCalculator.cs" -b 100`): 90%,
    exit 2 — the 100 bar catches even the equivalent mutant, for explicit
    triage.
  - Sandbox quirk: VSTest's test host could not connect until
    `DOTNET_SYSTEM_NET_DISABLEIPV6=1` was set (the sandbox egress proxy
    intercepts .NET dual-mode IPv6 loopback connects). GitHub-hosted
    runners do not need this; it is not in the shipped workflows.
- **Workflows** — `actionlint` 1.7.12 reports 0 errors on both files
  (shellcheck/pyflakes rules inactive in the sandbox); both parse as YAML;
  `stryker-config.json` parses as JSON and loads in Stryker 5.2.0 (all runs
  above used it).

Not verified: a live GitHub Actions run (no repo to push to from staging),
the `gh release upload` step against a real release, and mutation runs on a
large codebase (runtime and `concurrency` tuning are workload-dependent).
