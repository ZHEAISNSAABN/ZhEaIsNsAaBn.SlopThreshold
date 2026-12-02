# AI hooks

Enforcement at the moment an AI agent writes code. `zh hook` routes the
deterministic checks by edited file type and exits 2 with rule-tagged
findings the agent must fix in the same turn:

- every code file: human characters (SG-FMT-13/14/15)
- guide files: OVERRIDE/BYPASS tag validation
- workflow files: CI config (SG-SEC-15, SG-CI-01..05)
- package files: package health gate (SG-DEP)
- C# files: format verification, and with `ZH_HOOK_BUILD=1` a build of the
  affected project so analyzer findings surface immediately

`zh hook --context` prints the guide rules that apply to the edited file
types (soft enforcement for judgment rules). A Stop hook runs the full
`zh check` so nothing leaves a session un-gated.

Install with `zh adopt` (copies the pack) or manually from
`packs/ai-hooks-pack`: Claude Code (`.claude/settings.json`), Codex
(`.codex/hooks.json`), Cursor (`.cursor/rules/slopthreshold.mdc`).
