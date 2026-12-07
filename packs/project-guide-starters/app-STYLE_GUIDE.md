# <Project> — Style Guide

This project adopts the Generalized Style Guide v2.3.1. Project rules below
add to it. Overrides and bypasses of generalized rules are listed under
"Generalized guide overrides" and nowhere else.

## Project facts

- **Purpose:** <one or two sentences>
- **Stack:** .NET <version>, <database>, <frontend if any>
- **Deployment:** <where it runs; data residency decision (ST-PRIV-03)>
- **Auth:** <identity approach; passkeys offered? (ST-SEC-13)>
- **Tenancy:** <single-tenant / multi-tenant; tenant isolation rule>

## Project rules

- **Transport (ST-MSG-04):** <Redis Pub/Sub / Streams / broker choice and why>
- **API versioning (ST-API-05):** <contract versioning approach>
- **Caching (ST-PAT-07):** <what is cached, TTLs, invalidation triggers>
- **Money (ST-MONEY-02):** <rounding mode at each boundary, or "no money handling">
- **Time (ST-TIME-03):** <calendar library decision for recurrence, or "instants only">
- **Domain rules:** <invariants reviewers must enforce, one per bullet>

## Working in adopted code

- Touchpoints on grandfathered code are additive-only. Reuse by
  duplication first; extracting shared code from grandfathered
  files needs explicit approval recorded here.
- Mirrored copies (for example a copied test project beside the
  original) carry a byte-parity assertion test, or they drift.
- Package versions live in `Directory.Packages.props` (central
  management). Inline `PackageReference` versions are migration
  debt: `zh adopt --migrate-cpm` centralizes them.

## Generalized guide overrides

<!-- No tags yet. Add OVERRIDE (DEFAULT rules), BYPASS (REQUIRED rules,
     with approver and review date) or BYPASS-LIB (one package) lines
     here. Examples live in the generalized guide's overrides template.
     Validate with the bypass-tag validator before merging changes. -->

## Open decisions

| # | Question | Default until decided |
|---|---|---|
| 1 | <question> | <default> |
