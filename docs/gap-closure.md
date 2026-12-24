# Gap closure: depth-4 audit, slices A-O

On 2026-12-22 a depth-4 gap remake ranked the fifteen largest
misses in SlopThreshold's gate coverage. Slices A-O closed them
one at a time. This page is the audit trail: every ranked item,
the slice and pull request that closed it, the gate that now
carries it, and what was deliberately left out, with the trigger
that would reopen each left-out. No release is implied by this
page; merging and publishing stay separate decisions.

State at slice O: slices A-G are merged to Dev. Slices H-O are
a stacked pull-request chain awaiting merge in order
(#181, #182, #183, #184, #185, #186, #187, #188), each based on
the previous slice, so the chain lands bottom-up and no slice
is reviewed against a tree that lacks its predecessors.

## The fifteen ranked items

| # | Ranked miss | Slice | PR | Gate / surface | State |
|---|---|---|---|---|---|
| 1 | SARIF output + pre-commit provider manifest | slice A | #174 | `zh check --sarif`, `.pre-commit-hooks.yaml` | merged |
| 2 | Agent-config security audit (MCP, hooks, permissions, invisible Unicode) | slice B | #175 | `zh agent-config` standing audit | merged |
| 3 | Malicious-package and slopsquatting admission | slice C | #176 | `zh deps` admission for Python, NuGet and npm | merged |
| 4 | Server-side gate reality + cross-workflow trust | slice D | #177 | `zh ci` required-check and trust grading | merged |
| 5 | Type-checking gate across stacks | slice E | #178 | `zh types` (.NET and TypeScript config audit) | merged |
| 6 | SAST position beyond secrets | slice E | #178 | `zh sast` (Semgrep CE, committed house rules) | merged |
| 7 | Diff coverage + .NET/Angular mutation | slice F | #179 | `zh coverage`, `zh mutation` (Stryker) | merged |
| 8 | Skill-scanner flag handling (stale audits, appeal packet) | slice G | #180 | `zh skill-scan` | merged |
| 9 | Distribution drift (PyPI text, changelog, deprecation) | slice A | #174 | CHANGELOG, [deprecation policy](deprecation.md), corrected PyPI counts | merged |
| 10 | Declared architecture dependency rules | slice H | #181 | `zh arch` | stacked |
| 11 | EF Core / SQL Server migration safety | slice I | #182 | `zh migrations` | stacked |
| 12 | Hold-the-line semantics (suppression expiry, stable fingerprints, ceilings) | slice J | #183 | `zh gate-semantics` | stacked |
| 13 | Resolver binding / lockfile integrity | slice K | #184 | `zh resolver` | stacked |
| 14 | Test-oracle smells + flaky lifecycle | slice L | #185 | `zh test-oracle`, `zh flaky` | stacked |
| 15 | Config and IaC lint pack | slice M, slice N | #186, #187 | `zh config-lint`, `zh iac` | stacked |
| - | Final closure audit, JUnit report output, docs pin fix | slice O | #188 | this page, `zh check --junit`, `zh docs-drift` green | stacked |

Two ranked items share a slice by design: item 9 (distribution
drift) rode with slice A because the changelog and deprecation
policy are what make a new report format safe to ship, and
items 5 and 6 share slice E because both are "name the gate the
stack already implies" work. Item 15 split across slices M and
N because config files and infrastructure files fail in
different ways and deserved separate review. Slice O adds no
new gate; it audits the map, settles the report-format position
below, and fixes the one pre-existing `zh docs-drift` failure
(a beta-pin example in [Install](install.md) whose base version
no longer matched VERSION).

Every new gate from slices H-N is opt-in and default off for
existing adopters, per the deprecation policy: an upgrade never
silently starts failing a repo that did not opt in.

## Report formats: SARIF and JUnit

Findings have three machine-readable exits, and each CI system
ingests a different subset natively. The position, verified
against vendor documentation at slice O:

- **SARIF 2.1.0** (`zh check --sarif zh.sarif`): GitHub Code
  Scanning ingests it natively (`upload-sarif`), and IDE SARIF
  viewers read it anywhere. GitLab ingests SARIF into
  vulnerability management from Ultimate 19.2
  (`artifacts:reports:sarif`); the producing job must complete
  successfully for GitLab to process findings, and `zh` exits
  1 when a check fails, so a GitLab job that wants ingestion
  captures the exit code, lets the report job succeed, and
  gates in a separate job. Azure Pipelines has no native SARIF
  code-scanning ingestion: the SARIF SAST Scans Tab extension
  renders a published `CodeAnalysisLogs` artifact, which is an
  extension dependency, not a platform format.
- **JUnit XML** (`zh check --junit zh-junit.xml`, slice O): the
  test-report format both Azure and GitLab ingest natively on
  every tier - Azure via `PublishTestResults@2` with
  `testResultsFormat: JUnit`, GitLab via
  `artifacts:reports:junit`. One testcase per check, so the
  counts mirror the verdict: fail is a failure, skip is
  skipped, pass passes. JUnit has no warning state, so a warn
  passes with its detail in `system-out`; SARIF is the format
  that preserves warning level. The terminal report and the
  exit code stay primary in every system; reports are display,
  never a second gate.

Azure Pipelines shape:

```yaml
- script: zh pr --junit zh-junit.xml
  condition: always()
- task: PublishTestResults@2
  condition: always()
  inputs:
    testResultsFormat: JUnit
    testResultsFiles: zh-junit.xml
```

GitLab CI shape:

```yaml
zh:
  script: zh pr --junit zh-junit.xml
  artifacts:
    when: always
    reports:
      junit: zh-junit.xml
```

## Deliberate exclusions

Named in the depth-4 remake and still excluded, on purpose:

- **AI-authorship detector**: unreliable verdicts on authorship
  are worse than none; attribution trailers and review carry
  this instead.
- **C2PA / provenance signing for code**: signing proves origin,
  not quality, and zh ships no signer or key story.
- **Debt dollars / SQALE-style score**: a single money number
  hides which gate failed; counts per check stay the report.
- **LSP server / VS Code extension now**: the CLI plus hooks
  cover edit-time; an editor surface is a second product.
  Trigger: adopters asking for in-editor findings by name.
- **Enterprise SSO / hosted control plane**: zh is a local and
  CI tool; identity belongs to the CI system running it.
- **MegaLinter-style bundle**: zh wraps named tools with named
  skips; it does not vendor a linter zoo.
- **Own vulnerability database**: `zh deps` and `zh health`
  grade pins against existing sources; zh maintains no CVE
  data of its own.

## Named left-outs and their triggers

Real gaps, left out until their trigger fires. Each reopens as
its own slice, not as silent scope creep in another change:

- **Azure/GitLab native security formats** (GitLab
  `gl-sast-report.json` and codequality/Code Climate JSON;
  Azure extension-tab SARIF): SARIF plus JUnit cover GitHub,
  GitLab Ultimate, Azure test reports and every tier's test
  tab. Left out because a third and fourth serialization of
  the same findings is drift surface. Trigger: an adopter on
  GitLab below Ultimate (or before SARIF ingestion) who needs
  findings in the Security tab or the merge-request
  code-quality widget; then emit that format from the same
  findings list, behind the same `--sarif`/`--junit` shape.
- **GraphQL / proto breaking-change diff**: `zh api-diff`
  grades the Python and C# public surface; GraphQL schemas and
  `.proto` contracts are not graded. Trigger: an adopter repo
  where a schema or proto file is a shipped contract changed
  in pull requests; then grade it inside the api-diff opt-in
  with the stack's own checker when installed (buf breaking,
  GraphQL Inspector class tools), named skip when missing.
- **DAST (dynamic scanning)**: zh is static and offline; it
  never runs or probes the adopter's application. Trigger: a
  deployed staging target with a named owner and an auth
  story; then a ZAP-baseline-class scan belongs in
  `zh release` or a nightly job, never `zh pr`, reporting
  through SARIF/JUnit like every other gate.

## How this closure was verified

Slice O's tests (`tools/test_zh_gap_slice_o.py`) pin the JUnit
mapping (counts, failure/skip/warn shapes, XML escaping,
repo-confined writes), the install-page beta pin against
VERSION, and this page's slice/PR map. `zh docs-drift` grades
the docs claims on this page like every other page.
