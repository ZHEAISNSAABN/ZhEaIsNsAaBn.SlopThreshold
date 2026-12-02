# Maintaining SlopThreshold

Owner-only notes. Visitors want the product (see README); this file is how
the repo itself is run.

## One-time repo settings

- Variables: `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_KV_DOCS_ID` (same values
  as the other ZhEaIsNsAaBn repos).
- Environment `reports` (deployment branches: Dev, UAT, Prod) with secret
  `CLOUDFLARE_API_TOKEN` — same pattern as ZhEaIsNsAaBn.Essentials.
- Default branch: `Dev`.
- Visibility: public (the install command `npx skills add` needs it).

CI runs on GitHub-hosted `ubuntu-latest` (DocFX + wrangler need no home
runner); switch to the home runner later if preferred.
