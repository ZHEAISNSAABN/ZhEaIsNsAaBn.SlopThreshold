# ZhEaIsNsAaBn.SlopThreshold

[![SlopThreshold gate](https://hassanragai.dev/BuildReports/slopthreshold/badges/gate.svg)](https://hassanragai.dev/BuildReports/slopthreshold/)
[![Style guide](https://hassanragai.dev/BuildReports/slopthreshold/badges/rules.svg)](https://hassanragai.dev/Documentations/SlopThreshold/)
[![Version](https://hassanragai.dev/BuildReports/slopthreshold/badges/version.svg)](https://pypi.org/project/slopthreshold/)
[![Package health](https://hassanragai.dev/BuildReports/slopthreshold/badges/health.svg)](https://hassanragai.dev/BuildReports/slopthreshold/health/)
[![Coverage](https://hassanragai.dev/BuildReports/slopthreshold/badges/coverage.svg)](https://hassanragai.dev/BuildReports/slopthreshold/coverage/) [![SonarQube](https://hassanragai.dev/BuildReports/slopthreshold/badges/sonar.svg)](https://sonar.hassanragai.dev/dashboard?id=ZHEAISNSAABN_ZhEaIsNsAaBn.SlopThreshold_760b21a8-586b-4ab6-ad71-ef03efbb0272) [![SkillSpector](https://hassanragai.dev/BuildReports/slopthreshold/badges/skillspector.svg)](https://hassanragai.dev/BuildReports/slopthreshold/skillspector/)

**The threshold slop doesn't cross.**

SlopThreshold keeps code quality from depending on who reviewed the
change. It writes the rules down (one style guide, 279 rules), makes
most of them automatic (editor packs, hooks, CI gates), and reviews
the rest with an AI skill that reports only judgment calls.

Full documentation: https://hassanragai.dev/Documentations/SlopThreshold/

## Start here

1. **Pick your review edition.** Three editions, one question decides:
   - `slopthreshold-review` — **Core**. Any repo; no SonarQube, no
     ZhEaIsNsAaBn libraries needed.
   - `slopthreshold-review-sonar` — **Sonar**. Core plus SonarQube
     evidence, for repos Sonar already scans.
   - `slopthreshold-review-zheaisnsaabn` — **ZhEaIsNsAaBn Libraries**.
     Sonar plus the ZhEaIsNsAaBn library map, for repos built on the
     house packages.
2. **Install it** (Claude Code shown; the same command works for
   other Agent Skills tools):

   ```bash
   npx skills add ZHEAISNSAABN/ZhEaIsNsAaBn.SlopThreshold -s slopthreshold-review -a claude-code -g -y
   ```

   Swap `-s slopthreshold-review` for your edition.
3. **Run your first review:** open your AI tool in the repo and ask
   "Review this pull request with SlopThreshold."
4. **Adopt it in a repo** so the automatic layers carry the load:

   ```bash
   pip install --pre slopthreshold
   zh adopt app
   zh check
   ```

The docs walk through each step: choosing an edition, installing,
reading your first report, adopting, SonarQube setup, and
troubleshooting.

## AI hooks

`zh hook` enforces the deterministic rules at the moment an AI agent
edits code (Claude Code, Codex, Cursor configs in
`packs/ai-hooks-pack`, copied by `zh adopt`). Findings are
rule-tagged and block the agent until fixed.

## Layout

- `docs/` — the documentation site sources.
- `packs/` — editorconfig pack, frontend lint pack, three-layer
  wiring, project-guide starters, AI hooks pack.
- `tools/` — `zh.py` (one entry point), the guide-tag validator, the
  package health-gate checker, with unit tests.
- `skill/slopthreshold_review/` — the review skill source (lean core
  + references + modules; its bundled guide copy mirrors
  `docs/style-guide.md`). `build_variants.py` generates the Muse
  editions in `dist/` and the standard-format editions in `skills/`.
- `skills/` — generated Agent Skills editions, ready to install.

## Branches

Dev → UAT → Prod; feature branches open PRs to Dev. The docs site
serves Prod with Dev fallback.
