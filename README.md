# ZhEaIsNsAaBn.SlopThreshold

[![SlopThreshold gate](https://hassanragai.dev/BuildReports/slopthreshold/badges/gate.svg)](https://hassanragai.dev/BuildReports/slopthreshold/)
[![Style guide](https://hassanragai.dev/BuildReports/slopthreshold/badges/rules.svg)](https://hassanragai.dev/Documentations/SlopThreshold/)
[![Version](https://hassanragai.dev/BuildReports/slopthreshold/badges/version.svg)](https://pypi.org/project/slopthreshold/)
[![Package health](https://hassanragai.dev/BuildReports/slopthreshold/badges/health.svg)](https://hassanragai.dev/BuildReports/slopthreshold/health/)
[![Coverage](https://hassanragai.dev/BuildReports/slopthreshold/badges/coverage.svg)](https://hassanragai.dev/BuildReports/slopthreshold/coverage/) [![SonarQube](https://hassanragai.dev/BuildReports/slopthreshold/badges/sonar.svg)](https://sonar.hassanragai.dev/dashboard?id=ZHEAISNSAABN_ZhEaIsNsAaBn.SlopThreshold_760b21a8-586b-4ab6-ad71-ef03efbb0272) [![SkillSpector](https://hassanragai.dev/BuildReports/slopthreshold/badges/skillspector.svg)](https://hassanragai.dev/BuildReports/slopthreshold/skillspector/)


SlopThreshold — the threshold slop doesn't cross. The Generalized Style
Guide (279 rules), its enforcement packs, hooks and tools, and the
`stack_code_review` AI review skill. This repository is the single
source of truth for the guide and **publishes its own documentation**:
CI renders the Markdown site in `docs/` with the shared ZhEaIsNsAaBn
publisher and deploys it to its own Cloudflare
Pages project (`zheaisnsaabn-docs-slopthreshold`), registered in the DOCS KV
registry as `docs:pkg:slopthreshold:*`, served at
https://hassanragai.dev/Documentations/SlopThreshold/ by the
documentations-proxy Worker. Prod runs also deploy a versioned snapshot
(`v-slopthreshold-<version>`) from the `VERSION` file.

## AI hooks

`zh hook` enforces the deterministic rules at the moment an AI agent edits
code (Claude Code, Codex, Cursor configs in `packs/ai-hooks-pack`, copied by
`zh adopt`). Findings are rule-tagged and block the agent until fixed.

## Installing the review skill

The skill ships in the open Agent Skills format, so one copy works across
Claude Code, Codex, Cursor, GitHub Copilot, Gemini CLI and other
compatible tools:

```bash
npx skills add ZHEAISNSAABN/ZhEaIsNsAaBn.SlopThreshold
```

Or copy a folder from `skills/` into your tool's skills directory
(`.claude/skills/`, `.agents/skills/`, `.cursor/skills/`,
`.github/skills/`, or the personal equivalents under your home directory).
Three editions: `stack-code-review` (generic), `stack-code-review-sonar`
(adds SonarQube), `stack-code-review-full` (house edition with the
ZhEaIsNsAaBn package map). Muse users: copy a variant from
`skill/stack_code_review/dist/` into `~/workspace/custom-skills/`.

## Layout

- `docs/` — the documentation site sources (guide page, landing page).
- `packs/` — editorconfig pack, frontend lint pack, three-layer wiring,
  project-guide starters.
- `tools/` — `zh.py` (one entry point), the guide-tag validator, the
  package health-gate checker, with unit tests.
- `skill/stack_code_review/` — the review skill source (lean core +
  references + modules; its bundled guide copy mirrors
  `docs/style-guide.md`). `build_variants.py` generates the Muse
  editions in `dist/` and the standard-format editions in `skills/`.
- `skills/` — generated Agent Skills editions, ready to install.

## Branches

Dev → UAT → Prod; feature branches open PRs to Dev. The Pages project's
production branch is Dev, so a Dev deploy is the registry origin;
`/Documentations/SlopThreshold/` serves Prod with Dev fallback.
