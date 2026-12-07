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
automatically. Install it with pip:

```bash
pip install --pre slopthreshold
zh doctor
```

`--pre` is needed while SlopThreshold is in beta. Then see
[Adopt SlopThreshold in a repo](adopt.md).

## Next

[Run your first review](first-review.md).
