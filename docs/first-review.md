# Run your first review

You need: the skill installed ([Install](install.md)) and a change
to review — a pull request, a branch, or a diff. Five minutes is
enough for the first run.

## Ask for the review

Open your AI tool in the repo and ask in plain words. These prompts
work well:

- "Review this pull request with SlopThreshold."
- "Review the diff on this branch. Report only judgment findings,
  not style nits the analyzers own."
- "Review the whole repo with SlopThreshold and give me the verdict
  first."

For a whole-repo review, the skill works best after your
deterministic checks have run (`zh check` or your CI), so it spends
its attention on judgment instead of re-reporting machine findings.

## Read the report

Every report starts with a verdict, then findings grouped by
severity:

- **BLOCKER** — merging would break something real: data loss,
  security hole, broken contract. Fix before merge.
- **HIGH** — a required rule broken, or a design choice that will
  hurt soon. Fix, or record an approved exception (see
  [Adopt](adopt.md)).
- **MEDIUM** — worth fixing in this change if it is cheap; otherwise
  schedule it.
- **LOW** — polish. Take it or leave it.

Each finding names the rule it comes from (for example `ST-ERR-05`),
points at the file and line, and says what to change. Findings the
analyzers or SonarQube already own are not repeated — if the report
looks short, that usually means your automatic layers are doing
their job.

## What the review will not do

- It does not rewrite your code unless you ask it to fix findings.
- It does not re-litigate decisions your project guide records as
  approved exceptions; it checks the exception is still valid.
- It does not need your GitHub token, your Sonar token, or any
  account. It reviews what is in front of it. The Sonar edition
  reads Sonar results you provide or that your tooling exposes.

## Reviewing code your AI just wrote

An agent reviewing its own code shares the assumptions that produced
the defects, so the skill adds a fresh-session stage for code the
agent wrote itself. After your deterministic checks pass, it runs
`zh review-pack` to generate a mechanical evidence pack — git facts,
the diff, the guide rules the diff mentions (plus the full rule index), and check output, with
no author summary — and gives that pack to a new agent session that
has never seen the code. The fresh reviewer works three lenses
(correctness, silent failure, guide conflict); the author then
verifies every finding against the code before fixing anything.

Run it yourself any time:

```sh
zh review-pack --base Dev   # writes .slopthreshold/review-pack.md
```

Omit `--base` to pack uncommitted work. The pack is diff-scoped and
size-capped; files left out by the cap are named in the pack.

## After the first review

Fix the BLOCKERs and HIGHs, then ask for a re-review. Re-reviews are
incremental: the skill re-checks the changed hunks and confirms
earlier findings are gone, instead of starting over.

Ready to make the automatic layers carry most of this?
[Adopt SlopThreshold in a repo](adopt.md).
