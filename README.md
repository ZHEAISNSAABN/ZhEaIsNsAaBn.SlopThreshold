# ZhEaIsNsAaBn.StyleGuide

The Generalized Style Guide (232 rules), its enforcement packs and tools,
and the `stack_code_review` AI review skill. This repository is the single
source of truth for the guide and **publishes its own documentation**:
CI builds the DocFX site in `docs/` and deploys it to its own Cloudflare
Pages project (`zheaisnsaabn-docs-styleguide`), registered in the DOCS KV
registry as `docs:pkg:styleguide:*`, served at
https://hassanragai.dev/Documentations/StyleGuide/ by the
documentations-proxy Worker. Prod runs also deploy a versioned snapshot
(`v-styleguide-<version>`) from the `VERSION` file.

## Layout

- `docs/` — the DocFX site (guide page, landing page, Sunset template copy).
- `packs/` — editorconfig pack, frontend lint pack, three-layer wiring,
  project-guide starters.
- `tools/` — `zh.py` (one entry point), the guide-tag validator, the
  package health-gate checker, with unit tests.
- `skill/stack_code_review/` — the review skill (lean core + references;
  its bundled guide copy mirrors `docs/style-guide.md`).

## Branches

Dev → UAT → Prod; feature branches open PRs to Dev. The Pages project's
production branch is Dev, so a Dev deploy is the registry origin;
`/Documentations/StyleGuide/` serves Prod with Dev fallback.

## One-time repo settings (owner)

- Variables: `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_KV_DOCS_ID` (same values
  as the other ZhEaIsNsAaBn repos).
- Environment `reports` (deployment branches: Dev, UAT, Prod) with secret
  `CLOUDFLARE_API_TOKEN` — same pattern as ZhEaIsNsAaBn.Essentials.
- Default branch: `Dev`.

CI runs on GitHub-hosted `ubuntu-latest` (DocFX + wrangler need no home
runner); switch to the home runner later if preferred.
