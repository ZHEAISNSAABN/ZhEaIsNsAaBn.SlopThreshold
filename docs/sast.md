# SAST position: Semgrep, CodeQL, Sonar

SlopThreshold does not build a SAST engine. It integrates three
layers, each with a named job (guide ST-SEC-16):

| Layer | Tool | When | What it proves |
|---|---|---|---|
| Fast pattern/taint | Semgrep CE, committed house rules | every PR (`zh sast` in `check`/`pr`/`release`) | known-bad shapes in changed code, in seconds |
| Deep whole-program | CodeQL (`zh codeql`) | PRs to UAT/Prod, manual dispatch | cross-function taint the pattern layer cannot see |
| Compensating control | Sonar taint rules | CI, where configured | the named substitute where CodeQL licensing blocks private repos |

## Rules of the Semgrep layer

- Rules are **committed in the repo** as `.semgrep.yml` (or
  `.semgrep/rules.yml`). `zh sast` never passes a remote or
  `auto` config: a fetched rule set is unpinned code running at
  gate time, and its verdicts change without a diff.
- No committed rules means `zh sast` skips and states this
  position. It never silently passes: secrets scanning
  (gitleaks) is not SAST, and a green `zh check` without rules
  says so in the sast row.
- Rules present but Semgrep not installed also skips, naming the
  install (`pip install semgrep`) and whether a workflow step
  runs it, so CI decides.
- ERROR-severity findings fail; lower severities warn by
  file:line and rule id. House rules should start from the
  injection classes the stack actually has (SQL string building,
  shell command construction, unsafe deserialization, template
  injection), not from importing a whole public registry
  unreviewed.

## Type gate companion

`zh types` is the named type gate across stacks: Python runs
mypy (or pyright when configured and installed) with strict on
changed files; .NET audits `AnalysisLevelSecurity` and
`Nullable` in `Directory.Build.props`/csproj (ST-DEP-11,
ST-BUILD-03), because CA security rules are mostly off by
default and a green build alone proves nothing about them;
TypeScript/Angular audits `strict` and `strictTemplates`
(ST-FE-NG-01) and runs a declared npm `typecheck` script.
Explicitly disabling any of these fails; absence warns by name
so adopters ratchet up instead of being blocked on day one.
