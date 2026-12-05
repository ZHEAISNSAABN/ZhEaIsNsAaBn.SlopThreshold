# Choose your review edition

The review skill ships in three editions. They share the same review
method; each edition adds one source of evidence. Pick by answering
two questions about your repo:

| Question | If yes | If no |
|---|---|---|
| Does your repo use ZhEaIsNsAaBn libraries (`ZhEaIsNsAaBn.*` NuGet packages or `@zheaisnsaabn/*` npm packages)? | **ZhEaIsNsAaBn Libraries** | keep going |
| Do you run SonarQube on this repo? | **Sonar** | **Core** |

## The editions

### Core — `slopthreshold-review`

For any repo. Reviews the code and the diff in front of the agent:
design, correctness, security judgment, test honesty. Needs no
accounts, no tokens, no servers. Start here if you are trying
SlopThreshold for the first time.

### Sonar — `slopthreshold-review-sonar`

Everything in Core, plus SonarQube evidence: the review reads your
Sonar gate, open issues, coverage, and duplication, and never
re-reports what Sonar already flagged. Pick this when SonarQube
already scans your repo.

### ZhEaIsNsAaBn Libraries — `slopthreshold-review-zheaisnsaabn`

Everything in Sonar, plus the ZhEaIsNsAaBn library map: the review
knows which house package owns which job (errors, logging, data
access, testing) and flags hand-rolled duplicates of an available
library. Pick this when your repo builds on ZhEaIsNsAaBn libraries.

## Not sure?

Install **Core**. It detects SonarQube and ZhEaIsNsAaBn signals in
your repo at review time and tells you when a bigger edition would
see more. You can switch editions later with the same install
command and a different `-s` value — see [Install](install.md).

## Old names

Before v2.3.0 the editions were named `stack-code-review`,
`stack-code-review-sonar`, and `stack-code-review-full`. They map to
Core, Sonar, and ZhEaIsNsAaBn Libraries. If you installed an old
name, reinstall with the new one; the old folders are not updated.
