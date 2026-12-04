# AGENTS.md — ZhEaIsNsAaBn.SlopThreshold

This repository holds the Generalized Style Guide, its enforcement packs
and tools, and the stack code review skill in three editions.

- Guide: `docs/style-guide.md` (258 rules, ST- IDs, OVERRIDE/BYPASS tags).
- Review skill (Agent Skills standard format, works in Claude Code,
  Codex, Cursor, Copilot, Gemini CLI and other compatible tools):
  `skills/stack-code-review/` (generic), `skills/stack-code-review-sonar/`
  (adds SonarQube), `skills/stack-code-review-full/` (house edition).
  Install with `npx skills add ZHEAISNSAABN/ZhEaIsNsAaBn.SlopThreshold` or copy
  a folder into your tool's skills directory.
- Muse edition: `skill/stack_code_review/` (skill.yaml manifest; copy
  `dist/v3-full/stack_code_review_full` or a variant into
  `~/workspace/custom-skills/`).
- Tools: `tools/zh.py` is the entry point (`zh check`, `zh adopt`,
  `zh doctor`); packs live in `packs/`.
- Branches: Dev → UAT → Prod; feature branches open PRs to Dev. CI builds
  and publishes the documentation site from `docs/`.
- Skill variants are generated: edit `skill/stack_code_review/` sources
  and run `build_variants.py`; never hand-edit `dist/` or `skills/`.
