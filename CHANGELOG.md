# Changelog

All notable changes to SlopThreshold. Versions follow the
deprecation policy in [docs/deprecation.md](docs/deprecation.md).

## 2.9.2 (2026-12-30)

- Hooks and install scripts never invoke bare python/python3:
  interpreters are probed (venv and py launcher first), so the
  Windows Microsoft Store stub cannot fail hooks open; bare-python
  zh hook entries are retired on upgrade. `zh update` now warns
  when an older zh shadows the wrapper on PATH.

- `zh msg` grades message files outside the repo read-only, and a
  house commit format can be declared in zh.json
  (`msg.subject_prefix_pattern` / `msg.subject_pattern`) instead of
  failing every commit in repos that will not change format for zh.

- Format failures in diff mode list changed-line diagnostics first
  (capped) and collapse pre-existing diagnostics in touched files
  to a count, instead of drowning new lines in house-style noise.

## 2.9.1 (2026-12-28)

- Doctor no longer fails semi-smelly/non-smelly for absent or stale
  agent wiring; adopt upgrades workflow pins in place, omits the
  frontend job without package.json, and proposes no GitHub workflow
  for Azure DevOps remotes; tsconfig JSONC parses.
- Composite checks surface lint findings; ruff debt has a baseline
  path; missing linters warn loudly; dotnet is found in ~/.dotnet.
- Pin parsing, purge, companion-pin update, python-types detection,
  CODEOWNERS notes, profile v3, semi-smelly negation guidance.
- Generated workflows grade the PR body on every PR event including
  stacked and edited; C# complexity covers multi-line signatures,
  same-line attributes, and switch expressions.

## 2.9.0 (2026-12-28)

Breaking change: `zh pr-description` now fails AI-attribution
footers in PR descriptions by default (it warned in 2.8.0).
Set `"pr_attribution": "warn"` in `zh.json` to downgrade, or
`"allow"` to pass them explicitly.

- Enforcement gaps closed (audit 2026-12-28):
  - The agent Stop hook now blocks. It ran `zh check`, which
    exits 1, and agents treat only exit 2 as blocking. The wiring
    calls the new `zh hook --stop`: exit 2 with findings on
    stderr, once per turn (`stop_hook_active` reports without
    blocking again, so an unfixable finding cannot loop).
    `zh hooks install` and `zh adopt` retire the old command.
  - Pre-push grades the commits being pushed. `zh pr --diff`
    compared the working tree with HEAD, so committed violations
    were reported as pre-existing. The hook now passes the
    remote's commit (or the fork point) as `--base`, and
    `--diff --base <ref>` scopes chars, format, profile and the
    pre-existing downgrade to that range as well. A new
    undeclared import in the range fails `zh deps`.
  - Generated CI runs the gate: a `zh-gate` job runs
    `zh pr --diff` against the PR base or previous push, and the
    Python workflow gains the gitleaks job. `zh adopt --pip`
    workflows pip-install zh instead of calling an absent
    `tools/` folder.
  - `check_git_hygiene.py` ships in the PyPI package, so `zh git`
    runs instead of skipping. In diff scope only touched paths
    fail; other hygiene debt warns.
  - Vendored adopts copy `http_util.py` and `safe_paths.py`, and
    the tag validator finds `tools/GENERALIZED_STYLE_GUIDE.md`,
    so the generated health and tag steps no longer crash.
- Stacked enforcement fixes (review of the enforcement PR):
  pre-push grades the pushed commit in a temporary worktree, so
  an uncommitted fix no longer masks a committed violation and
  unrelated uncommitted work no longer blocks a clean push;
  generated CI on a first push (no previous SHA) grades from the
  fork point or the empty tree, never only the last commit;
  `zh pr-description` fails AI-attribution footers by default
  (`"pr_attribution": "warn"` downgrades, `"allow"` passes),
  after real PR bodies shipped the footer past a warning.
  Review of that stack: the worktree grading resolves zh in the
  real repo (`ZH_TOOLS_ROOT`), so `--pip` adopts no longer skip
  every pre-push check; `node_modules` is linked into the
  worktree (junction on Windows) so eslint/tsc still block;
  creating a branch with no new commits grades an empty range
  instead of failing CI on old debt; an interrupted hook cleans
  its worktree up.
  The hook removes its `node_modules` links before the worktree:
  Git for Windows before 2.54 follows junctions there and would
  have emptied the real folder. A link that cannot be removed
  leaves the worktree in place with a message. A Windows CI job
  covers it on current Git and on 2.53.
- Health/deps diff scoping (consumer feedback 2026-12-27, zh
  2.8.0): on Windows, nested pin-file paths discovered with
  backslash separators made `git show HEAD:<path>` fail, so the
  base read as empty and health graded every pin as changed
  (timing out) while deps admitted every package as new, on a
  diff that touched no manifest. Discovered paths are now
  forward-slash repo paths at every git boundary, and plain
  `zh check --diff` skips health/deps with a named reason when
  no manifest file changed vs HEAD. Explicit `--base` ranges,
  `--full`, staged, and whole-repo runs grade as before.
- `zh arch` namespace-drift extension (opt-in, same declared
  rules): C# global usings (`global using` in code and MSBuild
  `<Using Include>`) now apply to every file in their project
  instead of only the file declaring them; fully-qualified
  references to namespaces declared in the repo
  (`App.Infra.Data.Db`, `global::...`) count as edges even
  without a `using`; framework roots (`Microsoft.*`, `System.*`)
  are never internal namespaces, so a repo declaring
  `Microsoft.EntityFrameworkCore` cannot make framework
  references look internal, while an explicit framework `using`
  is still graded as written. Proven against three old
  monolith-shaped applications before building: namespace graphs
  readable, near-acyclic, real Application-to-Infrastructure
  drift visible in counts (docs/architecture.md).

## 2.8.0 (2026-12-24)

Carries the 2.7.0 whole-fixes set (never published on its own;
see its section below) plus the depth-4 gap closure slices A-P.

- Slice P (consumer feedback 2026-12-24): `zh chars <file>...`
  honors its file arguments instead of scanning the repo;
  `zh check --diff` chars targets changed files only and skips
  with a named reason when nothing changed, so pre-existing
  BOMs/smart quotes in untouched files no longer fail a diff;
  `zh.json` `"message_files"` globs declare localization/message
  files where raw language letters are expected content
  (ST-FMT-15) while invisible/typographic characters still
  error; new `zh pr-description` (in `pr`) flags AI-attribution
  lines in PR descriptions (ST-GIT-10) from a body file, stdin,
  or the GitHub event payload - warn by default,
  `"pr_attribution": "block"` fails them where visible
  attribution is a cost, `"allow"` passes explicitly.
  Convention message files (`Messages*.cs`, `Localization/`,
  `Resources/`, `i18n/`, `locales/`, `.resx`, `.arb`) are
  built-in so the ST-FMT-15 exemption travels with the tool -
  a stealth local-only `zh.json` exemption never reaches CI;
  `"message_files_conventions": false` opts out. CRLF present
  only in the working tree from autocrlf/eol checkout
  conversion of an LF index blob is an info artifact, not a
  finding; CRLF in the index still fails.

Depth-4 gap closure, slices A-O (audit map in
docs/gap-closure.md; A-P merged): A SARIF output, pre-commit provider
manifest, distribution truth (this changelog, deprecation
policy, PyPI counts); B agent-config standing audit; C ACIG
defects plus NuGet/npm/Python package admission; D
cross-workflow trust and server-side gate reality in `zh ci`;
E named type gate across stacks plus `zh sast`; F diff
coverage plus Stryker mutation for .NET/Angular; G
skill-scanner flag packet `zh skill-scan`; H architecture
dependency rules `zh arch`; I EF Core/SQL Server migration
safety `zh migrations`; J hold-the-line gate semantics
`zh gate-semantics`; K resolver binding `zh resolver`; L
test-oracle smells `zh test-oracle` plus flaky lifecycle; M
config lint pack `zh config-lint`; N container/IaC lint
`zh iac`; O final closure audit, JUnit report output
(`zh check --junit`, the Azure/GitLab native test-report
format beside SARIF), and the docs/install.md beta-pin fix
that makes `zh docs-drift` green. New gates are opt-in and
default off for existing adopters. Detail per slice:

- JUnit report output `zh check --junit <path>` (also on
  granular commands and `zh pr`/`zh release`): one testcase
  per check, counts mirror the verdict, warn detail in
  `system-out` (JUnit has no warning state; SARIF keeps the
  level), repo-confined path like `--sarif`. Azure
  `PublishTestResults@2` and GitLab `artifacts:reports:junit`
  ingest it natively; SARIF covers GitHub Code Scanning,
  GitLab Ultimate ingestion and IDE viewers, while Azure
  SARIF stays an extension tab - position and pipeline shapes
  in docs/gap-closure.md, which also maps all fifteen
  depth-4 ranked items to slice/PR/gate and names the
  deliberate exclusions and left-outs (Azure/GitLab native
  security formats, GraphQL/proto diff, DAST) with triggers.
  The pre-existing `zh docs-drift` failure is fixed at the
  source: the install-page beta-pin example now carries the
  current base version, gate unchanged.

- Container/IaC lint `zh iac` (opt-in, in `pr`): Dockerfile
  built-in checks (pinned base reusing the `zh packaging`
  ST-DEP-14 verdict, non-root final stage, no secret
  ENV/ARG literal, no download piped into a shell,
  package-cache cleanup), compose privileged/host
  network/capability and plaintext secret env
  (ST-COMPOSE-01/02/05, `zh-compose-ok` justification),
  Kubernetes privileged/hostNetwork/root/latest-image,
  Terraform/Bicep/ARM public ingress (`0.0.0.0/0`),
  public buckets and unencrypted storage heuristics;
  hadolint (also in `zh lint`), tflint, Checkov and
  Conftest (with a policy directory) run when installed,
  missing tools are named skips, built-in coverage always
  runs; static and offline (docs/iac.md).
- Config lint pack `zh config-lint` (opt-in, in `pr`):
  YAML/JSON/TOML/XML validity (stdlib parsers; PyYAML for
  full YAML syntax when installed, built-in tab/duplicate-key
  checks always), duplicate JSON/YAML keys and YAML tab
  indentation fail, JSONC-by-design files (tsconfig/.vscode)
  graded leniently, XML ENTITY declarations fail; shell
  scripts fail on download-piped-to-shell (ST-CI-04, graded
  with or without ShellCheck) and warn on missing
  `set -euo pipefail` / unquoted variables - ShellCheck when
  installed replaces the built-in shell checks, a missing
  external tool is a named skip, never silent;
  `.editorconfig`/`.gitattributes` sanity warns
  (ST-FMT-16). Extends, never duplicates: actionlint stays
  in `zh lint` (ST-CI-06), zizmor in `zh ci` (ST-CI-12),
  workflow semantics stay with check_ci_config
  (docs/config-lint.md).
- Test-oracle smells `zh test-oracle` (opt-in, in `pr`) plus
  flaky lifecycle in `zh flaky`: assertion-free, empty,
  tautological (`assert True`), snapshot-only, mock-only,
  no-assert async and commented-out assertions in Python
  (AST), C# (`[Fact]`/`[Test]`-family) and TS/JS
  (`it`/`test`) tests warn whole-repo and fail when the diff
  introduces them (ST-TEST-01/ST-TEST-06); separate from
  `zh flaky` because the opt-in and severity differ. Flaky
  quarantine now requires owner + issue link beside reason +
  expiry (ST-TEST-14; expired still fails), recorded flips
  at/past `flips_threshold` (default 3) carry an
  auto-quarantine suggestion, and CI retry counts
  (`max_attempts`, `--reruns`, retry actions) warn as
  masking (docs/test-oracle.md).
- Resolver binding `zh resolver` (opt-in, in `pr`): the
  manifest-to-artifact binding across NuGet, npm and Python,
  static and offline - package source mapping required for
  multi-feed `nuget.config` (ST-DEP-09), cleartext feed
  credentials and plain-http feeds/registries fail,
  `packages.lock.json` present and fresh vs the csproj with
  CI restoring `--locked-mode` (ST-DEP-07), npm
  `package-lock.json` version/root/`resolved`+`integrity`
  binding with `npm ci` in CI (ST-FE-DEP-03), Python
  lockfile/hash binding extending `zh deps` lockfile findings
  in static mode (no `uv` run), `--extra-index-url` fails,
  floating versions warn (ST-BUILD-02); no manifests skips
  with the position (docs/resolver.md).

- Hold-the-line gate semantics `zh gate-semantics` (opt-in,
  in `pr`): every standing suppression (inline, baseline
  counts/entries/health pins, type exemptions) carries a reason
  and an expiry date (`zh-expires: YYYY-MM-DD` inline, `expires`/
  `expiries` in baseline.json); expired fails, missing warns or
  fails per `gate_semantics.missing`. Baseline fingerprints are
  stable over check/file/rule/context - never line numbers or
  volatile text - and `zh baseline add --expires` stamps them.
  `gate_semantics.max_warnings` and per-check `ceilings` cap
  recorded warning debt and only ratchet down vs the base ref
  (docs/gate-semantics.md).

- EF Core/SQL Server migration safety `zh migrations` (opt-in,
  in `pr`): `Migrations/*.cs` `Up` methods and `Migrations/*.sql`
  graded statically - drops/renames, non-nullable `AddColumn`
  without a default, `AlterColumn` narrowing, destructive raw
  `Sql()` and `EnsureDeleted` fail unless the file carries a
  `zh-migration-ack: <reason>` comment; plain `CreateIndex`,
  bulk `DeleteData`/`UpdateData`, raw `Sql()` and production
  `EnsureCreated` warn at file:line. No migrations skips with
  the position; zh never connects to a database
  (docs/migrations.md).

- Architecture dependency rules `zh arch` (opt-in, in `pr`):
  declared `zh.json` `architecture.rules`
  (`{from, deny}` / `{from, allow_only}`) graded on Python AST
  imports, C# `using`/`ProjectReference` and TS/JS imports with
  path-segment/namespace-prefix matching; violations fail at
  file:line, malformed rules fail named, no rules skips with the
  position (ArchUnitNET/import-linter/dependency-cruiser are the
  deeper layer; zh ships no architecture engine,
  docs/architecture.md).

- SARIF output: `zh check --sarif <path>` writes findings as
  SARIF 2.1.0 for GitHub Code Scanning and IDE viewers.
- `.pre-commit-hooks.yaml` provider manifest for the pre-commit
  framework (zh on PATH, pinned).
- This changelog and the deprecation policy; PyPI page rule count
  corrected to 332.
- Agent-config standing audit of committed MCP/hooks/permissions;
  adopt-output fixes (ruff `tests/` ignores, `pip-audit` command).
- `--diff` grades vs `HEAD` by default (explicit `--base` for
  PR ranges); health is cache-only in diff mode and
  deadline-bounded (`ZH_HEALTH_TIMEOUT_SECONDS`); chars never
  fails with empty detail; adopt plan annotates local-only
  (git-excluded) placement per file.
- Wrapper truth: zh.cmd echo no longer breaks on unescaped
  parentheses; doctor/self-install name an older zh shadowing
  the wrapper on PATH; format failures always print detail;
  non-smelly tracked-file guard is case-insensitive.
- Package admission for NuGet/npm: new near-miss package names
  (slopsquat pattern) and npm install scripts piping a download
  into a shell fail `zh deps`, beside the Python gate.
- Cross-workflow trust and gate reality in `zh ci`: privileged
  triggers (`pull_request_target`/`workflow_run`) executing
  downloaded artifacts or event-derived refs with secrets fail;
  `secrets: inherit` to an external reusable workflow fails;
  declared `ci.required_checks` in `zh.json` must match real
  pull_request job names; `continue-on-error` jobs, paths-filtered
  pull_request workflows, and duplicate job names warn.
- Named type gate across stacks: `zh types` also audits .NET
  `AnalysisLevelSecurity`/`Nullable` (ST-DEP-11, ST-BUILD-03) and
  TypeScript/Angular `strict`/`strictTemplates` (ST-FE-NG-01),
  running a declared npm `typecheck` script; explicit disabling
  fails, absence warns.
- Diff coverage gate `zh coverage` (ST-TEST-06): changed lines
  graded against Cobertura/lcov/coverage.py reports, shards
  merged, stale reports fail, absent files count uncovered;
  opt-in, in `zh pr`. Stryker mutation deepened for .NET/Angular:
  config discovered in project folders, run scoped with
  `--mutate` to changed files, only this run's report grades it,
  survived-mutant files named (docs/coverage.md).
- SAST gate `zh sast`: Semgrep CE with committed house rules in
  `check`/`pr`/`release`; CodeQL stays the UAT/Prod deep scan,
  Sonar taint the named compensating control (docs/sast.md).
- Skill-scanner flag packet `zh skill-scan` (opt-in, in
  `release`): dated per-scanner audit record beside SkillSpector
  with Snyk agent-scan as the required pre-publish second opinion,
  stale-audit failure when `auditedAt` predates the fix commit,
  appeal-packet warning on flagged verdicts, trust-boundary
  presence in shipped skills (docs/skill-scanners.md).

## 2.7.0 (never published; folded into 2.8.0)

Whole-fixes release from the all-chats open-issues compilation:
stealth integrity (stealth adopt writes nothing tracked or
build-changing, `--skip-group`, purge cleans leftovers), diff truth
(`--diff`/hooks grade new code, pre-existing failures non-blocking,
health baseline bootstrap), format house style and diagnostics,
semi-smelly coherence (gate files committed or group off,
`update --local` rewrites CI pins, beta pin trap closed), and small
gate items (Arabic punctuation, scanner skip guidance, lint path
detection, `Migrations/` casing).

## 2.6.1 - 2026-12-22

CI findings detail restored (per-file ERROR/WARN lines, not bare
summaries); adopt output reworded descriptive and human-only;
Sonar cache steps removed from CI.

## 2.6.0 - 2026-12-16

Guide 296 to 332 rules, 21 adopt groups; AI attribution trailers;
suppression/baseline governance; docs-drift, licenses, deadcode,
api-diff, complexity, packaging/EOL, flaky and mutation gates
(opt-in, default off); Python floor >=3.11; Angular rules.

## 2.5.0 - 2026-12-14

Python support, pinned Ruff, `zh types`, `zh deps`,
`zh agent-config`, diff-scoped stop hooks, package profiles.

## 2.4.0 - 2026-12-14

Interactive adopt: stealth/minimal/full by
smelly/semi-smelly/non-smelly; checkbox CLI; `--plan` preview.
