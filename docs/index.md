# ZhEaIsNsAaBn SlopThreshold

**The threshold slop doesn't cross.**

SlopThreshold keeps code quality from depending on who reviewed the
change. It does three things:

1. **It writes the rules down.** One style guide with stable rule IDs
   (the [Style Guide](style-guide.md), 332 rules), so "good code" is
   a document, not an opinion.
2. **It makes most rules automatic.** Editor and lint packs, git
   hooks, and CI checks catch the machine-checkable rules before a
   human ever sees them.
3. **It reviews what machines can't judge.** An AI review skill reads
   your diff and reports only the judgment calls: design, risk,
   honesty of the code.

## Start here

New to SlopThreshold? Take this path:

1. [Choose your review edition](choose-edition.md) — three editions,
   one question decides.
2. [Install the review skill](install.md) — one command.
3. [Quickstart](quickstart.md) — five minutes to a gated repo, with a worked example.
4. [Run your first review](first-review.md) — five minutes, real report.
5. [Adopt SlopThreshold in a repo](adopt.md) — the `zh` CLI, packs,
   hooks, and CI gates. Adoption is a recorded decision: template
   (stealth/minimal/full) × smell (smelly/semi-smelly/non-smelly),
   and `zh purge` removes it again.

Using SonarQube already? See [SonarQube](sonar.md). Something not
working? See [Troubleshooting](troubleshooting.md).

## The three layers

SlopThreshold checks code at three moments, cheapest first:

1. **While coding** — the packs (EditorConfig, ESLint, formatters).
   Violations fail in the editor or the local build, so they never
   reach review.
2. **At commit and CI** — deterministic scripts (`zh check`, `zh pr`)
   plus your CI gate. No AI tokens spent here.
3. **At review** — SonarQube (if you run it) and the review skill.
   The skill reports only what the first two layers cannot decide,
   and only about the diff in front of it.

Granular gates run standalone too: `zh tags`, `zh chars`, `zh git`,
`zh ci`, `zh health`, `zh drift`, `zh format`, `zh lint`, `zh secrets`,
`zh build`, `zh test`, `zh types`, `zh deps`, `zh agent-config`,
`zh suppressions`, `zh baseline`, `zh licenses`, `zh deadcode`, `zh complexity`,
`zh flaky`, `zh mutation`, `zh coverage`,
`zh docs-drift`, `zh api-diff`, `zh packaging`, `zh profile`,
`zh metrics`, `zh stats`,
`zh sast`, `zh codeql`, `zh skillspector`, `zh skill-scan`, `zh arch`,
`zh migrations`, `zh gate-semantics`, `zh resolver`,
`zh test-oracle`, `zh config-lint`, `zh iac`,
`zh pr-description`;
composites are `zh check`, `zh pr`
and `zh release`.

## Status

Released. Stable releases are on PyPI; bootstrap the `zh` CLI with
`pipx run slopthreshold self-install` and plain `zh` works anywhere
(see [Install](install.md)). These docs serve Prod with Dev
fallback.

## Reference

- [Style Guide](style-guide.md) — the 332 rules, the OVERRIDE/BYPASS
  tag system, the ZhEaIsNsAaBn library map, the dependency health gate.
- [AI hooks](ai-hooks.md) — run the deterministic checks on every
  AI edit.
- [Build reports](https://hassanragai.dev/BuildReports/slopthreshold/)
  — this repo's own gate results, coverage, and badges.
- [Gap closure](gap-closure.md) - the depth-4 audit: fifteen
  ranked misses mapped to slices A-O, the SARIF/JUnit
  report-format position, and the named left-outs with their
  reopening triggers.
