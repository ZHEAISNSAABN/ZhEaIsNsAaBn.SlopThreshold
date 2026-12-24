# Config lint pack: `zh config-lint`

Config files are code that nobody compiles. A duplicated YAML
key silently overrides, a tab-indented compose file fails only
on the machine that deploys it, a broken `appsettings.json`
surfaces at startup, and an install script piping `curl` into
`sh` runs whatever the network felt like serving that day.
`zh config-lint` grades that surface.

It **extends the existing lint gates; it does not rerun them**.
The position, per tool:

- **actionlint** already runs in `zh lint` when workflows exist
  (ST-CI-06), and **hadolint** beside it for Dockerfiles.
  actionlint owns GitHub Actions semantics - expressions,
  runner labels, `run:` shell - so `zh config-lint` grades
  workflow YAML *syntax* only (tabs, duplicate keys, parse)
  and names actionlint as the owner in its detail.
- **zizmor** already runs in `zh ci` (ST-CI-12, offline) and
  owns workflow *security* lint. Not rerun here.
- **check_ci_config** (behind `zh ci`) owns workflow policy:
  SHA pins, inline secrets/hosts, `run:` interpolation. Not
  duplicated here.
- What none of them grades is everything else: non-workflow
  YAML, JSON, TOML, XML, shell scripts, `.editorconfig`, and
  `.gitattributes`. That is this gate.

Everything is **static and offline**. It is **opt-in, default
off**: running `zh config-lint` directly always grades;
declaring a `config_lint` block in `zh.json` grades it in
`zh pr` (not in `zh check`). A repo with no gradable config
files skips and states the position - never a silent pass.

## Opting in

```json
{
  "config_lint": {
    "enabled": true,
    "allow": ["scripts/legacy.sh:shell-pipefail"]
  }
}
```

`enabled: false` keeps the block but skips the gate in
`zh pr` (a direct run still grades). `allow` entries are a
path, or `path:kind`, kept deliberately - the same shape as
`zh flaky` allow entries. A malformed block - unknown key,
non-boolean `enabled`, non-list `allow` - fails named, so a
typo cannot silently disable the gate.

## What fails, what warns

Parse failures and security shapes **fail**; style and sanity
drift **warns**. Findings are `file:line kind (message)`.

### YAML (`.yml`, `.yaml`)

- **yaml-tab** (fail) - a tab in indentation. YAML forbids
  tabs for indentation; the file parses on no conforming
  parser, however it looked in the editor.
- **yaml-duplicate-key** (fail) - the same key twice in one
  block mapping, naming the first line. Every YAML parser
  silently keeps the later value, so the earlier block is
  dead config that still reads as live. Merge keys (`<<`)
  may repeat. Flow mappings (`{a: 1, a: 2}`) are not
  duplicate-checked - a stated limit of the built-in check.
- **yaml-invalid** (fail) - the file does not parse. YAML has
  no stdlib parser, so full syntax grading uses **PyYAML
  when installed**; when it is missing the detail names the
  skip (`skipped: PyYAML not installed ...`) and the built-in
  tab/duplicate-key checks still ran. A missing tool never
  changes the verdict on its own, and is never silent.

### JSON (`.json`, `.jsonc`)

- **json-invalid** (fail) - stdlib `json` cannot parse it,
  at the parser's line. An empty file fails.
- **json-duplicate-key** (fail) - a key repeated in one
  object, at any nesting depth; the later value silently
  wins in every consumer.
- JSONC by design - `tsconfig*.json`, `.vscode/*.json`,
  `devcontainer.json`, `*.jsonc` - is graded leniently
  (comments and trailing commas allowed) and the detail says
  so. Every other `.json` is strict: a trailing comma in
  `appsettings.json` fails here instead of at startup.
- Generated lockfiles (`package-lock.json`,
  `pnpm-lock.yaml`, `Pipfile.lock`, `composer.lock`) are not
  graded; their own tool and `zh resolver`/`zh deps` own
  that binding.

### TOML (`.toml`)

- **toml-invalid** (fail) - stdlib `tomllib` cannot parse
  it, including duplicate keys and duplicate tables, which
  TOML itself forbids.

### XML (`.xml`, `.csproj`, `.props`, `.targets`, `.config`,
`.nuspec`, `.resx`, `.slnx`, `.fsproj`, `.vbproj`)

- **xml-invalid** (fail) - stdlib ElementTree cannot parse
  it, at the parser's line.
- **xml-entity** (fail) - a `<!ENTITY` declaration. zh's own
  parser resolves nothing external, but the file is an XXE /
  entity-expansion surface for every other parser that reads
  it; remove the entity.

### Shell (`.sh`, `.bash`, extensionless shebang scripts)

Discovery includes extensionless files with a shell shebang,
so `.githooks/pre-commit` grades beside `scripts/*.sh`.

- **shell-download-exec** (fail, ST-CI-04) - `curl`/`wget`
  piped into `sh`/`bash` (including `| sudo bash`, line
  continuations, `bash <(curl ...)`, and `eval "$(curl
  ...)"`). Download a pinned, checksum-verified file and run
  that instead. This check runs **whether or not ShellCheck
  is installed**, because ShellCheck does not flag it.
- **shell-pipefail** (warn) - strict mode incomplete, naming
  the missing pieces (`-e`, `-u`, `pipefail`). The want is
  `set -euo pipefail`, in one line or several; POSIX
  `sh`/`dash` scripts are not asked for `pipefail`, which
  they do not have.
- **shell-unquoted** (warn) - unquoted `$VAR`/`$@`/`$1`
  expansion, the ShellCheck SC2086 shape: word splitting and
  globbing apply. Quoted spans (including nested
  `"$(dirname "$0")"`), `[[ ]]` tests, arithmetic, plain
  assignments, and heredoc bodies are exempt.
- **shell-no-shebang / shell-shebang** (warn) - no shebang,
  or a non-shell shebang in a shell script. A sourced
  library allow-lists `path:shell-no-shebang` deliberately.

**ShellCheck when installed replaces the built-in shell
checks** (strict mode, quoting, shebang): `shellcheck -f gcc`
findings fail as **shellcheck** at `file:line`, and the detail
names the substitution. When ShellCheck is missing the detail
names that skip and the built-in checks ran instead. Either
way the state is in the output - a missing external tool is a
named skip, never silent.

### `.editorconfig` (ST-FMT-16)

- **editorconfig-syntax** (fail) - a line that is not
  `key = value`, or a malformed `[section]` header.
- **editorconfig-unknown-key** (warn) - a key no editor
  knows (the classic `indent_stlye` typo). Tool-prefixed
  keys (`dotnet_*`, `csharp_*`, `ij_*`, ...) and dotted
  analyzer keys (`ma0051.*`) are known by shape.
- **editorconfig-value** (warn) - a known key with an
  impossible value (`end_of_line = unix`, non-numeric
  `indent_size`); `unset` is always allowed.
- **editorconfig-preamble / editorconfig-root /
  editorconfig-duplicate / editorconfig-glob** (warn) - a
  key before any section (ignored by editors), `root`
  inside a section (ignored), a key repeated in one section
  (later wins silently), unbalanced glob braces.

### `.gitattributes` (ST-FMT-16)

- **gitattributes-unknown-attr** (warn) - an attribute git
  does not know and no `[attr]` macro defines; git ignores
  it silently, so `eol=lf` under a typo'd name never applies.
- **gitattributes-value** (warn) - `eol=` outside
  `lf|crlf|native`, `text=` outside `text`/`text=auto`, a
  value on `binary`.
- **gitattributes-no-attr / gitattributes-duplicate-pattern**
  (warn) - a pattern line that sets nothing, and a pattern
  repeated (later attributes win per attribute, silently).

### Encoding

- **bom** (warn) - a UTF-8 BOM, which breaks shebang
  execution and strict JSON parsers.
- **encoding / unreadable** (fail) - not valid UTF-8, or the
  file cannot be read; named, never skipped silently.

Files over 2 MB are skipped by name in the detail (generated
config that size belongs to its generator). Generated skill
copies under `skill/slopthreshold_review/dist/` and
`skills/slopthreshold-review*` are not graded; the source is.

## Severity and the ratchet

Unlike the diff-ratchet gates, a config parse failure is not
legacy debt that can wait: the file is broken for every
consumer today, so it fails whole-repo. Warn-level sanity
findings stay warnings until fixed or allow-listed. In
`--diff`/`--staged` composites, a failure on untouched config
files downgrades to a non-blocking pre-existing warning, the
same diff-truth rule as the other whole-repo gates.
