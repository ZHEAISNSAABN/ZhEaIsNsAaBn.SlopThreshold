# Quickstart: five minutes to a gated repo

Goal: install `zh`, preview adoption on a worked example, then adopt
your own repo with a plan you have already read. Nothing here writes
to your repo until step 4.

## 1. Install the CLI (1 minute)

Needs Python 3.11 or newer. No pipx yet? See
[Install](install.md#pipx-not-installed).

```bash
pipx run slopthreshold self-install
zh doctor
```

`zh doctor` should report the CLI version and your stack. If `zh` is
not found, open a new terminal first (PATH changes need one), then
see [Troubleshooting](troubleshooting.md).

## 2. Preview on the worked example (1 minute)

Clone this repo and run the adopt plan against the bundled example
tree (`examples/quickstart/`, a tiny Python package with tests):

```bash
git clone https://github.com/ZHEAISNSAABN/ZhEaIsNsAaBn.SlopThreshold.git
cd ZhEaIsNsAaBn.SlopThreshold/examples/quickstart
zh adopt --plan --template minimal --smell semi-smelly
```

The plan lists every feature group as `[on]` or `[off]`, whether it
is `committed` (shared config), `local` (your machine only), or
`skipped`, and every file it would create. It ends with
`Plan only: nothing written.` The full expected output is in the
[example README](../examples/quickstart/README.md).

## 3. Pick template and smell (1 minute)

- Template: `stealth` (hooks and local checks only), `minimal`
  (recommended start: gates plus shared config), `full` (everything,
  including CI workflows and CODEOWNERS).
- Smell: `smelly` commits everything, `semi-smelly` commits only
  shared config, `non-smelly` commits nothing and uses
  `.git/info/exclude` instead of the shared `.gitignore`.

In a shared or employer repo where adoption must stay invisible,
start `stealth` x `non-smelly`. In your own repo, `minimal` x
`semi-smelly` is the balanced start. Bare non-interactive `zh adopt`
defaults to the safe `stealth` x `non-smelly`; it never guesses the
loud option.

## 4. Adopt your repo (1 minute)

```bash
cd your-repo
zh adopt --plan --template minimal --smell semi-smelly   # read the plan
zh adopt --template minimal --smell semi-smelly          # apply it
zh doctor                                                # verify wiring
```

Your choices are recorded in `zh.json`. New feature groups added by
later releases arrive as pending decisions, default off, until you
agree to them; nothing switches itself on.

## 5. Run the gates (1 minute)

```bash
zh check    # everyday composite
zh pr       # before opening a pull request
```

Each gate names the rule it enforces (for example ST-GATE-09
dead code, ST-DEP-14 packaging/EOL), so a failure points at the
[Style Guide](style-guide.md) line that explains it. Pre-existing
debt is grandfathered by the baseline written at adopt time; new
debt is what fails.

## Undo

```bash
zh purge --plan   # preview removal
zh purge --yes    # remove local machinery
```

Add `--tracked` to also delete committed adoption artifacts. See
[Adopt in a repo](adopt.md) for the full reference, and
[First review](first-review.md) for the AI review skill.
