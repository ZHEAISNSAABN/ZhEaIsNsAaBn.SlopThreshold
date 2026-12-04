<p align="center"><img src="https://hassanragai.dev/uikit/brand/logo/ribbon-256.png" alt="ZhEaIsNsAaBn" width="128"></p>

# SlopThreshold

**The threshold slop doesn't cross.**

SlopThreshold is a code-quality enforcement system: a 266-rule style guide
for .NET and frontend stacks, build-time enforcement packs, git hooks and CI
gates, and an AI review skill. This package ships the `zh` command line —
the deterministic layer that runs the same checks locally, in hooks and in
CI.

```bash
pip install slopthreshold
zh adopt app        # install the packs, starter guide, tools and hooks
zh doctor           # check your wiring
zh check            # tags + health + format + lint + secrets
zh pr               # local mirror of CI
```

Highlights:

- **Style-guide tags**: validates `OVERRIDE` / `BYPASS` tags against the
  generalized guide (tiers, approvers, expiry, scopes).
- **Package health gate**: grades NuGet/npm pins for licence, maintenance
  freshness and known vulnerabilities (OSV), with recorded evidence.
- **Size thresholds**: method 50 lines, class 500, cognitive complexity 15 —
  enforced by the bundled packs so AI-written code cannot sprawl.
- **Sonar drift + metrics**: compares your SonarQube profile with the local
  pack and mines repeat findings into pack improvements.

Full documentation: https://hassanragai.dev/Documentations/SlopThreshold/
Source: https://github.com/ZHEAISNSAABN/ZhEaIsNsAaBn.SlopThreshold
