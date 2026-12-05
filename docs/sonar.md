# SonarQube

SonarQube is optional. SlopThreshold works without it; with it, the
automatic layers get stronger and the review gets better evidence.

## What Sonar adds

- **A hard gate.** The Sonar quality gate fails the build on new
  violations, low new-code coverage, and duplicated lines — before
  review, in CI.
- **No double reporting.** The Sonar and ZhEaIsNsAaBn Libraries
  review editions read Sonar's results and never re-report a
  finding Sonar already owns. The review spends its tokens on
  judgment only.
- **Drift detection.** `zh drift` compares your Sonar C# profile
  severities with the EditorConfig pack and fails when they
  disagree, so local builds and Sonar judge by the same rules.
- **Evidence for the guide.** `zh metrics` mines your Sonar history
  for repeat offenders, which is how guide rules earn their place.

## Setup

1. Run SonarQube (or SonarCloud) on your repo as usual; SlopThreshold
   does not replace your scanner setup.
2. Install the **Sonar** review edition (or ZhEaIsNsAaBn Libraries
   if you use the house packages): see [Install](install.md).
3. In CI, run the scan with the quality gate enforced
   (`sonar.qualitygate.wait=true`) so a red gate blocks the merge.
4. Run `zh drift` in CI after the scan; treat material drift as a
   failure and record intentional deviations in the drift
   allowlist with reasons.

## Which edition with Sonar?

SonarQube alone → **Sonar** edition. SonarQube plus ZhEaIsNsAaBn
libraries → **ZhEaIsNsAaBn Libraries** edition. See
[Choose your review edition](choose-edition.md).
