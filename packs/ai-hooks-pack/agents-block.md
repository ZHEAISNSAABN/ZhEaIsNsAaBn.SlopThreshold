<!-- zh-hooks:start -->
## SlopThreshold agent wiring (managed by `zh hooks install` - do not edit inside these markers)

- Setup first: if `bash scripts/zh.sh doctor` fails or zh is missing, run
  `bash scripts/install-tools.sh` (installs the pinned zh and recreates the
  agent wiring), then `git config core.hooksPath .githooks`.
- Pin discipline: `requirements-tools.txt` carries the exact zh pin; the
  wiring and this block ride that pin. Never hand-edit generated wiring -
  change the pin and rerun `bash scripts/install-tools.sh`.
- After editing any file, run `bash scripts/zh.sh hook <edited-files>` and
  fix every finding before continuing. Findings carry guide rule IDs
  (ST-FMT-13 human characters, ST-SEC-15 CI config, ST-DEP package health).
- Before finishing a task, run `bash scripts/zh.sh check --diff --skip drift`.
  Local hooks are the fast loop; CI is the hard gate.
- The style guide (docs/style-guide.md or the project STYLE_GUIDE.md) is the
  source of truth; deterministic checks outrank style preferences.
- The wiring files (.claude/settings.json, .codex/hooks.json) are generated
  from the pinned zh templates and are gitignored on purpose: recreate them
  with `zh hooks install`, never hand-edit them. Personal Claude Code
  settings belong in .claude/settings.local.json.
<!-- zh-hooks:end -->
