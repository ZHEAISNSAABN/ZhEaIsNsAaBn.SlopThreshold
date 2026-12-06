# ZhEaIsNsAaBn SlopThreshold

**The threshold slop doesn't cross.**

SlopThreshold keeps code quality from depending on who reviewed the
change. It does three things:

1. **It writes the rules down.** One style guide with stable rule IDs
   (the [Style Guide](style-guide.md), 279 rules), so "good code" is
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
3. [Run your first review](first-review.md) — five minutes, real report.
4. [Adopt SlopThreshold in a repo](adopt.md) — the `zh` CLI, packs,
   hooks, and CI gates.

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

## Status

Beta. The first stable release is v2.3.0. Until it lands, prerelease
builds are on PyPI (`pip install --pre slopthreshold`) and these docs
track the Dev branch.

## Reference

- [Style Guide](style-guide.md) — the 279 rules, the OVERRIDE/BYPASS
  tag system, the ZhEaIsNsAaBn library map, the dependency health gate.
- [AI hooks](ai-hooks.md) — run the deterministic checks on every
  AI edit.
- [Build reports](https://hassanragai.dev/BuildReports/slopthreshold/)
  — this repo's own gate results, coverage, and badges.
