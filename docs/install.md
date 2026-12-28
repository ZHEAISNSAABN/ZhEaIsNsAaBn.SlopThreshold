# Install the review skill

First [choose your edition](choose-edition.md). Then install it into
your AI coding tool.

## Claude Code (and other Agent Skills tools)

The skills in this repo follow the Agent Skills standard, so one
command installs them into Claude Code, Cursor, Codex, and other
compatible tools:

```bash
npx skills add ZHEAISNSAABN/ZhEaIsNsAaBn.SlopThreshold -s slopthreshold-review -a claude-code -g -y
```

Replace `slopthreshold-review` with your edition:

- Core: `-s slopthreshold-review`
- Sonar: `-s slopthreshold-review-sonar`
- ZhEaIsNsAaBn Libraries: `-s slopthreshold-review-zheaisnsaabn`

Flags: `-s` picks the skill, `-a` picks the agent tool, `-g`
installs globally (all your projects), `-y` skips confirmation
prompts. Drop `-g` to install into the current project only.

To see what the repo offers before installing:

```bash
npx skills add ZHEAISNSAABN/ZhEaIsNsAaBn.SlopThreshold --list
```

You should see exactly three skills. If you see more, or an install
fails with a YAML error, see [Troubleshooting](troubleshooting.md).

## Muse

Muse users install the same editions from the repo's `skills/`
tree; the ZhEaIsNsAaBn Libraries edition is the one Muse
maintainers run against ZhEaIsNsAaBn repos.

## No install: use it manually

The skill is plain Markdown. You can hand the edition's `SKILL.md`
(under `skills/<edition>/` in this repo) to any AI agent together
with a diff and ask it to follow the review. Manual use works, but
installation is better: the agent loads the right references only
when your code triggers them, instead of reading everything up
front.

## The `zh` CLI (for adopting SlopThreshold in a repo)

The review skill judges code. The `zh` CLI enforces the rules
automatically. It needs Python 3.11 or newer. Bootstrap it once
(2.9.0 live, 2.9.1 in preparation), then plain `zh` works anywhere:

```bash
pipx run slopthreshold self-install
zh doctor
```

### pipx not installed?

`pipx` is not part of Python — a fresh machine usually does not
have it, and the command above fails with "pipx is not recognized"
(Windows) or "command not found" (Unix). Install pipx first, put
its bin folder on PATH, then open a **new terminal** (PATH changes
do not reach already-open terminals):

Windows (PowerShell or cmd):

```bat
py -m pip install --user pipx
py -m pipx ensurepath
```

Unix (macOS/Linux):

```bash
python3 -m pip install --user pipx
python3 -m pipx ensurepath
```

Close the terminal, open a new one, and verify before continuing:

```bash
pipx --version
pipx run slopthreshold self-install
zh doctor
```

If `pipx --version` still fails in the new terminal, `ensurepath`
could not update your PATH (common with managed/enterprise
profiles): run pipx through Python instead —
`py -m pipx run slopthreshold self-install` on Windows,
`python3 -m pipx run slopthreshold self-install` on Unix. That
works without any PATH change.

No pipx at all is also fine — install zh directly with pip:

```bash
py -m pip install --user slopthreshold   # Windows
python3 -m pip install --user slopthreshold  # Unix
zh self-install
zh doctor
```

If `zh` is then "not recognized", pip's user Scripts folder is not
on PATH: run `py -m site --user-base`, add its `Scripts` subfolder
(Windows) or `bin` subfolder (Unix) to PATH, open a new terminal,
and retry. See also
[Troubleshooting: `zh` command not found](troubleshooting.md).

`zh self-install` puts a small delegating wrapper on PATH (Windows:
`%LOCALAPPDATA%\Microsoft\WindowsApps\zh.cmd`, no admin needed;
Unix: `~/.local/bin/zh`) plus a per-user global fallback in `~/.zh`.
Inside a repo that pins zh in `.venv-tools`, the wrapper runs the
repo's pinned version — no more `\.venv-tools\Scripts\zh.exe`.
Outside a pinned repo it runs the global fallback and says so, with
its version, so drift is never silent. `zh --version` shows which
zh answered. Bootstrap commands (`zh update`, `zh self-install`,
`zh --version`) route to the global zh when the repo pin predates
them (pre-2.4.0, or no pin file), announced on stderr — an old
pinned zh cannot strand you without an update path. Repos carrying
vendored tools without `requirements-tools.txt` have no pin to
move: `zh update --local` says so and names the re-adopt path
(`zh adopt --template ... --smell ...`), which rewrites the
vendored tools and creates the pin. `zh update` refreshes only the global fallback. A repo's
local version never updates automatically: run `zh update --local`
inside the repo to move its `requirements-tools.txt` pin to the
global version (`--to X.Y.Z` for an explicit one) and reinstall
`.venv-tools`; hash-pinned files get fresh PyPI hashes or the
update stops. A `zheaisnsaabn==X` companion pin in the same file
moves with it (the meta-package pins `slopthreshold==X`, so moving
only one would leave pip an unsatisfiable pair), with its own
hashes when the file is hash-pinned. In non-smelly repos that
stays invisible; otherwise commit the pin diff. The same command
rewrites baked CI workflow pins (`slopthreshold==X` or
`zheaisnsaabn==X` in `.github/workflows/` or
`azure-pipelines*.yml`, the semi-smelly shape) so local and CI
never grade with different versions; a repo with only a CI pin and
no local pin file is updated the same way.

Beta pins are exact or nothing: a prerelease such as
`2.9.1.dev123` sorts before the stable release it precedes, so
`pip install --pre slopthreshold` and an unpinned
`zheaisnsaabn` meta-package both resolve the latest stable, not
the beta. Install a beta with the exact pin of the beta you
mean (`pip install "slopthreshold==2.9.1.dev123"` is the shape);
`zh doctor`'s pin
row warns when a prerelease pin or a newer global version makes
that trap live. `zh self-uninstall` removes the wrapper
(`--purge` also removes `~/.zh`). `zh adopt` also installs the
wrapper if missing — it is per-user, never a repo artifact, so
non-smelly adoption stays invisible in git.

Then see [Adopt SlopThreshold in a repo](adopt.md). Adopting into an
employer or client repo? Use the non-smelly form so nothing visible
lands in their tree: `zh adopt app --template stealth --smell
non-smelly` records your feature decisions locally and keeps every
artifact out of git.

## Next

[Run your first review](first-review.md).

## Scope and scanner warnings

Know which scope you are picking. With `-g` the skill installs into
your user profile and applies everywhere; without it, the install is
project-scoped (`.agents/skills/`, an agent symlink, and
`skills-lock.json` in that repo). Project scope inside an employer or
client repo duplicates a global install and leaves untracked files
next to their code — keep those paths out of commits (for example via
`.git/info/exclude`) unless the team adopted SlopThreshold itself.

Edition choice matters the same way: Core is the neutral reviewer;
the ZhEaIsNsAaBn Libraries edition adds the house library map and is
meant for ZhEaIsNsAaBn repos, not employer codebases.

Some skill scanners flag this skill. Dated status, per scanner:
Snyk reported Critical Risk at Claude Code install time on
2026-12-15, judged a false positive; Gen reported Safe and Socket
reported 0 alerts, with no date recorded in this repo, so neither
is quoted as current. The skill is Markdown only — no scripts,
hooks, or tool permissions — and the flag reacts to the security
vocabulary a review guide must contain (secrets, tokens, CI
credentials, prompt-injection rules). Read the installed files
before trusting any scanner verdict, including ours. The trust
boundary, pre-publish scanner pair, stale-audit rule, and appeal
packet live in [Skill scanners](skill-scanners.md).

## Report formats and pre-commit

`zh check --sarif zh.sarif` also writes findings as SARIF 2.1.0,
which GitHub Code Scanning (`upload-sarif`), GitLab Ultimate
SARIF ingestion (`artifacts:reports:sarif`, producing job must
succeed, so capture the `zh` exit code and gate separately) and
IDE SARIF viewers consume. Azure Pipelines has no native SARIF
code-scanning ingestion (the SARIF SAST Scans Tab extension
renders a `CodeAnalysisLogs` artifact), so for Azure - and for
GitLab test reports on every tier - `zh check --junit
zh-junit.xml` writes JUnit XML: Azure `PublishTestResults@2`
with `testResultsFormat: JUnit`, GitLab
`artifacts:reports:junit`. One testcase per check, counts
mirror the verdict, and a warn passes with its detail in
`system-out` because JUnit has no warning state; SARIF keeps
the warning level. The terminal report and exit code stay
primary in every system. Rule IDs in SARIF are the guide IDs
(`ST-FMT-13`) when a finding names one, else `zh/<check>`. The
full position, with pipeline shapes, is in
[Gap closure](gap-closure.md).

The repo root carries `.pre-commit-hooks.yaml`, so the pre-commit
framework can consume zh as a provider (`zh-check`, `zh-chars`,
`zh-msg`). zh itself installs from PyPI at a pinned version
(`pipx install slopthreshold==<version>`); keep that pin equal to
the CI pin.
