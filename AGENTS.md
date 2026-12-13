# AGENTS.md — ZhEaIsNsAaBn.SlopThreshold

This repository holds the Generalized Style Guide, its enforcement packs
and tools, and the stack code review skill in three editions.

- Guide: `docs/style-guide.md` (282 rules, ST- IDs, OVERRIDE/BYPASS tags).
- Review skill (Agent Skills standard format, works in Claude Code,
  Codex, Cursor, Copilot, Gemini CLI and other compatible tools):
  `skills/slopthreshold-review/` (Core), `skills/slopthreshold-review-sonar/`
  (adds SonarQube), `skills/slopthreshold-review-zheaisnsaabn/`
  (ZhEaIsNsAaBn Libraries edition).
  Install with `npx skills add ZHEAISNSAABN/ZhEaIsNsAaBn.SlopThreshold` or copy
  a folder into your tool's skills directory.
- Muse edition: `skill/slopthreshold_review/` (skill.yaml manifest; copy
  `dist/zheaisnsaabn/slopthreshold_review_zheaisnsaabn` or a variant into
  `~/workspace/custom-skills/`).
- Tools: `tools/zh.py` is the entry point (`zh check`, `zh adopt`,
  `zh doctor`); packs live in `packs/`.
- Branches: Dev → UAT → Prod; feature branches open PRs to Dev. CI builds
  and publishes the documentation site from `docs/`.
- Skill variants are generated: edit `skill/slopthreshold_review/` sources
  and run `build_variants.py`; never hand-edit `dist/` or `skills/`.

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
- Before finishing a task, run `bash scripts/zh.sh check --skip drift`.
  Local hooks are the fast loop; CI is the hard gate.
- The style guide (docs/style-guide.md or the project STYLE_GUIDE.md) is the
  source of truth; deterministic checks outrank style preferences.
- The wiring files (.claude/settings.json, .codex/hooks.json) are generated
  from the pinned zh templates and are gitignored on purpose: recreate them
  with `zh hooks install`, never hand-edit them. Personal Claude Code
  settings belong in .claude/settings.local.json.
<!-- zh-hooks:end -->
