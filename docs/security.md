# Security: supply chain and provenance

Skill-scanner flags are a separate surface from package provenance:
the trust boundary of the shipped review skills, dated per-scanner
status, the pre-publish SkillSpector + Snyk agent-scan pair, the
stale-audit rule, and the appeal packet are in
[Skill scanners](skill-scanners.md), graded by `zh skill-scan`.

## What is pinned today

Every `pip install` this repository runs in CI or in the publish path is
hash-pinned (`--require-hashes`) against a committed lockfile:

| Workflow | Lockfile |
|---|---|
| CI (tests) | `tools/requirements-test.txt` |
| CI (SkillSpector) | `tools/requirements-skillspector.txt` |
| Publish build (`build-dist.yml`) | `pypi/requirements-build.txt` |

The publish build runs `python -m build --no-isolation`, so the PEP 517
backend (`hatchling`, exact version also pinned in both `pyproject.toml`
files) comes from the hash-pinned lockfile instead of being fetched
unpinned by build isolation. GitHub Actions are pinned to full commit
SHAs. PyPI publishing uses Trusted Publishing (OIDC); no API token is
stored anywhere.

Verify a downloaded artifact's provenance (ST-CI-11):

```bash
gh attestation verify <file> --repo ZHEAISNSAABN/ZhEaIsNsAaBn.SlopThreshold \
  --signer-workflow ZHEAISNSAABN/ZhEaIsNsAaBn.SlopThreshold/.github/workflows/build-dist.yml
```

## The remaining gap: SLSA Build L3 isolation

Honest limit: attestations alone are SLSA Build **L2**. The reusable
workflow `build-dist.yml` lives in this same repository, so anyone who
can edit this repo can edit the builder — the Sigstore certificate names
the workflow, but the workflow is not isolated from the project it
builds. That is the L3 requirement this repo cannot satisfy by itself.

Completing L3 requires the builder to live in a repository this project
cannot edit. The designated home is the BuildReports repository. Exact
requirement on that side:

1. Move (copy, then delete here) `.github/workflows/build-dist.yml` into
   BuildReports as a reusable workflow, keeping: checkout with
   `persist-credentials: false`, hash-pinned
   `pypi/requirements-build.txt` install, `python -m build --no-isolation`
   for both packages, `actions/attest-build-provenance` over both `dist/`
   outputs, and the `dist` artifact upload. All actions stay SHA-pinned.
2. The reusable workflow must accept no caller-supplied command, script,
   or extra build arguments — version derivation from `VERSION` and the
   ref name stays inside it. Caller inputs are how L3 isolation leaks.
3. `publish-pypi.yml` here then calls
   `ZHEAISNSAABN/<BuildReports>/.github/workflows/build-dist.yml@<full-sha>`
   (SHA-pinned, never a branch or tag), and the verify command above
   updates `--signer-workflow` to the BuildReports path.
4. BuildReports branch protection must require review for workflow
   changes, so the builder cannot be changed by the same push that
   releases a package.

Until that move lands, treat provenance here as L2: it proves which
workflow built the artifact, not that the workflow was beyond the
project's own control.
