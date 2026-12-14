# Python Review Rules

Judgment layer only: ruff (layer 1) owns complexity caps, bugbear,
simplifications and the security subset in the adopted `ruff.toml`;
`zh check` (layer 2) owns chars, secrets and CI hygiene. Do not
re-report what those catch. Spend findings on failure modes below.

**Check the Python version first**: `pyproject.toml`
(`requires-python`), `setup.py`, or the CI matrix. Don't push newer
syntax (`match`, `X | Y` unions at runtime, `tomllib`) onto older
targets without flagging the upgrade.

## Correctness traps
- **Mutable default arguments** (`def f(x=[])`): shared across calls.
  Default `None`, build inside. Same for mutable class attributes used
  as per-instance state.
- **Late-binding closures** in loops: capture via default argument or
  `functools.partial`, not the loop variable.
- **`==` vs `is`**: identity only for `None`/sentinels; equality for
  values. Flag `is` on strings/ints even when it "works" (interning).
- **Float money / Decimal**: money and exact quantities never ride
  binary floats; rounding mode is a decision, name it.
- **Timezone-naive datetimes** crossing a boundary (DB, API, file):
  aware UTC inside, convert at the edge. `datetime.now()` without tz
  in persisted data is a finding.
- **Shadowing builtins** (`id`, `type`, `list`, `input`) in scopes
  where the builtin is later needed.

## Error handling
- **No bare `except:`** and no broad `except Exception` that swallows:
  catch the narrowest type, and either recover, wrap with context
  (`raise ... from exc`), or let it propagate. A swallowed exception
  with no log and no metric is silent failure.
- **`except` + `pass`/`return None`** needs a comment naming why the
  failure is expected and safe; otherwise it hides defects.
- Don't use exceptions for expected control flow across module
  boundaries; return a result/`None` per the repo's error model.
- Cleanup in `finally` or context managers, never duplicated on both
  the success and error path.

## Resources
- **Context managers** for files, locks, connections, temp dirs
  (`with open(...)`, `contextlib.closing`, `ExitStack` for dynamic
  sets). Flag manual `close()` that an exception can skip.
- Generators holding resources: exhaustion/close semantics stated;
  a half-consumed generator must not leak the handle.
- Subprocess/HTTP clients: timeouts always set; a missing timeout is
  a hang waiting for a network event.

## Security
- **Subprocess list form, never `shell=True`** with interpolated
  input. Build argv as a list; validate any user-derived element
  (path traversal via `../`, option injection via leading `-`).
- **Path containment**: resolve user-derived paths and check
  `is_relative_to(root)` at the sink before open/write/delete.
  String prefix checks are not containment.
- No `eval`/`exec`/`pickle.loads`/`yaml.load` (unsafe loader) on
  untrusted data. `yaml.safe_load`, JSON, or a real parser.
- **Secrets** never in code, logs, or exception messages; read from
  env/secret store, and keep them out of argv (visible in `ps`).
- SQL parameterized (`?`/`%s` placeholders), never f-string SQL.
- TLS verification stays on; disabling it (the client's verify flag
  set to false) needs a named, expiring reason. Randomness for tokens: `secrets`, not `random`.

## Typing and boundaries
- **Annotations on public functions** (params + return); internals
  where inference is not obvious. `Any` at a boundary is a hole:
  narrow with `isinstance`/parsing at the edge, typed inside.
- Modern unions (`X | None`) where the version allows; `Optional`
  only for older targets. Don't mix both styles in one module.
- **Dataclasses/pydantic at boundaries**: parse external dicts/JSON
  into typed objects once; don't pass raw dicts through layers.
  `frozen=True` for value objects; `field(default_factory=...)`
  for mutable fields.
- Protocols/ABCs only where a second implementation or a test seam
  actually exists; a one-implementation abstraction is slop.

## Async
- **No blocking calls in async code** (`time.sleep`, sync HTTP/file
  IO on the event loop): use async APIs or `asyncio.to_thread`.
- Every created task is awaited, gathered, or owned with a done
  callback that logs failures; fire-and-forget `create_task` that
  can die silently is a finding.
- Cancellation is control flow: don't swallow `CancelledError`;
  cleanup in `finally`, re-raise.
- Shared mutable state across awaits: the await point is a race
  window; guard with `asyncio.Lock` or restructure.

## Imports and structure
- Import at module top; local imports only to break a real cycle or
  defer a heavy optional dependency, with the reason visible.
- No wildcard imports; no import-time side effects (network, file
  writes, env mutation) beyond constants and registration.
- Circular imports are a design finding, not a formatting one:
  name the two responsibilities that should split.
- `__init__.py` re-exports are public API: additions are deliberate,
  removals are breaking for a published package.

## Logging and observability
- `logging`, not `print`, in library/service code (CLI entry points
  excepted). Lazy `%`-args, not f-strings, in log calls.
- Log the failure once, where it is handled, with the identifiers
  needed to act; no tokens/PII in messages (see Security).
- Expected failures the caller handles are not ERROR logs.

## Tests
- `unittest` style where the repo uses it: `assertEqual(actual,
  expected)`, `assertTrue/assertFalse/assertIn/assertIsNone` over
  bare `assert` (Sonar S5906). Match the repo's framework; don't
  introduce a second one.
- Tests assert behavior, not implementation: no mocking the unit
  under test, no asserting private call counts without a contract.
- Time, randomness, network and filesystem are seams: inject or
  fake them; a test that sleeps or hits the network is flaky by
  design. Temp dirs via `tempfile`/`TemporaryDirectory`.
- A bug fix without a regression test that fails before the fix is
  incomplete.

## Enforcement (recommend in repo)
- Adopted `ruff.toml` (complexity/args caps, bugbear, security
  subset) in editor + CI; tests in CI on the supported matrix.
- Don't report nits ruff already catches.
