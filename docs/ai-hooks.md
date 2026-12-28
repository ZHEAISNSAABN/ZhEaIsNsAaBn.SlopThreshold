# AI hooks

Enforcement at the moment an AI agent writes code. `zh hook` routes the
deterministic checks by edited file type and exits 2 with rule-tagged
findings the agent must fix in the same turn:

- every code file: human characters (ST-FMT-13/14/15)
- guide files: OVERRIDE/BYPASS tag validation
- workflow files: CI config (ST-SEC-15, ST-CI-01..05)
- package files: package health gate (ST-DEP)
- C# files: format verification, and with `ZH_HOOK_BUILD=1` a build of the
  affected project so analyzer findings surface immediately

`zh hook --context` prints the guide rules that apply to the edited file
types (soft enforcement for judgment rules). A Stop hook runs `zh hook --stop`,
the diff-scoped `zh check` with hook exit codes: findings exit 2 and
send the agent back to work once per turn; if they are still there on
the next stop they are reported without blocking again, so a finding
the agent cannot fix never loops. It
grades the session's changes (changed pins, changed lines), not repo
history. Legacy health/format debt is report-only in the stealth
template (the `legacy-warn` adopt decision warns instead of blocking;
existing adopters get it as a pending decision, default off).

Install with `zh adopt`, which writes the wiring and the managed
zh-hooks block in `AGENTS.md` (the single instruction file; `CLAUDE.md`
imports it for Claude Code, and Cursor reads `AGENTS.md` natively).
The wiring files (`.claude/settings.json`, `.codex/hooks.json`) are
generated from the pinned zh templates and stay out of git:
`zh hooks install` recreates them after cloning (`scripts/install-tools.sh`
runs it), `zh hooks status` reports present/missing/stale, and
`zh doctor` verifies them against the pin.

## Diff truth

In `--diff` and `--staged` mode, whole-repo checks (ci, tags, health,
agent-config, drift, and friends) grade the change, not repo history:
a failure that touches only untouched files is reported as a
non-blocking `WARN` labelled pre-existing, while a failure in a file
the diff touches still blocks. Whole-repo `zh check` without `--diff`
still fails on that debt. The pre-push hook runs `zh pr --diff --base <what the
remote already has>` in a temporary worktree of the pushed
commit, so the exact tree being pushed is graded: an uncommitted
fix cannot mask a committed violation, unrelated uncommitted work
cannot block a clean push, and pre-existing failures never block
a push. Setting
`"hook_scope": "whole-file"` in zh.json restores strict grading.

`--diff` grades the working tree against `HEAD` by default; a stale
upstream or default-branch merge-base never pulls committed history
into the diff. Pass `--base <ref>` explicitly to grade a PR-sized
range. Health in diff mode is cache-only (never waits on the
network) and every health run is deadline-bounded
(`ZH_HEALTH_TIMEOUT_SECONDS`, default 120): a timeout warns naming
the ungraded targets instead of hanging the hook.

Health debt can be bootstrapped without adopt:
`zh baseline bootstrap-health --reason "why"` records the current
NuGet pins in `.slopthreshold/baseline.json`; health then grades only
pins added or moved after bootstrap (`zh health --full` grades all).
Health never scans `.slopthreshold/backup`, so saved adopt backups
cannot create false version drift. Tracked build/test artifacts
(`TestResult.xml`, `*.trx`, anything under `TestResults/`, `bin/`,
`obj/`) are never baseline-grandfathered: `zh baseline` fails naming
them until they are untracked.
