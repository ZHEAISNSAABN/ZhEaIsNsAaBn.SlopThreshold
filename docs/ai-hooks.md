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
types (soft enforcement for judgment rules). A Stop hook runs `zh check --diff --skip drift`: diff-scoped, so it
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
