# Troubleshooting

## Install found the wrong skills, or none

Run `npx skills add ZHEAISNSAABN/ZhEaIsNsAaBn.SlopThreshold --list`.
You should see exactly three skills: `slopthreshold-review`,
`slopthreshold-review-sonar`, and
`slopthreshold-review-zheaisnsaabn`. If you see old names
(`stack-code-review*`), your clone or cache is stale — reinstall
from the repo; old edition folders are not updated.

## Install fails with a YAML error

Older builds shipped a skill description that broke YAML parsing.
Update to the current repo state and reinstall; the generator now
validates the frontmatter it emits. If the error names a file under
`skills/`, delete the previously installed copy first, then
reinstall.

## Which edition did I install?

Check your tool's skills folder for `slopthreshold-review*`. The
folder name is the edition. Not sure which you need?
[Choose your review edition](choose-edition.md).

## The review re-reports style nits

That means the automatic layers are not running, so the review is
covering for them. Run `zh check` (or your CI) first, fix what the
machines own, then re-review. See [Adopt](adopt.md).

## `zh` command not found

The CLI comes from the pip package: `pip install --pre
slopthreshold`, then `zh doctor`. In repos adopted with
`zh adopt --pip`, run `scripts/install-tools.sh` once to create
`.venv-tools`, or call `scripts/zh.sh` directly.

## `zh drift` says my Sonar profile disagrees

That is the drift check doing its job: your Sonar C# profile and
the EditorConfig pack judge differently. Align the profile, or
record the intentional deviations in the drift allowlist with a
reason per rule. See [SonarQube](sonar.md).

## A BYPASS tag is reported as invalid

A bypass needs three things: the rule ID, a reason, and an approver
with a review date no more than 12 months out. Missing or expired
pieces count as no bypass. `zh tags` names the exact problem.
