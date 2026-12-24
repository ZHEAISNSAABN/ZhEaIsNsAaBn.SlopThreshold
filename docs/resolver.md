# Resolver binding: `zh resolver`

`zh deps` grades Python declared-vs-imported truth and lockfile
freshness; `zh health` grades pin age. `zh resolver` grades the
**binding** between a manifest and the exact artifact a restore
or install will fetch, across NuGet, npm and Python: which
feed, registry or index may answer for a package, whether a
committed lockfile pins the resolution and still matches the
manifest, whether CI restores that locked resolution instead of
re-resolving, and whether any credential or plain-http endpoint
is committed beside the manifest.

The rules are the guide's existing ones: package source mapping
(ST-DEP-09), committed `packages.lock.json` plus CI
`--locked-mode` (ST-DEP-07), exact pins over floating versions
(ST-BUILD-02), feed credentials never in a repository config
(ST-BUILD-04), and the npm lockfile plus `npm ci`
(ST-FE-DEP-03). This gate is their mechanical check, in one
place, for the three ecosystems zh already reads.

Everything is **static and offline**: files are parsed, never
restored, installed or fetched, and no resolver binary
(`dotnet`, `npm`, `uv`, `pip`) runs. A lockfile is judged
against the manifest text, so a stale lock fails here, in
seconds, instead of failing restore in CI. Python lockfile
presence reuses `zh deps`' lockfile findings in a static mode
that never runs `uv lock --check`; freshness against a live
resolver stays `zh deps`' job.

It is **opt-in, default off**: running `zh resolver` directly
always grades; declaring a `resolver` block in `zh.json`
grades it in `zh pr`. A repo with no NuGet, npm or Python
manifests skips and states the position - never a silent pass.
Manifests under `tests/`, `test/`, `__tests__/` or `fixtures/`
are not graded: they are data for other gates.

## Opting in

```json
{
  "resolver": { "enabled": true }
}
```

`enabled: false` keeps the block but skips the gate in
`zh pr` (a direct run still grades). A malformed block -
unknown key, non-boolean `enabled` - fails named, so a typo
cannot silently disable the gate.

## NuGet

For every `.csproj` with `PackageReference` entries:

- **Lockfile present and fresh (ST-DEP-07).** A
  `packages.lock.json` beside the project is required. Every
  declared reference must have a `Direct` lock entry resolved
  at its declared exact version (the `Version` attribute or
  child element, `VersionOverride`, or the central
  `Directory.Packages.props` pin); a `Direct` entry the
  project no longer declares is stale the other way. Either
  direction fails named: regenerate the lock file.
- **The lock stays regenerated.** If
  `RestorePackagesWithLockFile` is not `true` in the project
  or an ancestor `Directory.Build.props`/`.targets`, the gate
  warns: the committed lock is never regenerated on restore
  and silently rots.
- **Unbound references fail.** A reference with no `Version`
  and no central pin binds to nothing (ST-BUILD-02).

For every `nuget.config`:

- **Source mapping (ST-DEP-09).** With more than one enabled
  package source, every source must carry a
  `packageSourceMapping` entry with at least one package
  pattern, and mapping may only name enabled sources. Without
  mapping, any feed may answer for any package ID - the
  dependency-confusion shape, where a public feed serves a
  package that was meant to come from the house feed. A
  single source needs no mapping. A missing `<clear />` in
  `packageSources` warns: inherited machine/user sources can
  still answer outside this binding.
- **Cleartext credentials fail (ST-BUILD-04).** A
  `ClearTextPassword` in `packageSourceCredentials`, or a
  password embedded in a source URL, fails - and the secret
  is never echoed in the finding. User-level config locally,
  secrets in CI.
- **Plain-http sources fail**, except `localhost` developer
  feeds: resolution over http can be rewritten in transit.

## npm

For every `package.json` with dependencies
(`dependencies`, `devDependencies`, `optionalDependencies`;
peer ranges stay a library decision and are not graded):

- **Lockfile present (ST-FE-DEP-03).** A committed
  `package-lock.json` beside it is required. A `yarn.lock` or
  `pnpm-lock.yaml` instead warns and is not graded - zh binds
  the npm lockfile shape only, and says so.
- **Lockfile version.** `lockfileVersion` 2 or 3 is required;
  version 1 lacks per-entry `resolved`/`integrity` binding
  and fails. A newer version warns and is still checked.
- **Fresh vs the manifest.** The lock root entry must repeat
  the `package.json` dependency specs exactly, and every
  direct dependency must have its `node_modules/<name>` lock
  entry. Drift either way fails named.
- **Every installed entry is bound.** Each `node_modules/`
  entry must carry `version`, `resolved` and `integrity`;
  `resolved` over plain http fails, and `integrity` must be
  a `sha512`/`sha1`-family digest npm can verify. Workspace
  `link` entries are local, not registry-bound, and skip.
- **`.npmrc` binding.** A plain-http `registry` (including
  scoped registries) fails; a literal `_authToken`/`_auth`/
  `password` fails without echoing it - reference an
  environment variable (`${NPM_TOKEN}`) or a CI secret.

## Python

For every Python root (a `pyproject.toml` folder, or a
`requirements*.txt` folder):

- **Lockfile presence** is `zh deps`' existing finding,
  reused in static mode: no lockfile fails for an app, is a
  note for a library, and a fully pinned `requirements.txt`
  counts as lockfile-equivalent. `uv.lock` freshness is not
  re-run here - that is `zh deps` with `uv` installed.
- **Lock fresh vs the manifest.** Every declared package
  (`pyproject` dependencies, optional and dependency groups,
  requirements entries) must have an entry in the committed
  lock (`uv.lock`, `poetry.lock`, `pdm.lock`, `pylock.toml`,
  `Pipfile.lock`); a declared package with no lock entry is
  stale and fails. A plain-http registry or artifact URL in
  the lock fails; a lock recording no artifact hashes warns.
- **Hashes are all-or-nothing.** A requirements file where
  some entries carry `--hash=` and others do not fails,
  naming the unhashed entries: `pip --require-hashes`
  refuses the whole file. A fully pinned requirements file
  with no hashes and no lockfile beside it warns - versions
  are bound, artifact contents are not.
- **One index.** `--extra-index-url` in a requirements file
  or `extra-index-url` in `pip.conf`/`pip.ini` fails: pip
  picks the best version across indexes, so any index may
  answer for any package. A plain-http `--index-url` fails.

## Floating versions warn

A floating declaration warns in every ecosystem - NuGet
`13.*` or a version range, npm `^1.3.0` or `latest`, Python
`requests>=2.32` - even when today's lockfile binds an exact
artifact (ST-BUILD-02). The lock binds today; the declaration
invites drift on the next lock regeneration, and the warning
keeps that invitation visible until the pin is exact. Exact
pins (`13.0.3`, `1.3.0`, `requests==2.32.3`) never warn.

## CI restores the locked resolution

When `.github/workflows/*.yml`/`*.yaml` exist, they are read
statically (comments and `echo` lines are not commands;
backslash continuations are joined):

- `dotnet restore`/`build`/`publish`/`test`/`pack` without
  `--locked-mode` (or `RestoreLockedMode=true` on the command
  or in workflow `env`) fails at `file:line` (ST-DEP-07).
  `--no-restore`/`--no-build` steps are exempt - the restore
  step before them is the one that must be locked.
- `npm install`/`npm i`/`npm update` in CI fails: CI installs
  the locked resolution with `npm ci`, never a re-resolving
  install (ST-FE-DEP-03).
- No workflows, or workflows that run no dotnet/npm command
  for a stack the repo declares, warn that locked restore is
  **unverified** - the gate states what it could not see
  instead of passing silently.

In `--diff`/`--staged` mode a failure on untouched files is
reported as pre-existing debt, like the other whole-repo
gates; a relevant changed manifest, lockfile, feed config or
workflow keeps it blocking.
