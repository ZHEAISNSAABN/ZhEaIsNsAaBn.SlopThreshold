# Direction-aware CI

The branch train is Dev -> UAT -> Prod. CI treats the two merge
directions differently:

- **Forward merges** (Dev->UAT, UAT->Prod), pushes, and manual runs
  always run the full heavy checks: SkillSpector, tool tests and
  docs build, SonarQube on the home runner, pack-self-test, CodeQL
  on promotion pull requests, and live proofs.
- **Backward sync merges** (Prod->UAT, Prod->Dev, UAT->Dev) skip the
  heavy steps only with identical-tree proof, decided by
  `tools/ci_direction.py` in a light first job:
  1. same-repo pull request whose head branch ranks above its base;
  2. the base commit is an ancestor of the head commit, so merging
     produces exactly the head tree - no new combined content;
  3. the head commit is reachable from the protected source branch;
  4. every required status check already has a successful run on
     that exact head commit, so the tree was gated when promoted.

Anything unproven runs full CI. In particular, if the lower branch
has moved on since the promotion, the merged tree is a new
combination and the sync pull request gets the full checks, and a
sync opened before the source branch push checks finish also runs
full.

Skipping happens at step level, not job level: each heavy job still
runs, prints the proof as a notice, and reports success. The branch
ruleset therefore sees real green required checks, never a skipped
job. The Sonar job also moves off the home runner for a proven sync,
so a sync merge cannot queue behind home infrastructure.
