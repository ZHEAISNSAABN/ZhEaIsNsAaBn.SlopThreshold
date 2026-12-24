# Diff coverage and mutation: proving tests notice

Coverage says lines ran; mutation score says tests would notice
if the code changed. SlopThreshold grades both from the reports
the repo's own test run already produced - it runs no coverage
or mutation engine of its own beyond invoking the repo's.

## Diff coverage (`zh coverage`, ST-TEST-06 / ST-GATE-01)

The guide requires at least 80% coverage on new code. `zh
coverage` measures exactly that: executable lines the diff
changed, intersected with the coverage report, instead of a
whole-repo percentage old code can hide behind.

- Reports read: Cobertura XML (coverlet, .NET), lcov
  (Angular/Jest/Karma), coverage.py JSON (Python). Shards merge
  by union of hits, so per-project coverlet output and split CI
  test runs grade as one.
- Default discovery looks for `coverage.cobertura.xml`
  (including `TestResults/*/coverage.cobertura.xml`),
  `coverage/lcov.info`, `lcov.info`, and `coverage.json`.
  Set `coverage.reports` in `zh.json` (or
  `.slopthreshold/coverage.json`) to explicit paths/globs when
  the layout differs.
- Report integrity is part of the gate: a report older than a
  changed source file is stale and fails by name (re-run tests
  with coverage), and a changed source file absent from every
  report counts its changed lines as uncovered instead of
  vanishing from the denominator. Test files, generated output,
  and `Migrations/` are excluded; `coverage.exclude` adds globs.
- Opt-in: a direct `zh coverage` always runs; in `zh pr` it
  skips until coverage config exists. The default 80% threshold
  warns; an explicitly configured `min_diff_percent` (or
  `"fail_below": true`) fails below it. Raise it as coverage
  improves, never lower it to go green.

Typical producers: .NET `dotnet test --collect:"XPlat Code
Coverage"` (coverlet Cobertura), Angular/Jest `--coverage`
(lcov), Python `coverage json`.

## Mutation (`zh mutation`, ST-GATE-11)

Release/nightly only, never in the PR gate - it is too
expensive. Engines are the repo's own: mutmut for Python,
Stryker for .NET and JS/Angular.

- Stryker config is discovered at the root or in a project
  folder (Angular workspace `projects/*`, .NET solution
  subfolder), including `stryker.conf.mjs`/`stryker-config.cjs`.
- The run is scoped to changed files: Stryker.NET gets a
  `--mutate "**/File.cs"` pattern per changed C# file, StrykerJS
  a `--mutate` list of changed TS/JS files.
- Only a report written by this run grades it
  (`StrykerOutput/*/mutation-report.json` and the classic
  `reports/mutation/` paths, newest first). A stale report
  from an older run never produces today's score.
- The verdict names the files with the most survived or
  no-coverage mutants, so the next test to write is obvious.
- Default threshold 60 warns; a configured `min_score` fails
  below it.
