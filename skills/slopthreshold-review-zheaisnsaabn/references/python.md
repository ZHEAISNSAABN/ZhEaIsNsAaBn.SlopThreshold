# Python Review Rules

Judgment layer only: ruff (layer 1) owns complexity caps, bugbear,
simplifications and the security subset in the adopted `ruff.toml`;
`zh check` (layer 2) owns chars, secrets and CI hygiene. Do not
re-report what those catch. Spend findings on failure modes below.
Cite the section rule ID (ST-PY-01..12, guide section 34) in every
Python finding's `Ref`; OVERRIDE/BYPASS tags name these IDs.

## ST-PY-01 Version target
**Check the Python version first**: `pyproject.toml`
(`requires-python`), `setup.py`, or the CI matrix. Don't push newer
syntax (`match`, `X | Y` unions at runtime, `tomllib`) onto older
targets without flagging the upgrade.

## ST-PY-02 Correctness traps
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

## ST-PY-03 Error handling
Generated code fails here more than anywhere else: the happy path is
written, the failure path is hand-waved. Review every `except` as a
claim that the failure is understood.
- **No bare `except:`** and no broad `except Exception` that swallows:
  catch the narrowest type that names the expected failure, and either
  recover, wrap with context, or let it propagate. A broad catch
  around a whole block also catches the bugs in that block.
- **Never swallow**: `except` + `pass`, `return None`, or a default
  value (`[]`, `{}`, `0`, a fallback config) masks the failure as a
  legitimate result downstream. It needs a comment naming why the
  failure is expected and why the substitute is safe; otherwise it
  hides defects and corrupts state quietly.
- **Cancellation is not an error to handle**: `CancelledError` (and
  `KeyboardInterrupt`/`SystemExit`) must propagate after cleanup.
  A broad handler that converts cancellation into a return value
  breaks shutdown, timeouts and task supervision (see Async).
- **Partial failure leaves no partial state**: multi-step writes
  (DB rows, files, temp files, external calls) need a rollback or
  cleanup story: transaction around the unit of work, write-then-
  rename for files, delete temp state in `finally`. Ask what the
  world looks like if step 3 of 5 raises.
- **Chain, don't replace**: wrap with `raise NewError(...) from exc`
  so the cause survives; a bare `raise` inside the handler re-raises
  the original. Raising a fresh exception with no chain (or
  `from None` without a reason) destroys the evidence.
- **Retry only what is safe to repeat**: idempotent operations only
  (or an idempotency key the other side honours), bounded attempts,
  backoff with jitter, and only on transient failures. Retrying a
  permanent failure (auth, validation, 4xx) just multiplies load;
  retrying a non-idempotent write can double-charge/double-create.
- **Timeout on every external call**: HTTP, DB, subprocess, queue,
  lock acquisition. No timeout means one hung peer hangs the caller;
  a timeout with no handling is only half a fix.
- **Transient vs permanent** is a decision, not a guess: name which
  failures retry, which fail fast, and which degrade to a stated
  fallback. Catching both the same way is a finding.
- **Log once, at the boundary** where the failure is handled or
  crosses to the caller, not at every layer it passes through.
  Log-and-rethrow at each level produces N copies and no owner.
- **No secrets/PII in logs or exception messages**: exception text,
  `repr` of payloads and request/response dumps end up in log
  aggregators. Name the identifier needed to act, redact the rest.
- Don't use exceptions for expected control flow across module
  boundaries; return a result/`None` per the repo's error model.
- Cleanup in `finally` or context managers, never duplicated on both
  the success and error path.

## ST-PY-04 Resources
- **Context managers** for files, locks, connections, temp dirs
  (`with open(...)`, `contextlib.closing`, `ExitStack` for dynamic
  sets). Flag manual `close()` that an exception can skip.
- Generators holding resources: exhaustion/close semantics stated;
  a half-consumed generator must not leak the handle.
- Subprocess/HTTP clients: timeouts always set; a missing timeout is
  a hang waiting for a network event.

## ST-PY-05 Excessive I/O and resource bounds
The other recurring generated-code failure: correct per item,
catastrophic per thousand items. Count the calls and bound the
memory before approving the logic.
- **N+1 queries**: a query (or API call) inside a loop over rows is
  the classic. Batch with one query (`IN`, join, `select_related`/
  eager load), or prove the loop is small and bounded.
- **Per-item network/file calls in loops**: batch or paginate the
  request; one round trip per item multiplies latency and rate-limit
  exposure. Same for per-item commits/flushes: one transaction for
  the unit of work.
- **Unbounded reads**: whole-file `read()`, `fetchall()`, loading an
  entire response/list into memory, or `gather` over an unbounded
  collection. Stream/chunk (`iter_content`, cursors, generators),
  paginate, or cap with a stated limit. Input size is attacker- or
  data-controlled until proven otherwise.
- **Missing pagination/streaming** on list endpoints and exports:
  page size has a maximum the server enforces, not just a default
  the client picks.
- **Repeated open/parse in a loop**: re-reading config, re-parsing
  the same file/template/regex per item. Hoist it, or cache it with
  an invalidation story (below).
- **Sync I/O in the async path** (see Async): one blocking call
  stalls every task on the loop, not just its own.
- **Connection/session reuse**: a new client/connection per request
  pays handshake + pool churn per call. Reuse the session/pool the
  library provides; create it once, close it once.
- **Cache needs an invalidation story**: what makes an entry stale,
  what bounds its size, and who else writes the underlying data.
  An unbounded cache is a memory leak with good intentions.
- **Size caps on uploads and responses**: enforce a maximum before
  reading the body into memory, and a timeout while reading it
  (slow-drip responses). Decompression counts: bound the expanded
  size, not just the wire size.

## ST-PY-06 Security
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

## ST-PY-07 Typing and boundaries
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

## ST-PY-08 Async
- **No blocking calls in async code** (`time.sleep`, sync HTTP/file
  IO on the event loop): use async APIs or `asyncio.to_thread`.
- Every created task is awaited, gathered, or owned with a done
  callback that logs failures; fire-and-forget `create_task` that
  can die silently is a finding.
- Cancellation is control flow: don't swallow `CancelledError`;
  cleanup in `finally`, re-raise.
- Shared mutable state across awaits: the await point is a race
  window; guard with `asyncio.Lock` or restructure.

## ST-PY-09 Imports and structure
- Import at module top; local imports only to break a real cycle or
  defer a heavy optional dependency, with the reason visible.
- No wildcard imports; no import-time side effects (network, file
  writes, env mutation) beyond constants and registration.
- Circular imports are a design finding, not a formatting one:
  name the two responsibilities that should split.
- `__init__.py` re-exports are public API: additions are deliberate,
  removals are breaking for a published package.

## ST-PY-10 Logging and observability
- `logging`, not `print`, in library/service code (CLI entry points
  excepted). Lazy `%`-args, not f-strings, in log calls.
- Log the failure once, where it is handled, with the identifiers
  needed to act; no tokens/PII in messages (see Security).
- Expected failures the caller handles are not ERROR logs.

## ST-PY-11 Tests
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

## ST-PY-12 Enforcement (recommend in repo)
- Adopted `ruff.toml` (complexity/args caps, bugbear, security
  subset) in editor + CI; tests in CI on the supported matrix.
- Don't report nits ruff already catches.
