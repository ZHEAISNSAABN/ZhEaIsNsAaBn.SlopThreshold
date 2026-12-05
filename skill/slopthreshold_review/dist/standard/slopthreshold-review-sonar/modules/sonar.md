# SonarQube module (load only when the repo uses SonarQube)

Detect SonarQube by any of: `sonar-project.properties`, a Sonar step in CI,
`SONAR_TOKEN`/`SONAR_HOST_URL` in the environment, or the user naming a
Sonar project. When none is present, skip this module entirely — never
invent Sonar findings.

## What Sonar owns, what you own

Sonar's quality gate owns machine-checkable rules (bugs, vulnerabilities,
code smells, duplication, coverage). Do not re-report Sonar issues as review
findings. Your job on top of Sonar:

- Judge what the gate cannot: architecture, domain correctness, contract
  design, test quality (not just coverage), and whether a "passed" gate is
  hiding a real risk (e.g. new-code coverage green while the changed logic
  is untested).
- Read the gate result as context: a failed gate is a finding about process
  (the PR is not mergeable), reported once, not per issue.

## Mining repeats into local enforcement

The highest-value Sonar move is moving repeat rules left into the build:

1. Query the project's issue history grouped by rule (Web API:
   `/api/issues/search?componentKeys=<key>&facets=rules&resolved=true` plus
   open issues). Rank rules by count.
2. For each top rule, find its local equivalent: a Roslyn/SonarAnalyzer
   severity in `.editorconfig` (C#), an ESLint/Stylelint rule (frontend),
   or a CI check. Propose promoting it so the violation fails locally
   instead of reaching Sonar.
3. Watch for PR-gate repeats specifically (issues on new code in recent
   PRs): those rules are the ones still leaking through local checks.

## Severity drift

Compare the Sonar quality profile's rule severities with the local
analyzer severities. Drift in either direction is a finding: local stricter
than Sonar wastes PR cycles on noise; Sonar stricter than local means
violations are only caught after push. Report drift as one process finding
with the differing rules listed, and recommend aligning local to Sonar for
gate-blocking rules.

## Token discipline

Pull Sonar data through its API or MCP tools in aggregated form (counts by
rule, gate status, new-code metrics). Never page through raw issue lists
into the review context; summarize first, then drill into at most a handful
of representative issues.
