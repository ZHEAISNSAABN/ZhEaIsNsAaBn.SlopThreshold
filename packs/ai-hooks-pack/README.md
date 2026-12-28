# AI hooks pack

Enforcement at the moment an AI agent writes code, not at commit time.
`zh hook` routes deterministic checks by edited file type (characters,
guide tags, CI config, package health, formatting, optional build with
analyzers) and exits 2 with rule-tagged findings the agent must fix in the
same turn. `zh hook --context` prints the guide rules that apply to the
edited file types (soft enforcement for judgment rules). A Stop hook runs
`zh hook --stop`: the diff-scoped `zh check`, exiting 2 on findings so the
agent goes back to fix them (once per turn, never an endless loop).

## Wiring is generated, not tracked

The wiring files are recreated from the templates in this pack, which ship
inside the pinned zh package, so the wiring version always rides the zh
pin in `requirements-tools.txt`:

- `zh hooks install` writes/merges `.claude/settings.json` and
  `.codex/hooks.json` (adopter keys preserved, zh hook commands ensured)
  and maintains the managed zh-hooks block in `AGENTS.md`. It is
  idempotent and touches nothing else - no style-guide merge, no props.
- `scripts/install-tools.sh` runs `zh hooks install` right after
  installing the pinned zh, so a fresh clone enforces after one setup
  command.
- `zh hooks status` and the `wiring` row in `zh doctor` report
  present/missing/stale per file against the pinned templates.
- The wiring paths are in the `agent-wiring` section of the zh adopt
  .gitignore catalog: adopter repos gitignore them by default and
  recreate them on setup. Personal Claude Code settings belong in
  `.claude/settings.local.json`, which stays personal by design.

Cursor: there is no Cursor hook mechanism, and Cursor reads `AGENTS.md`
natively, so the managed AGENTS.md block carries the Cursor instructions.
The old `.cursor/rules/slopthreshold.mdc` is superseded - `zh hooks
install` and `zh doctor` flag it as safe to delete.

Set `ZH_HOOK_BUILD=1` to also build the affected .NET project per edit
(analyzer findings included); off by default for speed.
