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

"zh is not recognized" (Windows) or "command not found" (Unix)
means the wrapper is not on PATH yet, or this terminal predates
the PATH change. In order:

1. Open a **new terminal** and retry `zh --version`. PATH edits
   never reach already-open terminals — this alone fixes most
   cases right after installing pipx or running `zh self-install`.
2. Never bootstrapped? Follow
   [Install: pipx not installed?](install.md) — including the
   `py -m pipx run slopthreshold self-install` form that needs no
   PATH change, and the plain `pip install --user` fallback.
3. Bootstrapped but still missing? Check the wrapper exists:
   `%LOCALAPPDATA%\Microsoft\WindowsApps\zh.cmd` on Windows
   (that folder is on PATH by default), `~/.local/bin/zh` on Unix
   (add `~/.local/bin` to PATH if your shell does not). Re-run
   `zh self-install` from the pip-installed package to recreate it.
4. Inside an adopted repo, `scripts/zh.sh` (or
   `.venv-tools\Scripts\zh.exe` on Windows) always works without
   the global wrapper; run `scripts/install-tools.sh` once to
   create `.venv-tools`.

## `zh drift` says my Sonar profile disagrees

That is the drift check doing its job: your Sonar C# profile and
the EditorConfig pack judge differently. Align the profile, or
record the intentional deviations in the drift allowlist with a
reason per rule. See [SonarQube](sonar.md).

## A BYPASS tag is reported as invalid

A bypass needs three things: the rule ID, a reason, and an approver
with a review date no more than 12 months out. Missing or expired
pieces count as no bypass. `zh tags` names the exact problem.

## The character check flags my language's letters

Letters are not slop. The character check separates three buckets:
invisible/bidi/BOM characters fail everywhere (ST-FMT-14),
typographic characters such as smart quotes and em dashes fail in
code (ST-FMT-13), and human-language letters (Arabic, CJK, accented
Latin) are grouped warnings (ST-FMT-15). Declare your content
languages in `zh.json` so letters in content files count as
expected:

```json
{ "languages": ["en", "ar"] }
```

Letters inline in code still warn: move user-facing text to
localization resources - convention message files (`Messages*.cs`,
`Localization/`, `Resources/`, `i18n/`, `locales/`, `.resx`,
`.arb`) are recognized built-in, so the exemption travels with the
tool instead of living in a local-only `zh.json` that CI never
sees; declare extra shapes in `zh.json` `"message_files"` globs
(raw language letters there count as expected content, while
invisible and typographic characters still fail - narrower than
`chars_allow`; `"message_files_conventions": false` opts out), or
record an
`OVERRIDE ST-FMT-15` scoped to the files that genuinely need them.
Generated and gitignored files are never scanned. `zh chars
<file>...` grades only the named files, and `zh check --diff`
grades only changed files and lines - pre-existing findings in
untouched files never block a diff. CRLF that only exists in the
working tree because checkout conversion (core.autocrlf or
`eol=lf` attributes) rewrote an LF index blob is reported as an
info artifact, not an error; CRLF in the index itself still
fails.
