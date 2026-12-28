# ZhEaIsNsAaBn.SlopThreshold

[![SlopThreshold gate](https://hassanragai.dev/BuildReports/slopthreshold/badges/gate.svg)](https://hassanragai.dev/BuildReports/slopthreshold/)
[![Style guide](https://hassanragai.dev/BuildReports/slopthreshold/badges/rules.svg)](https://hassanragai.dev/Documentations/SlopThreshold/)
[![Version](https://hassanragai.dev/BuildReports/slopthreshold/badges/version.svg)](https://pypi.org/project/slopthreshold/)
[![Package health](https://hassanragai.dev/BuildReports/slopthreshold/badges/health.svg)](https://hassanragai.dev/BuildReports/slopthreshold/health/)
[![Coverage](https://hassanragai.dev/BuildReports/slopthreshold/badges/coverage.svg)](https://hassanragai.dev/BuildReports/slopthreshold/coverage/) [![SonarQube](https://hassanragai.dev/BuildReports/slopthreshold/badges/sonar.svg)](https://sonar.hassanragai.dev/dashboard?id=ZHEAISNSAABN_ZhEaIsNsAaBn.SlopThreshold_760b21a8-586b-4ab6-ad71-ef03efbb0272) [![SkillSpector](https://hassanragai.dev/BuildReports/slopthreshold/badges/skillspector.svg)](https://hassanragai.dev/BuildReports/slopthreshold/skillspector/)

**The threshold slop doesn't cross.**

Code review quality should not depend on who reviewed the change,
or whether an AI wrote it. SlopThreshold writes the rules down
(one style guide, 332 rules), makes most of them automatic
(editor packs, hooks, CI gates), and leaves only the judgment
calls to an AI review skill.

## How it works

```mermaid
flowchart LR
    A[You or an AI agent<br/>writes code] --> B[Hooks grade<br/>the change]
    B -->|findings| A
    B -->|clean| C[Pre-push grades<br/>the pushed commit]
    C --> D[CI gate grades<br/>the pull request]
    D --> E[AI skill reviews<br/>judgment calls only]
```

Every layer grades the diff, not the whole repo: pre-existing
debt in untouched files warns instead of blocking, and new
gates arrive default-off until you opt in. Adoption is a
recorded decision (`zh adopt`): `stealth` x `non-smelly`
commits nothing and touches nothing shared, for employer and
client repos; `full` x `smelly` commits everything, for your
own. `zh purge` removes an adoption by manifest.

## Install

```bash
# Review skill (Claude Code shown; same command for other
# Agent Skills tools)
npx skills add ZHEAISNSAABN/ZhEaIsNsAaBn.SlopThreshold -s slopthreshold-review -a claude-code -g -y

# zh CLI: bootstrap once, then plain zh works anywhere
pipx run slopthreshold self-install
zh doctor
```

Full documentation: https://hassanragai.dev/Documentations/SlopThreshold/
Build reports and gate evidence:
https://hassanragai.dev/BuildReports/slopthreshold/

> **Status:** 2.8.0 is the live release on PyPI. 2.9.0 is in
> preparation on Dev: enforcement fixes (hooks, pre-push and
> generated CI actually block), the Windows health/deps
> diff-scoping fix, and `zh arch` namespace-drift grading.
> Breaking change in 2.9.0: `zh pr-description` fails
> AI-attribution footers in PR descriptions by default
> (`"pr_attribution": "warn"` downgrades).

## Start here

1. **Pick your review edition.** Three editions, one question decides:
   - `slopthreshold-review` — **Core**. Any repo; no SonarQube, no
     ZhEaIsNsAaBn libraries needed.
   - `slopthreshold-review-sonar` — **Sonar**. Core plus SonarQube
     evidence, for repos Sonar already scans.
   - `slopthreshold-review-zheaisnsaabn` — **ZhEaIsNsAaBn Libraries**.
     Sonar plus the ZhEaIsNsAaBn library map, for repos built on the
     house packages.
2. **Install it** (Claude Code shown; the same command works for
   other Agent Skills tools):

   ```bash
   npx skills add ZHEAISNSAABN/ZhEaIsNsAaBn.SlopThreshold -s slopthreshold-review -a claude-code -g -y
   ```

   Swap `-s slopthreshold-review` for your edition.
3. **Run your first review:** open your AI tool in the repo and ask
   "Review this pull request with SlopThreshold."
4. **Install the `zh` CLI** (2.9.0 in preparation; 2.8.0 live). Bootstrap once, then plain
   `zh` works anywhere:

   ```bash
   pipx run slopthreshold self-install
   # or: py -m pip install --user slopthreshold && zh self-install
   zh doctor
   ```

   `zh self-install` puts a small delegating wrapper on PATH plus a
   per-user global fallback in `~/.zh`. Inside a repo that pins zh
   in `.venv-tools`, the wrapper runs the repo's pinned version;
   outside one it runs the global fallback and says so, with its
   version. `zh update` refreshes the global fallback only — a
   repo's local version never moves on its own; `zh update --local`
   moves its pin to the global version explicitly.
   `zh self-uninstall` removes the wrapper.
5. **Adopt it in a repo** so the automatic layers carry the load.
   In a terminal, `zh adopt` opens a checkbox editor over the
   feature groups; templates pre-select, you adjust:

   ```bash
   zh adopt app
   zh check
   ```

   Two choices are recorded in `zh.json` and respected on every
   update: the **template** (`stealth`, `minimal` or `full` —
   which feature groups are on) and the **smell** (where artifacts
   live). `smelly` commits everything, for your own repos.
   `semi-smelly` commits only the contract — `zh.json`, the project
   style guide, `.editorconfig` — and keeps the machinery local.
   `non-smelly` commits nothing and touches nothing shared, for
   employer and client repos. Agents use the non-interactive form,
   which records identical decisions:
   `zh adopt app --template stealth --smell non-smelly`.
   `zh adopt app --plan` shows groups and files and writes nothing.
   Kinds: `app`, `library`, `frontend`, `python` — with no kind,
   a Python repo (pyproject/requirements, mostly `.py`, no .NET
   project) is detected and adopts Python-only artifacts,
   including the `zh types` type gate (mypy by default — zh is
   pip-only and pyright needs Node; a pyright-configured project
   with pyright installed gets pyright). Changed files run
   strict, legacy exemptions ratchet down only. `zh deps` holds
   dependency truth: declared vs imported (deptry when installed,
   built-in otherwise), lockfile freshness, and an
   anti-slopsquatting gate on packages added in the diff
   (near-name of a popular package or a missing purpose comment
   fails; PyPI existence only with `--online`). The generated
   Python CI runs pip-audit pinned, plus a weekly scheduled
   deps-audit workflow. `zh agent-config` (all stacks, in
   `check`/`pr`/`release`) guards the agent surface itself:
   invisible Unicode and instruction-like HTML comments in
   instruction/config files fail, while MCP server, hook and
   permission changes vs the base ref warn by name for the owner
   review CODEOWNERS forces — adopt's `codeowners` group covers
   `AGENTS.md`, `CLAUDE.md`, `.mcp.json`, `.claude/`, `.codex/`
   and `.cursor/rules/` beside workflows and gate wiring.
   `zh suppressions` (ST-GATE-07, all stacks, in
   `check`/`pr`/`release`) governs the escape hatches: a
   suppression added in the diff names its rules and carries a
   justification on the line or directly above, blanket forms
   (uncoded `noqa`, rule-less `eslint-disable`, `@ts-nocheck`)
   fail outright, and baseline growth records its reason -
   pre-existing suppressions are judged when touched, not swept.
   `zh licenses` (ST-DEP-13) judges declared dependencies
   (Python, npm, NuGet) against a permissive allow-list
   (MIT/Apache-2.0/BSD/ISC/MPL-2.0) from local metadata only:
   unknown licences warn, copyleft fails unless explicitly
   allowed with a reason. `zh api-diff` (ST-API-10, opt-in, in
   `pr`/`release`) diffs the public Python/C# surface of touched
   files against the base ref: removed, renamed or
   signature-changed public members fail unless a major version
   step or a changed breaking-changes note names them; additions
   pass. `zh packaging` (ST-DEP-14, opt-in, in
   `check`/`release`) validates manifest completeness
   (pyproject/package.json name, version, licence) and grades
   declared runtime floors (`requires-python`, `engines.node`,
   `TargetFramework`) against a dated EOL table: past EOL
   fails, EOL within six months warns, a deliberate exception
   needs a recorded reason; Dockerfile bases and workflow
   actions must be pinned.
   A feature group added in a newer version arrives as a pending
   decision, default off — updates never add anything you did not
   agree to. Package profiles (`zh adopt --profile <name>`,
   repeatable) copy preferred-package data plus usage rules whole
   into the project — built-in, project-local or your own
   `~/.zh/profiles/`; usage rules load on touch only, version drift
   warns in `zh doctor`, and a profile never fails a build.

   Removing an adoption is `zh purge`: plan by default,
   `--yes` removes the local machinery, `--tracked` also removes
   committed artifacts and stages the deletions for your own commit.

The docs walk through each step: choosing an edition, installing,
reading your first report, adopting, SonarQube setup, and
troubleshooting.

## AI hooks

`zh hook` enforces the deterministic rules at the moment an AI agent
edits code (Claude Code, Codex, Cursor configs in
`packs/ai-hooks-pack`, copied by `zh adopt`). Findings are
rule-tagged and block the agent until fixed. Stop hooks
(`zh hook --stop`) send the agent back once per turn and are
diff-scoped: only what the change touched is
graded, so pre-existing findings in untouched code do not block
the agent; the opt-in `legacy-warn` group downgrades health/format
findings on legacy code to warnings in diff/staged mode.

## Layout

- `docs/` — the documentation site sources.
- `packs/` — editorconfig pack, frontend lint pack, three-layer
  wiring, project-guide starters, AI hooks pack.
- `tools/` — `zh.py` (one entry point), the guide-tag validator, the
  package health-gate checker, with unit tests.
- `skill/slopthreshold_review/` — the review skill source (lean core
  + references + modules; its bundled guide copy mirrors
  `docs/style-guide.md`). `build_variants.py` generates the Muse
  editions in `dist/` and the standard-format editions in `skills/`.
- `skills/` — generated Agent Skills editions, ready to install.

## Branches

Dev → UAT → Prod; feature branches open PRs to Dev. Cloudflare
publishing (docs and build reports) is Prod-only: a Prod push
publishes automatically, a manual workflow dispatch may publish
UAT for a deliberate preview, and Dev/feature branches only build
the sites in CI for validation — they never deploy.
