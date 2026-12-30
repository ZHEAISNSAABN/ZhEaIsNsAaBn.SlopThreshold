# Adopt SlopThreshold in a repo

Adoption means your repo enforces the guide automatically: packs in
the editor, hooks at commit time, gates in CI. The review skill then
only judges what is left.

## 1. Install the tools

```bash
pipx run slopthreshold self-install
# or: py -m pip install --user slopthreshold && zh self-install
zh doctor
```

`zh self-install` puts the delegating `zh` wrapper on PATH with a
global fallback in `~/.zh`; inside a pinned repo the repo's
`.venv-tools` version answers, so plain `zh` is all you type.
`zh adopt` installs the wrapper too if it is missing (per-user,
never committed, safe for non-smelly adoption). `zh update`
refreshes the global fallback only; the local version never moves
on its own — `zh update --local` (optionally `--to X.Y.Z`) moves
the repo pin explicitly and reinstalls `.venv-tools`. `zh doctor` checks your
environment, including wrapper presence and global-vs-pin drift,
and tells you what is missing.

## 2. Adopt

Pick the shape that matches your repo:

```bash
zh adopt app        # a .NET application
zh adopt library    # a .NET library
zh adopt frontend   # a web frontend
zh adopt python     # a Python repo
```

With no recorded preferences and no `--template`/`--smell`, a bare
`zh adopt` opens the interactive checkbox editor on a TTY; without
a TTY (or with `--plan`) it uses the safe default **stealth x
non-smelly** — nothing committed — and says so in the plan. It
never defaults to committing artifacts into a shared repo; choose
explicitly with `--template`/`--smell` for anything visible.

With no kind, adopt detects: a repo with `pyproject.toml` /
`requirements*.txt` / `setup.py`, mostly `.py` files and no
`.sln`/`.csproj` adopts as **python**. Python adoption writes a
universal+Python `.editorconfig` (no .NET analyzer severities),
`ruff.toml`, the Python style-guide starter and a Python quality
workflow (ruff + mypy + unittest) — never `Directory.*`,
`global.json` or `nuget.config`. Templates and smell levels work
the same. In a Python repo `zh check` grades CI on ruff+tests
presence, `drift` skips with a reason when Sonar is absent, and
`zh doctor` reports the detected stack.

Python repos also get a type gate, `zh types` (in `check`, `pr`
and `release`; it skips with a reason when no Python project is
detected, including in a monorepo where it targets the Python
subroot). The default checker is **mypy**: zh ships pip-only, and
mypy installs from PyPI beside it, supports `warn_unused_ignores`
and per-invocation strict flags, and takes plugins — pyright's
distribution needs Node, which a pip-only tool cannot assume. A
project that already configures pyright (`pyrightconfig.json` or
`[tool.pyright]`) and has it installed gets pyright instead; an
existing mypy config (`mypy.ini`, `.mypy.ini`, `[tool.mypy]`) is
respected as-is. The whole Python root runs under the project
config, and `.py` files changed vs the base ref additionally run
strict (`mypy --strict`, unused ignores included). A bare
`# type: ignore` without an error code on a changed line fails.
Legacy modules can be exempted from the strict pass only via
`.slopthreshold/type-exemptions.txt` (one path per line, a
`# reason` comment required); the list is a ratchet — growth vs
the base ref fails, shrinking passes. A publishable package
missing `py.typed` is a note, and a failure only for a declared
library (`"kind": "library"` in `zh.json` or a
`[tool.slopthreshold]` marker). Adopt writes `mypy.ini` only when
no checker config exists, plus the exemptions starter, under the
`python-types` feature group (minimal/full templates; existing
adopters get it as a pending decision, default off; semi-smelly
commits both files because CI and the ratchet need them tracked,
non-smelly keeps them local). The generated Python workflow
installs mypy pinned and runs the gate against the PR base.

Python repos also get a dependency-truth gate, `zh deps` (in
`check`, `pr` and `release`; it skips with a reason when no Python
project is detected, and targets the Python subroot in a monorepo).
Declared dependencies must match imported ones: when **deptry** is
installed it runs in the Python root (DEP001–004, including
transitive-only imports); otherwise built-in checks parse imports
and compare them against `pyproject.toml` `[project]` dependencies
and dependency-groups plus `requirements*.txt`, with the common
import-name mapping (`yaml`→PyYAML, `PIL`→Pillow,
`sklearn`→scikit-learn, …). Imported-but-undeclared and
dev-group dependencies imported in shipped code fail;
declared-but-never-imported only warns in the detail, because
entry-point/plugin/CLI dependencies are legitimate false
positives — and the built-in path states its limit: transitive-only
imports need deptry. The lockfile must be fresh: `uv.lock` is
verified with `uv lock --check` when uv is installed (noted as
unverified when it is not), a fully pinned `requirements.txt`
counts as lockfile-equivalent, and no lockfile at all fails for an
app while staying a note for a library (kind from `zh.json`
`"kind"`, else a publishable `[project]` name means library).
Packages **added in the diff** face an anti-slopsquatting gate:
a near-name of a popular package (embedded top-PyPI list;
Damerau-Levenshtein distance 1 — `reqeusts` — or a digit
prefix/suffix trick fails, distance 2 warns) and a missing purpose
comment in the manifest both fail, so whoever adds a dependency
says why, in the diff. Existence on PyPI is checked only with
`ZH_ONLINE=1` or `--online`; the default gate is deterministic and
offline and says existence is unverified. Vulnerability audit is
CI's job: the generated Python workflow runs **pip-audit** pinned
on every PR, and adopt (full template, `ci-workflows` group —
skipped under semi/non-smelly like every GitHub-only group) also
writes a weekly scheduled `deps-audit.yml`, because new CVEs land
against unchanged code between PRs. `zh doctor` reports
deptry/pip-audit presence and lockfile state.

Every repo also gets an agent-config security gate, `zh agent-config`
(in `check`, `pr` and `release`, all stacks; it skips with a reason
when no agent config is present). Agent instruction and config files
are executable surface — an agent obeys `AGENTS.md`/`CLAUDE.md`,
launches `.mcp.json` servers, runs hooks and honors permission
allowlists — so a change to them is reviewed like code. Two findings
**fail**: invisible Unicode in agent config, root instruction files
and `skills/**/SKILL.md` (zero-widths U+200B–200F, bidi controls
U+202A–202E/U+2066–2069, word joiner and invisible operators
U+2060–2064, soft hyphen U+00AD, variation selectors U+FE00–FE0F,
tag characters U+E0000–E007F, and U+FEFF anywhere but a leading BOM;
reported as `file:line` + codepoint, with `chars_allow` globs in
`zh.json` as the file-level escape) and instruction-like HTML
comments in those files outside managed `zh-hooks` blocks. Three
changes **warn by name** in the detail instead of failing — MCP
servers added/changed/removed in `.mcp.json` (name plus
command/args/URL), hook files changed (`.githooks/`,
`.claude/settings.json`, `.codex/hooks.json`, `.cursor/hooks.json`),
and permission widening (new `permissions.allow` entries,
auto-approval modes/flags, weakened Codex approval/sandbox settings)
— because the gate cannot see the owner approval that CODEOWNERS
forces, and a permanent red would block legitimate owner-approved
changes forever. The warning names the change so review cannot miss
it. `docs/**` is not loaded as agent instructions and stays out of
scope unless `zh.json` sets `"agent_config_include_docs": true`.
The adopt `codeowners` group (full template) now covers the agent
surface too — `/AGENTS.md`, `/CLAUDE.md`, `/.mcp.json`, `/.claude/`,
`/.codex/`, `/.cursor/rules/` beside workflows, hooks and gate
wiring. Existing adopters keep their recorded decision (the group
was already decided; the new paths ride it), and re-running
`zh adopt` updates the managed CODEOWNERS block in place. The gate
also audits what is committed now, not only the diff: an MCP server
piping a download into a shell, a literal secret in MCP `env`,
unscoped `Bash(*)` or committed `bypassPermissions`, a hook piping
a download into a shell, and invalid MCP/settings JSON fail;
unpinned `npx`/`uvx` servers, plain-http MCP URLs, shell-command
servers, `enableAllProjectMcpServers`, and committed Codex
approval/sandbox disabling warn by name. `zh doctor`
reports the agent-config files found and whether CODEOWNERS covers
the agent paths.

Every repo also gets suppression governance, `zh suppressions`
(in `check`, `pr` and `release`, all stacks; no adopt group and no
files written, so existing adopters gain it on update with no
pending decision - diff-scoping means only their next unjustified
suppression fails, never legacy debt). A suppression the diff
introduces must name the rule(s) it silences and carry a
justification on the same line or in the comment directly above:
coded `noqa` / `type: ignore` / `pyright: ignore`, `#pragma warning
disable CSxxxx`, `eslint-disable` / `stylelint-disable` with rule
names, `@ts-ignore` / `@ts-expect-error` and `NOSONAR` with a
reason, `SuppressMessage` with its `Justification`. Blanket forms
fail outright - uncoded `noqa` or `type: ignore`, `#pragma warning
disable` with codes omitted, rule-less `eslint-disable`, `@ts-nocheck`,
file-level `mypy: ignore-errors` - because they silence rules
nobody has seen yet. A one-word reason ("legacy") is not a reason.
The debt registers follow the same discipline: tracked
`baseline.json` counts may shrink freely, growth needs a
`"reasons"` entry per grown check (adopt writes the adopt-time
reasons; a purely local untracked baseline is machinery and is not
graded). Debt can be refined per file and rule with optional
`"entries"` (`check`/`file`/`rule`/`count`/`reason` beside
`"counts"`; old baseline files parse unchanged) so grandfathered
debt cannot move between files - each new or grown entry needs its
own reason. `zh baseline` shows counts and entries and validates
shape; `zh baseline add <check> <file> <rule> <count> --reason
"..."` records one entry, and type-exemption entries need a reason and only shrink
(graded by `zh types` in Python repos, by `zh suppressions`
otherwise - one reporter, same rule). `zh doctor` reports the
baseline/exemption state.

Every repo also gets the docs-drift gate, `zh docs-drift` (in
`check` and `pr`; no adopt group, no files written): mechanically
checkable README/docs claims - guide rule count, `VERSION` stamps
and install pins, `zh` subcommand names, adopt `--template`/`--smell`
values - must match reality (ST-GATE-08). Count/version/unknown
mismatches fail; an undocumented command warns only in the zh repository itself, never for adopters.

The adopted `ruff.toml` pins an **explicit rule selection** (E/F
basics, complexity caps, B, SIM, S, ASYNC, DTZ, PTH, TC, PT, UP,
RUF, I) — never `ALL` and never Ruff's defaults, which widened
from 59 to 413 rules in Ruff 0.16 and would silently change the
gate on upgrade. Keep the Ruff version identical everywhere it
runs — lockfile, pre-commit and CI pin the same version (pin
parity) and bump them together. Test files keep unittest style:
PT009/PT027 are ignored for test files only (`tools/test_*.py`,
`tests/test_*.py`, `tests/**/test_*.py`), with the reason recorded
in the file. The generated Python workflow installs its own pinned
ruff and runs `pip-audit` as a command (it is not a Python module);
a project `requirements.txt` is never assumed to provide tooling.

Adopt is stack-aware in monorepos: it detects subproject roots
(solution, `angular.json`/`package.json`, Python markers) and
places each stack's files at its own root — the frontend pack
under the frontend root (e.g. `Front/Online/GeneralMotors/`),
`Directory.*`/`global.json`/`nuget.config` at the solution root,
`ruff.toml` only where a Python project exists. Stacks that are
not present are skipped, and the plan shows the placed paths.
One root `.editorconfig` governs subroots, so no per-stack copies
are written.

`zh adopt` installs the packs and starter files into your repo: the
EditorConfig pack (analyzer severities and size caps), the project
style guide starter, git hooks, and the CI quality workflow. For
teams that prefer pinned tools over copied files, `zh adopt --pip`
pins the `slopthreshold` package in `requirements-tools.txt` and
installs it into `.venv-tools`; hooks then call the pinned copy.

Adopt never silently overwrites your files. Every pack file is
classified first — run `zh adopt app --plan` to see the plan without
writing anything:

- **NEW** files are copied in.
- **MERGE** files are merged deterministically, your values winning:
  `Directory.Packages.props` gains missing pins (your versions stay),
  `package.json` and tsconfigs gain missing keys and scripts,
  `.editorconfig` gains missing keys, `.gitignore` gains missing
  lines. Anything adopt modifies is backed up under
  `.slopthreshold/backup/`.
- **CONFLICT** files — an existing `global.json`, `nuget.config`,
  project guide, or any file with uncommitted changes — are staged
  under `.slopthreshold/adopt-staging/` with a merge brief at
  `.slopthreshold/ADOPT-MERGE.md`. The brief is a generated record
  for human review, not an instruction to an agent. After a human
  merges them, human-only verification options are `dotnet build` /
  `zh doctor` / `zh check`; the staging folder is then obsolete,
  and `zh doctor` warns until it is removed.

Adopt also records a violation baseline in
`.slopthreshold/baseline.json`: pre-existing chars/format/health debt is
grandfathered and whole-repo checks fail only when the count grows
(`zh adopt --force` re-baselines; `zh doctor` shows the baseline).
Baseline entries carry a `"reasons"` record: counts may shrink
freely, but growth without a recorded reason fails `zh suppressions`
(ST-GATE-07).
If dotnet is missing or its SDK cannot load the solution (for
example a net10.0 project under an older runner SDK), adopt warns
loudly that no format baseline was recorded instead of silently
skipping; `zh format` likewise warns when dotnet is absent and
names the SDK mismatch, and a format failure prints the actual
dotnet-format diagnostics (capped), never a bare summary.
Repos whose house whitespace style differs from stock
dotnet-format declare it in `zh.json`:
`"format": {"house_style": ["paren-spacing", "column-alignment"]}`
for `( x )` spacing and aligned declarations. WHITESPACE
diagnostics on lines matching a declared style are counted as
house style, not format debt; everything else still blocks.
Repos with a house commit format declare it in `zh.json`:
`"msg": {"subject_prefix_pattern": "^\\d{8} - "}` strips a date
prefix before Conventional grading, and `"subject_pattern"` accepts
a full alternative subject shape. Nothing declared keeps the
Conventional default. `zh msg` also grades message files outside
the repo (temp files, editor buffers) read-only.
Declared dependencies also face a licence allow-list gate,
`zh licenses` (ST-DEP-13, in `check`/`pr`/`release` once agreed):
Python (`pyproject.toml`/`requirements*.txt`), npm (`package.json`)
and NuGet (`PackageReference`) declarations are judged against the
default permissive set (MIT, Apache-2.0, BSD, ISC, MPL-2.0) using
local metadata only — installed dist-info, `node_modules`, the NuGet
global-packages cache. A licence that cannot be determined offline
warns, never fails; copyleft (GPL/AGPL/SSPL/LGPL) and any unlisted
licence fail unless explicitly allowed in `zh.json` `"licenses"` or
`.slopthreshold/licenses.json`: `"allow"` adds SPDX ids,
`"allow_packages"` names one package with a reason. The `licenses`
feature group (minimal/full templates) writes the config starter;
existing adopters get it as a pending decision, default off, and
semi-smelly commits the config because CI needs the same verdict.
Public API breaks face the same declared-or-fail discipline:
`zh api-diff` (ST-API-10, opt-in, in `pr`/`release` once agreed)
snapshots the public surface of the Python/C# files a diff
touches against the base ref - Python via AST (`__all__` when
declared, else public top-level names, public class members and
`__init__`), C# regex-light (public types and members, interface
members without the modifier; enum members and nested types are
approximate). Removed or renamed members and incompatible
signature changes fail; additions and new optional parameters
pass. A break is covered only by a major version step in
`VERSION`, `pyproject.toml`, `package.json` or
`Directory.Build.props` (0.x: a minor step), or by a
breaking-changes note (`.slopthreshold/breaking-changes.md` by
default, configurable in `.slopthreshold/api-diff.json` or
`zh.json` `"api_diff"`) that changed in the same diff and names
each break - a stale note from a previous release excuses
nothing. The `api-diff` feature group (minimal/full templates)
writes the config starter; existing adopters get it as a pending
decision, default off, and semi-smelly commits the config.
Dead code and copied blocks face the same opt-in shape:
`zh deadcode` (ST-GATE-09, in `check`/`pr` once agreed) warns on
Python dead code — vulture when installed, else a built-in AST scan
for unused private definitions and unused imports — and on
normalized clone blocks across source files; a clone the diff
introduces fails, pre-existing clones warn with both locations.
Config (`min_clone_lines`, default 8; `allow` for names kept
deliberately) lives in `zh.json` `"deadcode"` or
`.slopthreshold/deadcode.json`; the `deadcode` feature group
(minimal/full templates) writes the starter, existing adopters get
it as a pending decision, default off, and semi-smelly commits the
config because CI needs the same verdict.
Packaging and runtime end-of-life face the same opt-in shape:
`zh packaging` (ST-DEP-14, in `check`/`release` once agreed)
validates manifest completeness — `pyproject.toml`
name/version/readme/licence, `package.json`
name/version/licence (or `private`) — and grades the declared
runtime floors against a dated EOL table: `requires-python`,
`engines.node` and `TargetFramework` past end-of-life fail, EOL
within six months warns. Dockerfile base images must be pinned
to a version tag or digest (never `latest`), and workflow
actions by full SHA (ST-CI-01). A deliberate EOL runtime is
allowed per target with a reason in `zh.json` `"packaging"` or
`.slopthreshold/packaging.json`; the `packaging` feature group
(minimal/full templates) writes the starter, existing adopters
get it as a pending decision, default off, and semi-smelly
commits the config because CI needs the same verdict.
Complexity faces the same opt-in shape: `zh complexity`
(ST-GATE-10, in `check`/`pr` once agreed) measures cyclomatic
complexity, nesting depth and length per function — Python from
the AST (nested functions judged on their own), C# regex-light
(brace-matched bodies, keyword-counted branches). Defaults are
cyclomatic 10, nesting 4, length 80; config (`max_cyclomatic`,
`max_depth`, `max_length`, `allow`) lives in `zh.json`
`"complexity"` or `.slopthreshold/complexity.json`. A new or
changed function over a threshold fails; pre-existing findings
warn, a baseline count at or above them grandfathers them, and
growth past the baseline fails. The `complexity` feature group
(minimal/full templates) writes the starter, existing adopters
get it as a pending decision, default off, and semi-smelly
commits the config because CI needs the same verdict.
Flaky tests face the same opt-in shape: `zh flaky`
(ST-GATE-12, in `check`/`pr` once agreed) warns on static
heuristics in test sources — sleep, wall clock, unseeded random,
real network, order-dependence markers, shared mutable state or
session/module fixtures — and grades the recorded CI history in
`.slopthreshold/flaky.json`: a test whose recorded runs flip
between pass and fail is flagged by name (past
`flips_threshold`, default 3, with an auto-quarantine
suggestion), quarantine entries park a test only with an
owner, an issue link, a reason and an expiry date
(ST-TEST-14), an expired quarantine fails, and CI retry
counts warn as masking. The test oracle itself is a separate
opt-in gate, `zh test-oracle` (in `pr` once a `test_oracle`
block is declared): assertion-free, empty, tautological,
snapshot-only, mock-only, no-assert async and commented-out
assertions warn whole-repo and fail when the diff introduces
them (docs/test-oracle.md). The `flaky` feature group (minimal/full
templates) writes the starter, existing adopters get it as a
pending decision, default off, and semi-smelly commits the file
because CI needs the same verdict.
Mutation testing faces the same opt-in shape with a slower
cadence: `zh mutation` (ST-GATE-11, in `release` once agreed,
never in `pr`) runs the repo's own engine — mutmut when
installed for Python, Stryker when configured for .NET/JS,
neither present skips with the reason named. It mutates the
configured `paths`, else source files changed vs the base ref.
The default threshold 60 only warns; an explicitly configured
`min_score` (in `zh.json` `"mutation"` or
`.slopthreshold/mutation.json`) fails below it. Run it nightly
in CI as well as at release; the `mutation` feature group
(minimal/full templates) writes the starter, existing adopters
get it as a pending decision, default off, and semi-smelly
commits the config because CI needs the same verdict.
Gate outcome counts are local-only and opt-in: set
`"stats": {"enabled": true}` in `zh.json` (or run with
`ZH_STATS=1`) and each granular/composite gate result appends
one line — timestamp, gate, status, never detail text or paths —
to `.slopthreshold/stats.jsonl`. Nothing is uploaded, ever;
`zh stats` prints the per-gate pass/warn/skip/fail counts
(`--json` for machines) and `zh doctor` shows whether recording
is on. The log is local state, excluded like the baseline.
Hook and staged checks judge the change itself — findings on
unchanged lines and repo-level checks untouched by the staged files
do not block. If the repo already contains Arabic text, adopt
declares `"languages": ["ar"]` in `zh.json` so ST-FMT-15 stops
warning on Arabic strings; an existing declaration is never touched.

Adopt also writes `.slopthreshold/adopt-manifest.json`: every
generated file with its sha256, the zh version, and the template x
smell used. Generated hooks and vendored tools are tooling, not
instructions to an agent - the manifest says so and records exactly
what adopt wrote, so a scanner or reviewer can tell generated files
from hand-written ones. Agent/security scanners may still flag the
generated wiring as execution-risk and require explicit approval
before running it; that approval is the repo owner's call, and the
manifest is the evidence to check. `zh doctor` warns when a listed
file changed or went missing since adopt (rerun adopt to refresh);
the manifest is local state, excluded like the baseline, and
`zh purge` removes it.

Adopt output is descriptive: it reports what was written and
labels any follow-up commands as human-only next steps, so an
agent runtime does not need a security override to finish reading
it. Claude Code and Codex load hooks only at session start, so
wiring written mid-session has no effect in an already-running
session; restarting the session is a human-only next step.

The frontend pack installs only when a Node/Angular app is detected
(or with `zh adopt frontend`). `--force` restores overwrite behavior
for fresh repos; backups are still written.

### Templates, smelliness and recorded decisions

Adoption is a recorded decision, never a surprise. Two independent
choices decide what adopt writes and where it lives:

- **Template** — which feature groups are on: `stealth`, `minimal`
  or `full`. Groups: gitignore catalog, editorconfig, hooks wiring,
  CI workflows, CODEOWNERS, dependabot, baseline, lockfiles, docs,
  style guide, skill install, python-types, legacy-warn
  (stealth only: health/format stop-hook failures warn, not block),
  package-profile (minimal/full: preferred packages + usage rules
  copied whole; see [Package profiles](profiles.md)), licenses
  (minimal/full: licence allow-list config, ST-DEP-13), deadcode
  (minimal/full: dead-code + duplication config, ST-GATE-09),
  complexity (minimal/full: complexity config, ST-GATE-10),
  mutation (minimal/full: mutation config, ST-GATE-11), flaky
  (minimal/full: flaky history + quarantine, ST-GATE-12), api-diff
  (minimal/full: API breaking-change config, ST-API-10).
- **Smelliness** — where the artifacts live. `smelly` commits
  everything (your own repos). `semi-smelly` commits only the
  contract — `zh.json`, the project style guide, `.editorconfig`,
  gate configs and the CI workflow — and places **no**
  Python/Claude/Codex/script files in the repo at all: no vendored
  `tools/*.py`, no `.claude`/`.codex`, no `CLAUDE.md`/`AGENTS.md`,
  no `scripts/` or `.githooks/`; the committed workflow
  pip-installs the pinned `zh` and runs its commands. Baseline and
  the tool pin stay local. The committed `zh.json` is the
  onboarding path, because a
  teammate's `zh adopt` reads it and reproduces your exact feature
  set. `non-smelly` commits nothing and touches nothing shared:
  ignore patterns go to `.git/info/exclude`, attributes to
  `.git/info/attributes`, and even `zh.json` stays local (employer
  and client repos). Stealth defaults the editorconfig and
skill-install groups off, and non-smelly adoption refuses build
inputs (`Directory.Build.*`, `Directory.Packages.props`,
`global.json`, `nuget.config`, `.editorconfig`, lock files) and
edits to tracked files outright: an untracked build input still
changes the local build. `--skip-group <id>` (repeatable,
comma-separated) turns any group off non-interactively. The whole
`.slopthreshold/` state folder is excluded locally in non-smelly
repos, cache included.

Semi-smelly coherence: gate-required files (`mypy.ini`, type
exemptions, profile copies, gate configs under `.slopthreshold/`)
are contract — committed, never excluded. Adopt removes stale
`.git/info/exclude` lines hiding them, and `zh doctor`'s contract
row fails the drift check when an enabled group's file is present
but untracked (passes locally, fails CI): commit it or turn the
group off with `--skip-group`. When a `.gitignore` pattern hides
the gate file, plain `git add` skips it silently, so the contract
row names the negation lines to add after the ignore pattern
(`!mypy.ini`, or `!.slopthreshold/` then
`!.slopthreshold/licenses.json` for nested files - git cannot
re-include a file while its parent directory stays excluded);
`git add -f` also works once, since tracked files ignore
`.gitignore`. The rest of the editorconfig pack
(build props, `global.json`, feeds) stays local in semi-smelly, so
adopt and doctor warn about parity: a local `Directory.Build.props`
injects analyzers CI does not have, and local build proof is not
CI proof. `zh update --local` moves the local pin and every baked
CI workflow pin (`pip install slopthreshold==X` in
`.github/workflows/` or `azure-pipelines*.yml`) together, so CI
never grades with the old version after a release.

In a terminal, `zh adopt` opens a checkbox editor: templates
pre-select the groups, you adjust with arrow keys and space, `t`
cycles the template and `s` cycles the smell. Agents and scripts use
the non-interactive form, which records identical decisions:

```bash
zh adopt app --template stealth --smell non-smelly   # employer repo
zh adopt app --template minimal --smell semi-smelly  # team contract
zh adopt app --template full --smell smelly          # your own repo
zh adopt app --plan                                  # groups + files, writes nothing
zh adopt app --template full --smell non-smelly --skip-group editorconfig,skill-install
```

Decisions are stored in `zh.json` under `adopt` (template, smell,
the version that decided, and every group's on/off) and respected on
every later adopt. A feature group added in a newer SlopThreshold
version appears as a **pending decision**, default off, until you
agree to it (`zh adopt --interactive` or `--template`); updates never
add anything you did not agree to. `zh doctor` shows the recorded
preferences, nags about pending decisions, and in semi-smelly repos
warns when the committed contract and the local machinery drift
apart. Repos adopted before preferences existed keep their exact
install on the next adopt; their decisions are recorded then.


### Removing an adoption: `zh purge`

`zh purge` is adopt's inverse, driven by the recorded decisions and
the feature-group registry — anything not in the registry is
untouchable, and your code is never a purge target.

```bash
zh purge                    # plan only: grouped file list, tracked flagged
zh purge --yes              # remove local machinery (.venv-tools,
                            # wiring, baseline, exclude blocks)
zh purge --yes --tracked    # also remove committed artifacts
                            # (zh.json decisions, style guide,
                            # .editorconfig, CODEOWNERS, CI workflow,
                            # pin), staged for your commit
zh purge --commit "remove slopthreshold"   # explicit: commit them
```

Tracked files are never committed away silently: `--tracked` deletes
or surgically un-blocks them (zh blocks leave shared files like
`.gitignore` and `AGENTS.md` intact otherwise), stages the result,
and prints the staged diff summary — the commit is yours, with your
message, unless `--commit` says otherwise. Purge refuses when an
affected tracked path has uncommitted edits, naming the paths, so it
cannot eat work it cannot tell apart from its own deletions. Every
purge delete and write first proves the resolved target is inside
the repo root and refuses anything outside it; a symlinked
`.venv-tools` loses only the link, never its target.
Purge also removes untracked leftovers from older adopts (build
inputs, agent wiring, `.slopthreshold/` cache) and unsets a
`core.hooksPath` pointing at `.githooks`; tracked build inputs
belong to the team and are never purge targets. In a
non-smelly repo `zh purge --yes` returns the repo to its
pre-adoption state with a clean `git status`. The global wrapper is
a separate, per-user thing: `zh self-uninstall [--purge]`.

## 3. Make the project guide yours

The starter guide adopts the generalized guide and leaves room for
your project's own decisions. Two kinds of exceptions exist, and
they are recorded as tags in the guide — never as silent drift:

- **OVERRIDE** — a DEFAULT rule your project replaces with its own
  version: `OVERRIDE ST-XXX-NN: <your rule> — <reason>`.
- **BYPASS** — a REQUIRED rule your project cannot meet yet:
  `BYPASS ST-XXX-NN: <reason> (approved by <name>, review
  YYYY-MM-DD)`. A bypass without an approver and a review date
  counts as no bypass.

If your product speaks more than one language, declare them in
`zh.json` — `{ "languages": ["en", "ar"] }` — so the character
check treats those letters in content files as expected content
(ST-FMT-15) instead of warning on every string.

Run `zh tags` to validate your tags against the guide.

Land the filled guide and `zh.json` before the first feature
prompt runs in the repo. Rules an agent cannot see in-repo
cannot steer it; `zh doctor` warns while the guide is still
the starter template.

### Baselining an existing codebase

Grandfathered code will not pass strict analyzer severities
on day one. Baseline it with `suggestion` severities in
`.editorconfig` for the grandfathered rules, placed before
the strict sections that raise new code to `error`. Never
baseline with MSBuild `WarningsNotAsErrors`: it silently
downgrades the strict sections' `error` severities too, so
new code looks enforced while nothing enforces it. `zh
doctor` proves the point either way — its enforcement probe
compiles a file that violates a strict diagnostic and
requires the build to fail.

Working in adopted code: touchpoints on grandfathered code
are additive-only; reuse by duplication first, and extract
shared code from grandfathered files only with explicit
approval. If the repo keeps mirrored copies (for example a
copied test project beside the original), guard them with a
byte-parity assertion test, or the copies drift silently.

### The first feature prompt

Briefs cause more rework than style slips. Mark every
asserted name, column, and domain fact in the brief as
**verified** (checked against the code or schema) or
**assumed**. Assumed items become inspection targets the
implementer confirms before writing code — never names to
invent around.

## 4. Check and gate

```bash
zh check   # tags, characters, CI config, package health, format, lint, secrets, drift, types, deps, agent-config, suppressions, docs-drift
zh pr      # zh check + build + test — what CI runs
```

Wire `zh pr` (or the copied quality workflow) into CI so the gate
runs on every pull request; the copied workflow does it in its
`zh-gate` job, diff-scoped against the PR base. The hooks `zh adopt` installs run the
same checks locally at commit and push time; CI stays the hard gate.

Commit and PR messages disclose the minimum (ST-GIT-11): feature-level
what and why, no settings keys, deploy prerequisites, or security
mechanics — history is permanent. Keep any PR template to summary,
risk, and test evidence; sensitive detail goes through a private
channel. `zh msg` warns on settings-like tokens and over-long bodies.

Attribution completes the same discipline (ST-GIT-10): agent-written
commits carry a recognized attribution trailer and PR descriptions a
one-line `Generated with <tool>` footer; an agent never adds
`Signed-off-by` (the human signs); session/log URL trailers
(`Claude-Session`, `Agent-Logs-Url`) warn, because they can leak
internal links into public/shared history.

### Fresh-session review (optional stage)

Deterministic gates cannot catch defects born from the author's own
assumptions. The skill's optional fresh-session stage closes that gap:
after `zh check`/`zh pr` pass, `zh review-pack --base <target>`
generates a mechanical evidence pack (git facts, diff, guide rules the
diff mentions plus the full rule index, check output — no author
summary) for a reviewer session with no memory of writing the code.
The reviewer works three lenses (correctness, silent failure, guide
conflict); every finding is verified against the code
(confirmed/refuted/nuanced) before anything is fixed, at most two
rounds. Skip it for docs-only or small mechanical diffs; a repo opts
out entirely with `"fresh_review": false` in `zh.json`. If no fresh
session is possible, the review is labelled same-context, never
presented as independent.

## 5. Keep it honest

- `zh health` grades your NuGet/npm pins against the dependency
  health gate (freshness, maintenance, advisories, licence).
- `zh drift` compares your SonarQube C# profile against the
  EditorConfig pack, so the two never silently disagree.
- `zh metrics` mines your Sonar history for the rules that keep
  biting, so the guide improves from evidence.

Using SonarQube? See [SonarQube](sonar.md). Something failing?
[Troubleshooting](troubleshooting.md).

Small-item truths: punctuation of a declared language (the Arabic
comma in an Arabic string) is language, not a typographic finding;
a missing scanner (gitleaks, actionlint, hadolint) skips with its
install hint, never silently; `zh lint` targets Python roots that
exist, surfaces its findings in the result detail (capped in
composites), warns loudly when a configured linter cannot run
locally, and grandfathers pre-existing ruff debt through the
baseline (`counts.ruff` recorded at adopt, or per-file/per-rule
`zh baseline add ruff <file> <rule> <count> --reason "..."`);
dotnet is discovered in `~/.dotnet` when it is not on PATH;
generated-code exemptions ignore folder casing (`Migrations/`
counts); stealth-local ignored agent files are excluded from
`zh agent-config`, and `zh doctor` grades the same agent-config
standing verdict as the check; generated CI never runs
`zh doctor` (doctor grades local wiring, CI runs the gates).
