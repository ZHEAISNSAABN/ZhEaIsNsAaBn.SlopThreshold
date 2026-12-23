# Deprecation policy

Consumers pin SlopThreshold in CI, lockfiles, baselines and
suppressions, so its surface changes slowly and loudly.

## What is covered

- CLI commands and flags (`zh check --diff`, `--skip-group`, ...)
- `zh.json` schema keys (adopt features, gate config, exemptions)
- Guide rule IDs (`ST-FMT-13`, ...): an ID is never reused for a
  different rule; a retired rule keeps its ID reserved.
- Baseline/suppression file formats under `.slopthreshold/`
- Adopt feature-group IDs and template/smell names

## How a removal happens

1. Announce in CHANGELOG under Unreleased, naming the replacement.
2. Warn at runtime for at least one minor release (the old form
   still works; the warning names the new form).
3. Remove only in the next major release.

New gates and feature groups default off for existing adopters
(pending-decision), so an upgrade never silently starts failing a
repo that did not opt in. Behaviour changes that can flip an
existing verdict are minor-version changes at minimum and are
called out in the changelog entry for that release.

## Beta pins

Dev/UAT prereleases sort before the stable they precede
(`2.7.0.dev123` < `2.7.0`), so `--pre` alone resolves stable.
Install betas by exact pin: `pip install slopthreshold==2.7.0.dev123`.
