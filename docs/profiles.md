# Package profiles

A package profile is package preferences only: which packages you
prefer, at which version, and the rules for using them. It is data,
copied whole into a project at adopt time — never merged, never
fetched, never auto-updated.

```bash
zh adopt app --profile zheaisnsaabn          # built-in profile
zh adopt app --profile work                  # your own profile
zh adopt app --profile zheaisnsaabn --profile work   # side by side
zh adopt app --profile work --update         # re-copy from source
zh adopt app --profile work --update --force # replace hand-edits too
```

Lookup order is project `profiles/<name>/`, then
`~/.zh/profiles/<name>/`, then the shipped built-in. The first hit is
copied whole into `.slopthreshold/profiles/<name>/` and stamped in
`zh.json`. Several profiles may sit side by side, each versioned
separately; re-adopting one never touches another's copy.

The `package-profile` adopt group (minimal/full templates on, stealth
off) copies the built-in profile by default. Existing adopters get it
as a pending decision, default off. Explicit `--profile` is opt-in
even under stealth. Smelliness decides placement like every group:
smelly commits the copy, semi-smelly commits only the `zh.json` stamp,
non-smelly keeps everything local.

## Profile format

A profile is a folder with two files:

- `profile.json` — `name`, integer `version`, `description`, and
  `packages`: each entry has `id`, preferred `version`, `ecosystem`,
  one-line `purpose`, `namespaces` (import roots for on-touch
  detection), optional `replaces`, optional free-text `notes`, and
  `status` (`stable`, `prerelease` or `planned`).
- `usage.md` — one `## <PackageId>` section per package: the
  always/never rules a reviewing agent needs for that package.

User profiles are hand-created folders in `~/.zh/profiles/<name>/`
with the same layout. They are yours and are never shipped or purged
by project commands.

## On touch, warn-only

`usage.md` loads on touch only: when a diff imports a profile package
or edits a manifest naming it, `zh check --diff` names the sections
to load, and the review skill loads exactly those sections. No touch,
no context cost.

A profile never fails a build. Version drift is a doctor warning,
absent packages are information (preference is not a requirement),
and usage rules are agent guidance, not a deterministic gate.
`zh doctor` shows each adopted profile, whether a newer built-in
version exists (updating is always your choice), package presence,
and whether usage sections match profile entries.

`zh purge` removes project copies and stamps with the rest of the
adoption; `~/.zh/profiles/` is never touched.
