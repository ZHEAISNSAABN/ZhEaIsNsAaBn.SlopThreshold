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
