# Quickstart example

A tiny Python package used by the [5-minute quickstart](../../docs/quickstart.md).
It exists so you can see a real adopt plan against a real tree before
touching your own repo.

```text
examples/quickstart/
  pyproject.toml
  src/quickstart_example/
    __init__.py
    pricing.py
  tests/
    test_pricing.py
```

Run its tests:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests
```

Preview adoption (writes nothing):

```bash
zh adopt --plan --template minimal --smell semi-smelly
```

Expected shape of the output (captured from this tree; file lists may
grow as gates are added):

```text
adopt kind: python (universal+Python editorconfig, ruff.toml, Python quality workflow; no .NET artifacts)
Adopt selection: template minimal, smell semi-smelly (source: flags)
  [on ] gitignore      local     Catalog-driven ignore sections + line-ending attributes
  [on ] editorconfig   committed EditorConfig pack: analyzer severities, size caps, build props
  [on ] hooks-wiring   local     Git hooks, zh scripts and vendored checker tools
  [off] ci-workflows   skipped   CI quality workflow (build, test, format, gates)
  [on ] baseline       local     Grandfather pre-existing chars/format debt at adopt time
  [on ] style-guide    committed Project style guide starter (docs/STYLE_GUIDE.md)
  [on ] python-types   committed Python type gate: mypy config + strict-exemptions ratchet (zh types)
  [on ] licenses       committed License allow-list gate: .slopthreshold/licenses.json (zh licenses, ST-DEP-13)
  [on ] deadcode       committed Dead-code + duplication gate: .slopthreshold/deadcode.json (zh deadcode, ST-GATE-09)
  [on ] packaging      committed Packaging/EOL gate: .slopthreshold/packaging.json (zh packaging, ST-DEP-14)
  [on ] complexity     committed Complexity gate: .slopthreshold/complexity.json (zh complexity, ST-GATE-10)
  [on ] mutation       committed Mutation gate (release/nightly): .slopthreshold/mutation.json (zh mutation, ST-GATE-11)
  [on ] flaky          committed Flaky-test flagging: .slopthreshold/flaky.json history + quarantine (zh flaky, ST-GATE-12)
Adopt plan: 31 new
  NEW       .editorconfig
  NEW       ruff.toml
  NEW       docs/STYLE_GUIDE.md
  ...
Plan only: nothing written. Run without --plan to apply.
```

Reading the plan: `committed` groups land in git (shared config your
team and CI need), `local` groups stay on your machine, `skipped`
groups are GitHub-only and stay out of semi-smelly adoption. Nothing
is written until you drop `--plan`.
