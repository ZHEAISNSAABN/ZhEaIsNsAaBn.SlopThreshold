# <Project> Frontend — Style Guide

This project adopts the Generalized Style Guide v2.3.1 (Part 2, plus the
Angular addendum where Angular is used). Project rules below add to it.
Overrides and bypasses of generalized rules are listed under
"Generalized guide overrides" and nowhere else.

## Project facts

- **Framework:** <Angular version / React / other>
- **Locales:** <for example ar (RTL) and en (LTR); default locale>
- **API:** <base URL shape; envelope type; generated-types source (ST-FE-API-01)>
- **Theme:** <token set (UiKit --zh-* or project tokens); dark mode stance>

## Project rules

- **Selector prefix (ST-FE-NG-02):** <app prefix set in angular.json, or n/a>
- **i18n (ST-FE-NG-10):** <per-locale builds / runtime switching decision>
- **Forms (ST-FE-NG-12):** <Signal Forms for new forms; reactive exceptions>
- **Performance budgets (ST-FE-PERF-01):** <per-route budgets and CI check>
- **Libraries consumed:** <page-model / page-builder / UiKit versions>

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

<!-- Add OVERRIDE (DEFAULT rules), BYPASS (REQUIRED rules, with approver
     and review date) or BYPASS-LIB (one package) lines here. Validate
     with the bypass-tag validator before merging. -->

- BYPASS ST-FE-DEP-01: rxjs 7.8.2 stays pinned while RxJS 8 is not stable (latest stable sits outside the health-gate window) -- approved: Hassan Ragai, review: 2027-06-01

## Open decisions

| # | Question | Default until decided |
|---|---|---|
| 1 | <question> | <default> |
