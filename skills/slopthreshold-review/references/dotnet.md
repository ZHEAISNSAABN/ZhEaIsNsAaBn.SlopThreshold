# .NET Review Rules

## .NET: Async & concurrency (Fowler AsyncGuidance)
- **Async all the way:** no `.Result`, `.Wait()`, `GetAwaiter().GetResult()` on async work → thread-pool starvation/deadlocks (HIGH; BLOCKER in request paths).
- **No `async void`** except UI event handlers; timer callbacks and lambdas passed as `Action` become `async void` too. Use `PeriodicTimer` or `Func<Task>` overloads.
- `Task.FromResult` for precomputed values, not `Task.Run`. No `Task.Run` in ASP.NET request paths. Long blocking work → dedicated thread / `TaskCreationOptions.LongRunning`.
- Prefer `await` over `ContinueWith`. Prefer `async`/`await` over returning the `Task` directly when there's `using`/`try`.
- `TaskCompletionSource` with `TaskCreationOptions.RunContinuationsAsynchronously`.
- **Flow `CancellationToken`** to every API that accepts one; dispose timeout `CancellationTokenSource`s. Use `Task.WaitAsync` (.NET 6+) for uncancellable operations.
- `await using` / `FlushAsync` before disposing streams.
- `ConcurrentDictionary.GetOrAdd` with async factories → cache `Task`/`Lazy<Task>`; the factory can run more than once.
- No async work blocked on in constructors → async static factory.
- Libraries (NuGet packages) → `ConfigureAwait(false)`.
- **Time:** production code injects `TimeProvider` and calls `GetUtcNow()`; direct `DateTime.UtcNow`/`DateTime.Now` reads in business code are a finding. Delays, timers and timeouts use the `TimeProvider` overloads so tests can use `FakeTimeProvider` instead of sleeping.
- Shared mutable state: locks around all access, no `lock` across `await` (use `SemaphoreSlim`), `Interlocked` for counters. On .NET 9+ prefer `System.Threading.Lock`.
- Fire-and-forget must log failures and respect shutdown.

## .NET: EF Core & SQL
- **N+1** (queries in loops, lazy loading in loops) → `Include`, projection or batch query.
- `AsNoTracking()` for read-only queries; **project** with `Select` instead of loading full entities.
- `AsSplitQuery()` when several collection `Include`s cause cartesian explosion.
- **Queries without bounds:** require pagination (`Skip`/`Take` with stable `OrderBy`, or keyset).
- Client evaluation / `.ToList()` before filtering → move filtering to the database.
- `FromSqlRaw` with string interpolation → `FromSql` / `FromSqlInterpolated` or parameters. Dapper: always parameters.
- `DbContext` is not thread-safe: never shared across threads or held in singletons; one per scope/unit of work.
- Transactions around multi-step writes; concurrency tokens (`rowversion`) where lost updates matter.
- Migrations: no destructive changes without a data plan; large-table index/column changes may lock in production; check `Down()`.
- Missing indexes on new filter/join/FK columns. `SELECT *` in raw SQL. `NOLOCK` used as a performance fix (dirty reads).

## .NET: Web API, HTTP, DI, logging
- `HttpClient` via `IHttpClientFactory` or a long-lived client with `PooledConnectionLifetime`. Never `new HttpClient()` per request.
- Every outbound call has a timeout; retries use bounded backoff with jitter through resilience pipelines (`Microsoft.Extensions.Resilience`/Polly). Retrying a non-idempotent operation without an idempotency key is a finding. Caching defaults to `HybridCache` with a recorded invalidation story.
- Correct status codes, Problem Details for errors, input validation, `CancellationToken` on endpoints, pagination on list endpoints, idempotency keys on retried POSTs.
- Don't store `HttpContext` in fields or use it from background threads.
- **DI lifetimes:** no scoped/transient-with-state services captured by singletons; hosted services create a scope per unit of work.
- Options pattern for config; validate options on start.
- **Structured logging:** message templates, not string interpolation (CA2254). On .NET 6+ hot paths use `[LoggerMessage]` source generation; on older targets `LoggerMessage.Define`.
- `IDisposable` / `IAsyncDisposable` owned objects disposed (CA2000, CA2213).
- Exceptions: rethrow with `throw;` (CA2200); never throw `NullReferenceException`/`IndexOutOfRangeException` yourself; validate arguments (`ArgumentNullException.ThrowIfNull`); `TryX` pattern for expected failures.
- Nullable reference types: no `!` to silence warnings without a reason.

## .NET: Hosting (BackgroundService, Windows services, IIS)
- **Since .NET 6 an unhandled exception in `ExecuteAsync` stops the host**, and a Windows service that stops cleanly is **not restarted** by the Service Control Manager. Catch, log and keep looping, or exit with a non-zero code (`Environment.Exit(1)`) so recovery options restart it.
- Before .NET 10, code before the first `await` in `ExecuteAsync` blocks startup of other services. Keep it short or `await Task.Yield()` first.
- Honor `stoppingToken` in every loop and delay. `StopAsync` must finish within the shutdown timeout.
- Health checks split liveness (process answers, no dependencies) from readiness (dependencies reachable). A dependency check on liveness turns a database failover into a restart storm. Health output stays minimal.
- Hosted services are singletons: create a scope (`IServiceScopeFactory`) for `DbContext` and other scoped services.
- **`FileSystemWatcher`:** events can fire multiple times, out of order, or be lost on buffer overflow → debounce, handle `Error` events (increase `InternalBufferSize`, rescan), never do heavy work in the event handler (queue it), dispose on stop, toggle `EnableRaisingEvents` safely around deploys.
- File operations on deploy: handle locked files (IIS), retry with backoff, use `app_offline.htm`, atomic replace where possible, verify backup before overwrite, never delete outside the target app folder (path traversal check on file lists).
- Network shares: service account permissions, UNC paths, timeouts.

## .NET: Messaging (Redis, MassTransit, Kafka, RabbitMQ)
- **Redis Pub/Sub:** fire-and-forget with no persistence or replay — acceptable only for loss-tolerant fan-out (live ticks, UI hints), never for business events that must not be lost. Subscribers resubscribe on reconnect and resync from a snapshot; callbacks queue work instead of blocking the subscriber thread.
- **Redis Streams:** consumer groups with `XACK` only after successful processing; pending entries recovered with `XAUTOCLAIM`; streams trimmed (`MAXLEN ~`); poison entries moved to a dead-letter stream after bounded deliveries.
- **MassTransit:** consumers idempotent; EF outbox/inbox where publish must commit with state; retry and redelivery policies bounded with an error queue that is monitored; message contracts evolve additively only.
- **Kafka (Confluent .NET):** auto-commit by default can lose or duplicate messages → `EnableAutoOffsetStore = false` and `StoreOffset` after successful processing. Call `consumer.Close()` before dispose. Producer `EnableIdempotence = true` for ordered exactly-once delivery per partition. Don't `await ProduceAsync` one by one in hot loops. Handle poison messages (dead-letter topic).
- **RabbitMQ:** connections and channels are long-lived, not opened per message. A channel (`IChannel` in v7, `IModel` in 6.x) must not be shared across publishing threads. Manual acks on the same channel; auto-ack is unsafe. Set prefetch (often 100–300 range). Publisher confirms for messages that matter. Dead-letter exchange for failures.
- **Handlers must be idempotent** (both systems deliver at least once).

## .NET: SignalR
- Hubs are transient: no state in hub fields. Use `IHubContext` outside hubs.
- Authorize hubs and hub methods; validate group joins (users can't join other users' groups).
- High-frequency data (live streams, ticks, telemetry): batch/throttle sends, send deltas, avoid per-client loops; consider MessagePack; backplane (Redis/Azure SignalR) when scaled out.
- Don't block in hub methods; pass cancellation for streaming.

## .NET: Streaming and realtime (conditional checks)

Apply only where the shape exists: bounded channels or queues, sequenced streams, hub subscriptions, reconnect/resync logic, or queued background work. Skip entirely on code without it.

- **Ordered publishing (ST-MSG-06):** publishes awaited in order or sent through a bounded ordered channel. Flag `_ = Publish...` fire-and-forget on live paths; a synchronous publisher today does not excuse the call site.
- **Bounded queues (ST-MSG-07, ST-OBS-06):** every bounded channel declares its full behavior (block, drop-oldest, drop-newest, reject) where it is created; routing/filtering happens before enqueue; drops increment a counter that status surfaces expose. Queues with no bound on live paths need a by-construction growth bound.
- **Sequence guard (ST-MSG-08):** consumers verify monotonicity: duplicates dropped, gaps trigger resync, out-of-order items follow a stated policy that keeps derived state consistent. Flag blind `Sequence = incoming.Sequence` assignments and apply-paths with no late-item policy.
- **Batching (ST-MSG-09):** size-or-time closing with an actual wait (`WaitToReadAsync` + timeout). Flag non-blocking `TryRead` drain loops beside an unused cancellation token, and delay-then-work sweeps whose period drifts with work duration.
- **Snapshot before join (ST-MSG-10):** subscribe handlers validate and snapshot before adding the connection to live groups (or buffer + dedupe by sequence); snapshot items carry real sequences. Flag group-add before snapshot build.
- **Recovery (ST-MSG-11):** resync triggers coalesce (single-flight); the recovery state machine always returns to live on recovery completion. Flag recovery gated on the state it restores, and unobserved fire-and-forget recoveries.
- **Shutdown and locks (ST-HOST-05, ST-ASYNC-06):** hosted services complete writers and drain queued work on stop, counting what cannot drain. Events collected under a lock publish after release; control-plane mutations take the data plane's gate and bump generation on identity change.
- **Contracts on the wire (ST-API-07, ST-API-08, ST-PERF-05):** absent values are nullable/explicit, never serialized as 0 (`?? 0` into DTOs is the smell); client disconnect in middleware ends silently, never as a 500; shared bounded caches evict fairly per key.

## .NET: Build & packages
- Respect `TargetFramework(s)`, `LangVersion`, Central Package Management.
- New package references: justified, maintained, licensed, not duplicating an existing one.
- Library packages: SemVer; public API changes documented; XML docs generated; no breaking change in a minor/patch.
- Recommend analyzers rather than reviewing what they catch: `AnalysisMode=Recommended`, Meziantou.Analyzer, Roslynator, SonarAnalyzer.CSharp.

## .NET: Legacy (.NET Framework, WCF, WPF)
- Only suggest APIs available on the target (no `ArgumentNullException.ThrowIfNull`, `[LoggerMessage]` or C# 12 features on .NET Framework without flagging).
- WCF: secure bindings, message size limits, close/abort proxies correctly, no `using` on client proxies without handling faults.
- WPF: UI updates on the Dispatcher; no blocking the UI thread; `ObservableCollection` changed only on the UI thread.
- `web.config`: debug off, custom errors on, no secrets in plain text.

## Responsibility and size (ST-PAT-09 to ST-PAT-13)

Analyzers enforce the numeric caps (method 50 lines, cognitive 15,
cyclomatic 10, parameters 7, nesting 3, file 1000) — never re-report those.
The reviewer's job is the responsibility the numbers cannot see:

- **Mixed levels:** a method that orchestrates (calls steps in sequence) and
  also does step work inline (parsing, calculating, formatting) breaks
  ST-PAT-09 even at 20 lines. Finding: name the two jobs, propose the split.
- **"And" methods:** if the honest summary needs "and" — loads *and*
  validates *and* sends — each clause is a separate method.
- **Mixed-concern classes:** persistence plus formatting, transport plus
  domain rules, validation plus orchestration in one class breaks
  ST-PAT-10 regardless of line count. `*Manager`/`*Helper`/`*Util` names
  that exist to cover mixed concerns are evidence, not naming style.
- **Class cap:** no analyzer counts class lines; a class approaching 500
  lines, or one whose members cluster into two unrelated groups, is a
  finding with the proposed split named.
- **Extraction quality:** splitting a 200-line method into five 40-line
  methods that share mutable locals through fields is not a fix — the
  pieces must be independently nameable and testable.

## Human characters (ST-FMT-13/14/15)

The `zh chars` checker owns the deterministic part (invisible/bidi
characters, typographic characters in code, mixed-script identifiers,
grouped language warnings) - never re-report its findings. The reviewer's
judgment calls: homoglyph identifiers in another script's lookalike form,
emoji or decorative symbols in comments, human-language literals that
belong in localization resources, and ST-FMT-15 overrides the diff does
not actually need. Letters in a declared content language are not a
finding.
