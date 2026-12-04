# Security Policy

## Supported versions

| Version | Supported |
| --- | --- |
| 2.x (latest) | Yes |
| 1.x | No |

Fixes land on the `Dev` branch and ship in the next release. Only the
latest 2.x release receives security fixes.

## Reporting a vulnerability

Please report vulnerabilities privately through GitHub:

- Open the repository's **Security** tab and choose
  **Report a vulnerability**
  (https://github.com/ZHEAISNSAABN/ZhEaIsNsAaBn.SlopThreshold/security/advisories/new).

Please do not open a public issue for a suspected vulnerability.
Include what you found, how to reproduce it, and the affected version
(`zh --version` or the PyPI release). Reports are acknowledged within
7 days; confirmed issues are fixed on `Dev` and released with a
security advisory crediting the reporter unless anonymity is
requested.

## Scope

In scope: the `zh` CLI and tools (`tools/`), the published PyPI
packages (`slopthreshold`, `zheaisnsaabn`), the packs and workflow
templates this repository ships, and the review skill editions.

Out of scope: vulnerabilities in third-party dependencies that are
already tracked by the health gate (report those upstream; a note
here is still welcome), and findings that require a malicious local
checkout (the tools run with the invoking user's privileges by
design).
