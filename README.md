# ZhEaIsNsAaBn.SlopThreshold

SlopThreshold — the threshold slop doesn't cross. The Generalized Style
Guide (247 rules), its enforcement packs, hooks and tools, and the
`stack_code_review` AI review skill. This repository is the single
source of truth for the guide and **publishes its own documentation**:
CI builds the DocFX site in `docs/` and deploys it to its own Cloudflare
Pages project (`zheaisnsaabn-docs-slopthreshold`), registered in the DOCS KV
registry as `docs:pkg:slopthreshold:*`, served at
https://hassanragai.dev/Documentations/SlopThreshold/ by the
documentations-proxy Worker. Prod runs also deploy a versioned snapshot
(`v-slopthreshold-<version>`) from the `VERSION` file.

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

- `docs/` — the DocFX site (guide page, landing page, Sunset template copy).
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

## One-time repo settings (owner)

- Variables: `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_KV_DOCS_ID` (same values
  as the other ZhEaIsNsAaBn repos).
- Environment `reports` (deployment branches: Dev, UAT, Prod) with secret
  `CLOUDFLARE_API_TOKEN` — same pattern as ZhEaIsNsAaBn.Essentials.
- Default branch: `Dev`.

CI runs on GitHub-hosted `ubuntu-latest` (DocFX + wrangler need no home
runner); switch to the home runner later if preferred.
