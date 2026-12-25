# Architecture rules: `zh arch`

SlopThreshold does not build an architecture engine. `zh arch`
enforces the dependency rules a repo **declares** in `zh.json`,
graded on the imports files actually declare. Anything deeper —
dependency cycles, transitive graphs, type-level rules — belongs
to the established tool for the stack:

| Stack | Deeper layer | What it adds over `zh arch` |
|---|---|---|
| .NET | ArchUnitNET | type/namespace rules as tests, cycle and layer checks over compiled assemblies |
| Python | import-linter | contracts (layers, independence, forbidden) over the full import graph, including transitive imports |
| JS/TS | dependency-cruiser | graph rules, cycle detection, orphan and reachability checks |

`zh arch` is the cheap, always-available first layer: no install,
no build, no graph — declared rules against declared imports, in
`zh pr` and standalone. Adopt the deeper tool when the rules
outgrow direct imports; the declared rules here stay the readable
summary either way.

## Declaring rules

Opt-in, default off. No `architecture.rules` in `zh.json` means
`zh arch` skips and states this position — never a silent pass.

```json
{
  "architecture": {
    "rules": [
      { "from": "src/domain", "deny": ["src/infra", "src/ui"] },
      { "from": "App.Domain", "allow_only": ["App.Domain", "System"] }
    ]
  }
}
```

- `from` selects the files a rule grades: a path (`src/domain`),
  a namespace prefix (`App.Domain`), or a bare segment (`domain`).
  A C# file matches by its path **or** its declared namespace.
- `deny` lists dependencies those files must not import.
- `allow_only` lists the only dependencies those files may
  import; imports of the `from` area itself are always allowed.
  Everything else fails — including standard-library imports, so
  list the ones the layer legitimately uses. A rule may carry
  both `deny` and `allow_only`; both are enforced.
- Malformed rules fail named (`zh.json architecture.rules[0].deny
  must be a non-empty list of non-empty strings`), including
  unknown keys, so a typo like `denny` cannot silently disable a
  rule.

## Matching

Selectors match by **path segment / namespace prefix**, never by
substring: `domain` matches `src/domain/service.py` and
`App.Domain.Services`, but not `src/domainx/` or
`App.Infrastructure`. A selector's segments must appear as a
contiguous run in the target's segments; a namespace prefix is
the run at the start. Matching is case-insensitive, because C#
namespaces and folders routinely differ in case.

## What is read

- **Python**: imports from the AST (`import x`, `from x import y`,
  relative imports resolved against the file's package). A file
  that does not parse fails named — rules cannot grade it.
- **C#**: `using` directives (`using static` and aliases
  included) and `ProjectReference` entries in `.csproj` files.
  A **global using** — `global using` in code or an MSBuild
  `<Using Include="..."/>` in the project file — is a dependency
  of every file in its project (the nearest `.csproj` ancestor),
  including files with no `using` of their own, and of no file
  outside that project. It is graded once, at its declaration
  line, naming the rule it breaks.
- **C# fully-qualified references**: a dotted name in code whose
  longest prefix is a namespace declared in the repo
  (`App.Infra.Data.Db`, `global::App.Infra.Db`) is an edge even
  without a `using`. Undeclared dotted names (member chains,
  external types), names in comments or string literals, and
  the file's own namespace are not edges. Framework roots
  (`Microsoft.*`, `System.*`) are never internal namespaces: a
  repo declaring its own `Microsoft.EntityFrameworkCore`
  namespace cannot make framework references look internal. An
  explicit `using Microsoft.EntityFrameworkCore;` is still
  graded exactly as written.
- **TS/JS**: `import ... from`, side-effect imports,
  `export ... from`, `require(...)` and dynamic `import(...)`.
  Relative specifiers resolve against the importing file's
  folder, so `../infra/db` from `src/domain/` is graded as
  `src/infra/db`.

A violation fails at `file:line`, naming the rule and the denied
selector, for example:

```text
src/domain/service.py:2 imports 'app.infra.db' denied by
architecture rule from 'domain' (deny 'infra')
```

## Limits, stated plainly

- Direct imports only. A domain file importing a facade that
  re-exports infra passes here; that is the deeper layer's job.
  Fully-qualified scanning undercounts by design: references
  inside interpolated-string holes, same-namespace coupling and
  SDK implicit usings (`<ImplicitUsings>enable</ImplicitUsings>`)
  create no edge here. It never invents one.
- No cycle detection, no transitive closure, no type-level
  rules (inheritance, attribute use, naming).
- Reflection, dependency-injection wiring and string-named loads
  are invisible to any import reader, this one included.
- Generated and vendored trees (`bin`, `obj`, `node_modules`,
  `skills`, agent folders) are not graded.

In `--diff`/`--staged` mode a failure on untouched files is
reported as pre-existing debt, like the other whole-repo gates;
a relevant changed file keeps it blocking.
