# Adopt SlopThreshold in a repo

Adoption means your repo enforces the guide automatically: packs in
the editor, hooks at commit time, gates in CI. The review skill then
only judges what is left.

## 1. Install the tools

```bash
pip install slopthreshold
zh doctor
```

`zh doctor` checks your environment and tells you what is missing.

## 2. Adopt

Pick the shape that matches your repo:

```bash
zh adopt app        # a .NET application
zh adopt library    # a .NET library
zh adopt frontend   # a web frontend
```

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
  `.slopthreshold/ADOPT-MERGE.md`. Merge them (your AI assistant can
  work from the brief), verify with `dotnet build` / `zh doctor` /
  `zh check`, then delete the staging folder; `zh doctor` warns
  until you do.

Adopt also records a violation baseline in
`.slopthreshold/baseline.json`: pre-existing chars/format debt is
grandfathered and whole-repo checks fail only when the count grows
(`zh adopt --force` re-baselines; `zh doctor` shows the baseline).
Hook and staged checks judge the change itself — findings on
unchanged lines and repo-level checks untouched by the staged files
do not block. If the repo already contains Arabic text, adopt
declares `"languages": ["ar"]` in `zh.json` so ST-FMT-15 stops
warning on Arabic strings; an existing declaration is never touched.

Restart your agent session after adopting: Claude Code and Codex load
hooks only at session start, so wiring written mid-session has no
effect until you do.

The frontend pack installs only when a Node/Angular app is detected
(or with `zh adopt frontend`). `--force` restores overwrite behavior
for fresh repos; backups are still written.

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
zh check   # tags, characters, CI config, package health, format, lint, secrets, drift
zh pr      # zh check + build + test — what CI runs
```

Wire `zh pr` (or the copied quality workflow) into CI so the gate
runs on every pull request. The hooks `zh adopt` installs run the
same checks locally at commit and push time; CI stays the hard gate.

## 5. Keep it honest

- `zh health` grades your NuGet/npm pins against the dependency
  health gate (freshness, maintenance, advisories, licence).
- `zh drift` compares your SonarQube C# profile against the
  EditorConfig pack, so the two never silently disagree.
- `zh metrics` mines your Sonar history for the rules that keep
  biting, so the guide improves from evidence.

Using SonarQube? See [SonarQube](sonar.md). Something failing?
[Troubleshooting](troubleshooting.md).
