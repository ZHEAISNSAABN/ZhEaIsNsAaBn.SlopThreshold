# AI hooks pack

Enforcement at the moment an AI agent writes code, not at commit time.
`zh hook` routes deterministic checks by edited file type (characters,
guide tags, CI config, package health, formatting, optional build with
analyzers) and exits 2 with rule-tagged findings the agent must fix in the
same turn. `zh hook --context` prints the guide rules that apply to the
edited file types (soft enforcement for judgment rules). A Stop hook runs
the full `zh check` so nothing leaves a session un-gated.

Install (or run `zh adopt`, which copies these):

- Claude Code: merge `claude-code/settings.json` into `.claude/settings.json`.
- Codex: copy `codex/hooks.json` to `.codex/hooks.json`.
- Cursor: copy `cursor/slopthreshold.mdc` to `.cursor/rules/`.

Set `ZH_HOOK_BUILD=1` to also build the affected .NET project per edit
(analyzer findings included); off by default for speed.
