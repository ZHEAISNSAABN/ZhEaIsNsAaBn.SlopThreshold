# Generalized Style Guide — .NET, Frontend and Python

**Version:** 2.3.3 (2026-12-11). v2.3.3 adds ST-FMT-16..18 (line endings, trailing whitespace, conflict markers) and ST-GIT-04..09 (repository hygiene), generalized from a verified adoption where a missing trailing newline shipped past the gate and a full audit of git's own text and index rules against the checker. v2.3.2 adds the compose rules ST-COMPOSE-01..05 and scopes ST-CI-02 to GitHub Actions (other pipeline systems apply the same intent through their own controls), generalized from a verified adoption on an Azure Pipelines + Docker Compose codebase where GitHub-shaped checks produced only false findings. v2.3.1 adds ST-EF-09, ST-EF-10 and ST-STRUCT-06, generalized from a verified agent-implementation root-cause analysis (raw-SQL workarounds around unmapped tables, cross-user id pre-loads, public query seams). v2.3 adds the messaging and backpressure rules ST-MSG-06..11 and ST-PERF-05, plus ST-API-07..09, ST-ASYNC-06, ST-OBS-06 and ST-HOST-05, generalized from verified streaming-system findings. v2.2 added the CI supply-chain rules ST-CI-08..12 and ST-DEP-12. Rule IDs are stable across versions; a rule whose meaning changes gets a new ID. v2.0 renamed the ID prefix from `SG-` to `ST-` (SlopThreshold) with numbers unchanged: `SG-CI-01` is now `ST-CI-01`. Project guides written against v1.x keep validating — the tag validator accepts legacy `SG-` tags and warns to rename them — but new tags use `ST-`.

This guide is project-agnostic. It carries the shared house rules for .NET backends, libraries and frontends, plus the shared-library map. A project adopts it by referencing it from the project's own `STYLE_GUIDE.md`; project rules then add to it, override its defaults, or bypass its required rules with explicit tags (next section). If project code and this guide disagree and no valid tag covers the difference, the guide wins.

## How a project adopts this guide

The project guide starts with an adoption line and an overrides section:

```markdown
# <Project> — Style Guide

This project adopts the Generalized Style Guide v2.1. Project rules below add
to it. Overrides and bypasses of generalized rules are listed under
"Generalized guide overrides" and nowhere else.

## Generalized guide overrides

- OVERRIDE ST-FMT-03: <replacement rule> — <reason>
- BYPASS ST-SEC-04: <reason> — approved: <name>, review: YYYY-MM-DD
- BYPASS-LIB ZhEaIsNsAaBn.PrintPDF: <reason> — alternative: <what replaces it>
```

## Rule tiers and bypass tags

Every rule carries an ID and a tier: **REQUIRED** or **DEFAULT**.

- **DEFAULT** rules are house defaults. A project overrides one with an `OVERRIDE` tag naming the rule ID, the replacement rule, and the reason. An optional `scope:` glob limits the override to matching paths; without a scope it applies repo-wide.
- **REQUIRED** rules must hold. A project force-overrides one only with a `BYPASS` tag naming the rule ID, the reason, who approved it, and a review date at most 12 months out. An optional `scope:` glob limits the bypass.
- **Libraries** are REQUIRED as a class (section 0). A project bypasses one library with a `BYPASS-LIB` tag naming the package ID, the reason, and what replaces it.
- A tag is valid only when the ID exists in this guide, the reason is present, a `BYPASS` carries an approver and an unexpired review date, and the scope covers the code in question. An invalid or expired tag counts as no tag, and the tag itself is reported as stale.
- Code-level suppressions (for example `SuppressMessage` with justification) are not guide bypasses. They follow the quality-gate rules in section 13.

Precedence, highest first:

1. Valid project tags (`OVERRIDE`, `BYPASS`, `BYPASS-LIB`).
2. Project guide rules that do not conflict with REQUIRED rules.
3. REQUIRED rules in this guide.
4. DEFAULT rules in this guide.
5. Framework and stack guidance for correctness, security and performance.

How reviewers report guide findings:

- REQUIRED rule broken with no valid bypass: **HIGH** (BLOCKER when the main review scale calls it exploitable, data-losing or merge-unsafe).
- DEFAULT rule broken with no override: **LOW**, or MEDIUM when it carries a concrete cost.
- Valid `OVERRIDE`: no finding. Valid `BYPASS` on a non-security rule: no violation finding; name the bypass in the verdict notes. Valid `BYPASS` on a security rule (ST-SEC, ST-FE-SEC): one **HIGH** finding naming the bypass, its reason and its review date, so the force-override stays visible.
- Hand-rolled infrastructure that duplicates an Available library with no `BYPASS-LIB`: **HIGH**.
- Invalid or expired tag: **LOW** finding on the tag; the underlying rule is judged normally.

## 0. Libraries — must use

- **ST-LIB-01 [REQUIRED]** Before writing infrastructure code, check the package map below. If an Available `ZhEaIsNsAaBn.*` package covers the need, use it. Do not rewrite it in the project.
- **ST-LIB-02 [REQUIRED]** Must-use applies to packages marked Available. Planned packages are built behind a small interface and marked as library candidates (ST-LIB-03). Held and Do-not-use packages must not be used.
- **ST-LIB-03 [DEFAULT]** When nothing covers a reusable need, write it in the project behind a small interface and add `// TODO@<Project>(#N): candidate for ZhEaIsNsAaBn.<Area> — <why>` with its tracking issue.
- **ST-LIB-04 [REQUIRED]** Exact signatures live in each package's README. Never guess an overload; open the README.
- **ST-LIB-05 [REQUIRED]** Packages come from the library feeds (GitHub Packages; published Essentials packages also on nuget.org) with package source mapping and exact version pins. Credentials never go in a repository feed config.
- **ST-LIB-06 [REQUIRED]** Bypassing one library needs a `BYPASS-LIB` tag for that package ID. A bypass for one package never covers another.

### Package map — backend

| Need | Package | Entry points | Status |
|---|---|---|---|
| Result type for every fallible call | `ZhEaIsNsAaBn.LayerResponse` (namespace `ZhEaIsNsAaBn.Utilities`) | `LayerResponse`, `LayerResponse<T>`, `Error`, `CommonErrors`, `TryGetResult` | Available |
| API envelope and HTTP status | `ZhEaIsNsAaBn.AspNetCore.APIResponses` | `BaseResponse`, `AddAPIResponses()` | Available |
| Global exception handling | `ZhEaIsNsAaBn.AspNetCore.ExceptionHandlers` (+ `.EFCore` where EF is used) | `AddCustomExceptionHandlers().WithHandler<T>().Build()` | Available |
| OpenAPI documentation | `ZhEaIsNsAaBn.OpenAPI.Basics` with `Microsoft.AspNetCore.OpenApi` and Scalar | `/openapi/v1.json`, `/scalar`, schema transformers for examples | Available |
| Logging and tracing setup | `ZhEaIsNsAaBn.Serilog.BasicLog` | builder registration, Serilog defaults | Available |
| Validation | `ZhEaIsNsAaBn.Utilities.FluentValidation` with FluentValidation | rule extensions | Available |
| Entities, audit, soft delete, keys | `ZhEaIsNsAaBn.Domain` | `IBaseEntity<TId>`, audit and soft-delete contracts | Available |
| EF Core context, auditing, transactions | `ZhEaIsNsAaBn.EFCore` | `BaseDbContext<T>`, `AddEFCore()`, `SaveChangesSafeAsync`, `ExecuteInTransactionAsync` | Available |
| EF Core providers | `ZhEaIsNsAaBn.EFCore.PostgreSql`, `ZhEaIsNsAaBn.EFCore.SqlServer` | provider registration extensions | Available |
| Specification queries | `ZhEaIsNsAaBn.EFCore.Specifications` | `GetListAsync(spec)`, `GetPagedAsync(spec)`, `FirstOrDefaultAsync(spec)` | Available |
| Paging model | `ZhEaIsNsAaBn.ViewModels` | `PagedResult<T>`, `OrderDirection` | Available |
| SQL building and dynamic queries | `ZhEaIsNsAaBn.Sql` with dialect packages, `ZhEaIsNsAaBn.DataQuery` | `SqlStatement`, `ISqlDialect`, catalog `Expose<T>()` | Available |
| Seed and reference data | `ZhEaIsNsAaBn.DbSeeder` with provider packages and the `dotnet dbseeder` tool | versioned seed migrations | Available |
| HTML to PDF | `ZhEaIsNsAaBn.PrintPDF` | `AddPrintPdf()` | Available |
| Hijri dates (backend) | `ZhEaIsNsAaBn.Utilities` | `HijriDate` | Available |
| Test severity and categories | `ZhEaIsNsAaBn.NUnit` | `TestSeverity`, `TestCategory` | Available |
| Integration test fixtures | `ZhEaIsNsAaBn.IntegrationTestingBases` (+ PostgreSql) | database fixture, web app factory, Respawn reset | Available |
| Settings stored in the database | `ZhEaIsNsAaBn.APPSettings` | EF-backed configuration source | Held — do not use until its reload issue is fixed |

### Package map — frontend

| Need | Package | Entry points | Status |
|---|---|---|---|
| Page model types | `@zheaisnsaabn/page-model` | types generated from the Pages JSON Schema | Available |
| Page builder | `@zheaisnsaabn/page-builder` | `providePageBuilder(settings)` | Available |
| Design tokens and brand | UiKit tokens (`--zh-*` custom properties) | token stylesheet or theme | Available |
| Page runtime | `@zheaisnsaabn/page-runtime` | web components | Planned |

### Do not use

- **ST-LIB-07 [REQUIRED]** No `ValidationResponses` beside the result type: it duplicates it. One result model per codebase.
- **ST-LIB-08 [REQUIRED]** No Swashbuckle. OpenAPI goes through the OpenAPI package above with schema transformers for examples.
- **ST-LIB-09 [REQUIRED]** No Xamarin (MAUI is the successor), no runtime-reflection mapper (mapping is source-generated), no embedded database without a health-gate decision recorded in the project guide.

### Not available yet

- **ST-LIB-10 [DEFAULT]** Auth has no library package yet: use ASP.NET Core JWT bearer directly, behind the project's auth boundary.
- **ST-LIB-11 [DEFAULT]** No SignalR library package yet: build hub handling in the project behind a small interface and mark it as a library candidate.
- **ST-LIB-12 [DEFAULT]** API versioning has no library package yet: version contracts explicitly (for example `contracts/v1/`); add a versioning package only on a real need, through the health gate.
- **ST-LIB-13 [DEFAULT]** Reporting and rendering beyond HTML-to-PDF are planned library stages. Ask before building anything report-like in a project; SQL building itself is covered by the Sql and DataQuery packages above.

# Part 1 — Backend (.NET)

## 1. Naming

- **ST-NAME-01 [REQUIRED]** Product or brand prefix lives in project and namespace names only, never in type names.
- **ST-NAME-02 [REQUIRED]** Private fields, instance and static: `_camelCase`, `readonly` where possible. Never the `s_` prefix.
- **ST-NAME-03 [REQUIRED]** No public or protected fields; expose a property.
- **ST-NAME-04 [REQUIRED]** Constants at any accessibility: `PascalCase`. Parameters and locals: `camelCase`.
- **ST-NAME-05 [REQUIRED]** Interfaces carry the `I` prefix. Generic parameters are descriptive `T*` (`TEntity`, `TResult`).
- **ST-NAME-06 [REQUIRED]** Every `Task`/`ValueTask` method ends in `Async`, suffix always last.
- **ST-NAME-07 [REQUIRED]** Transport models are `*Request` / `*Response`; options are `*Settings`; no `Dto` suffix.
- **ST-NAME-08 [DEFAULT]** Services are `<Feature>Service` behind `I<Feature>Service`. Validators are `<Request>Validator`.
- **ST-NAME-09 [REQUIRED]** Error codes come from `nameof(...)`, never hand-typed strings.
- **ST-NAME-10 [DEFAULT]** Booleans read as questions: `IsDeleted`, `HasFilter`, `CanJoin`.
- **ST-NAME-11 [DEFAULT]** Acronym casing: `Guid`, `Db`, `Html`, `Pdf`, `Json`, `Sql`, `Http`, `Url`, `Id`.
- **ST-NAME-12 [DEFAULT]** Spelling: `Registration` (never `Registeration`), `Extensions/` (never `Extentions/`).
- **ST-NAME-13 [REQUIRED]** File-scoped namespaces; namespace equals project plus folder path. One public type per file; file name equals type name.
- **ST-NAME-14 [DEFAULT]** The product display name lives in one constant or config value only.

## 2. Solution structure

- **ST-STRUCT-01 [DEFAULT]** One `.slnx` solution, `global.json` SDK pin, `Directory.Build.props`, `Directory.Packages.props`, root `.editorconfig`, `docs/STYLE_GUIDE.md` (the adopting project guide).
- **ST-STRUCT-02 [DEFAULT]** Group code by feature (vertical slices), not by kind. Inside an app: feature folders plus `core/` (shell, auth, interceptors) and `shared/` (dumb UI pieces).
- **ST-STRUCT-03 [DEFAULT]** Blocks depend only on the contracts of the blocks below them; the application composes them. A library block never reaches sideways into another block's internals.
- **ST-STRUCT-04 [DEFAULT]** If the existing layout differs, move toward the target layout feature by feature. No big-bang moves.
- **ST-STRUCT-05 [DEFAULT]** `GlobalUsings.cs` per project for shared imports; file-specific usings stay explicit per ST-FMT-03.
- **ST-STRUCT-06 [DEFAULT]** Query composition stays private to the repository; tests go through the repository surface or real SQL (`InternalsVisibleTo` if a seam is unavoidable), never public static query pieces. Query-row types live with the repository; shared contract assemblies hold API contracts only.

## 3. Patterns

- **ST-PAT-01 [REQUIRED]** Values are never written into SQL text. SQL statements are text plus typed parameters (see ST-SEC-02).
- **ST-PAT-02 [DEFAULT]** Libraries do not own resources they did not create: a data-access runner receives its connection and transaction from the caller, with timeout and row cap, and never opens or disposes them.
- **ST-PAT-03 [DEFAULT]** No generic repository wrapping `DbContext` without a concrete problem it solves. Domain repositories only when the domain needs them; no unit-of-work layer until a real need appears.
- **ST-PAT-04 [DEFAULT]** Mapping is source-generated. Runtime-reflection mapping needs a health-gate decision in the project guide.
- **ST-PAT-05 [DEFAULT]** Do not push patterns (CQRS, mediator libraries, clean architecture layers, extra interfaces) without a concrete problem they solve.

- **ST-PAT-06 [REQUIRED]** Every outbound call (HTTP, database, broker) has a timeout, and retries use bounded backoff with jitter through resilience pipelines (`Microsoft.Extensions.Resilience`/Polly). Retrying non-idempotent operations without an idempotency key is forbidden.
- **ST-PAT-07 [DEFAULT]** Caching defaults to `HybridCache` (in-process plus distributed, stampede-protected). Cache keys, TTLs and invalidation triggers are decided per feature and recorded; a cache without an invalidation story is a finding.
- **ST-PAT-08 [DEFAULT]** EF Core 10 features are used where the provider supports them: `LeftJoin`/`RightJoin` instead of `GroupJoin`/`DefaultIfEmpty` workarounds, named query filters instead of disabling all filters, vector/JSON types only through the health gate.

- **ST-PAT-09 [REQUIRED]** Single responsibility, functions: a method does one thing at one level of abstraction. If describing it needs "and", split it. Orchestration methods only sequence steps; step methods only do the work — never both in one body. A 200-line method is never acceptable, generated code excepted (ST-PAT-13).
- **ST-PAT-10 [REQUIRED]** Single responsibility, classes: one reason to change. A class mixing concerns — persistence with formatting, transport with domain rules, validation with orchestration — is split before it grows. God classes are forbidden; a class whose name needs "Manager", "Helper" or "Util" to cover what it does is a smell to resolve, not a name to keep.
- **ST-PAT-11 [REQUIRED]** Size thresholds are hard caps, enforced by the packs, not advice: method at most 50 lines (target 30); class at most 500 lines; file at most 1000 lines; cognitive complexity at most 15; cyclomatic complexity at most 10; at most 7 parameters (more means a `*Request` or private record). Test code follows the same caps with the test `.editorconfig` relaxations.
- **ST-PAT-12 [DEFAULT]** Nesting depth at most 3. Guard clauses and early returns replace nested `if` pyramids; a method that needs deeper nesting is decomposed (ST-PAT-09), not indented further.
- **ST-PAT-13 [DEFAULT]** A threshold breach is fixed by extraction, never by raising the cap in the same change. Caps change only through a project-guide `OVERRIDE` with a reason. Generated code (source generators, scaffolding, designer files) is exempt by path, recorded in the project guide.

## 4. Dependency injection

- **ST-DI-01 [REQUIRED]** No scoped service captured by a singleton. Hosted services create a scope per unit of work.
- **ST-DI-02 [DEFAULT]** Configuration uses the options pattern, validated on start.
- **ST-DI-03 [DEFAULT]** No service-locator calls (`GetService` in business code) outside composition roots and framework-required factories.
- **ST-DI-04 [DEFAULT]** Library configuration goes through one `Add<Thing>()` registration method (backend) or `provide<Thing>()` function (frontend) with a typed `*Settings` object.

- **ST-DI-05 [DEFAULT]** Feature flags go through one flag abstraction with typed flag names; flags carry an owner and a removal date, and dead flags are removed in the change that makes them dead.

## 5. Async

- **ST-ASYNC-01 [REQUIRED]** Every async method takes `CancellationToken cancellationToken = default` last and always forwards it.
- **ST-ASYNC-02 [REQUIRED]** No `.Result`, `.Wait()` or `GetAwaiter().GetResult()` on async work. No `async void` except UI event handlers.
- **ST-ASYNC-03 [REQUIRED]** `ConfigureAwait(false)` on every await in library code (CA2007 as error). Application code follows its host's convention.
- **ST-ASYNC-04 [DEFAULT]** `ValueTask` only where the framework call returns one. Pure pass-through methods return the task without `await`; await when `using` or `try` needs it.
- **ST-ASYNC-05 [REQUIRED]** Fire-and-forget work logs failures and respects shutdown. Shared mutable state is locked on every access; no `lock` across `await`.
- **ST-ASYNC-06 [REQUIRED]** Events and notifications collected under a lock are published after the lock is released, with failures observed (ST-ASYNC-05). Operations that mutate live state from outside its owning loop (admin actions, resets, scenario switches) synchronize through the same gate or queue as the loop; when they change the state's identity they bump its generation and notify consumers to resync.

## 6. Error handling

- **ST-ERR-01 [REQUIRED]** Return errors, don't throw them: expected failures return the result type (ST-LIB-01); callers map it. Throw only for programmer errors (`ArgumentNullException.ThrowIfNull`, `InvalidOperationException`).
- **ST-ERR-02 [REQUIRED]** Feature error catalogs, one per feature: `static readonly` error values or factory methods, codes from `nameof` (ST-NAME-09).
- **ST-ERR-03 [REQUIRED]** Never swallow exceptions. No empty `catch`, no catch that returns success. Every catch returns an error or rethrows with `throw;`.
- **ST-ERR-04 [REQUIRED]** `OperationCanceledException` always propagates; it is never converted to an error value.
- **ST-ERR-05 [REQUIRED]** Unexpected exceptions propagate to the consuming application or the global handler; they are not converted to generic errors deep in the stack.
- **ST-ERR-06 [DEFAULT]** One validation approach per repository (FluentValidation validators per request). No second validation-result type beside the result type.
- **ST-ERR-07 [REQUIRED]** Errors shown to clients carry code and messages only, never stack traces or internals.

## 7. Logging and tracing

- **ST-LOG-01 [REQUIRED]** Application and library code logs through `ILogger<T>` only. No logging-library types outside host setup.
- **ST-LOG-02 [REQUIRED]** Structured message templates with named PascalCase holes, never string interpolation.
- **ST-LOG-03 [REQUIRED]** Never log secrets, tokens, passwords, connection strings, or full SQL with parameter values.
- **ST-LOG-04 [DEFAULT]** Instrument with `System.Diagnostics.Metrics`; report percentiles (p50/p95/p99), not averages alone.

## 8. EF Core

- **ST-EF-01 [DEFAULT]** One `IEntityTypeConfiguration<T>` per entity. No data annotations on entities except where a package requires them.
- **ST-EF-02 [DEFAULT]** One key type app-wide: `Guid` v7 (`Guid.CreateVersion7()`, time-ordered). Never `string` keys or sequential `int` ids in public URLs.
- **ST-EF-03 [DEFAULT]** Audit keys: `CreatedById` non-nullable; `UpdatedById` nullable until the first update. Audit and soft-delete behaviour is read from the entity model; no `SaveChanges` overrides for it.
- **ST-EF-04 [DEFAULT]** PostgreSQL names are snake_case via one convention. Stored instants are UTC.
- **ST-EF-05 [REQUIRED]** Reads are `AsNoTracking()` by default. Lists are paged or explicitly bounded; no unbounded `ToListAsync()` on user-facing paths.
- **ST-EF-06 [DEFAULT]** Project to `*Response` inside the query, not after loading full entities. Avoid N+1 queries and cartesian explosion (`Include`, projections, split queries as the shape needs).
- **ST-EF-07 [REQUIRED]** Migrations: one per change, PascalCase name. Never edit a migration that has shipped.
- **ST-EF-08 [REQUIRED]** `DbContext` is never shared across threads or held in a singleton; one per scope or unit of work. Multi-step writes run in a transaction.
- **ST-EF-09 [DEFAULT]** Raw SQL against a mappable entity is a finding. Map a query-only `DbSet` (`ExcludeFromMigrations`, only the properties the queries need) and compose LINQ; prefer composed or separate queries over one raw-SQL mega-join. Raw SQL that remains carries a stated justification at the call site.
- **ST-EF-10 [DEFAULT]** Authorization and search predicates compose in one query; never materialize cross-user id sets to intersect with visibility later. Latest-per-group selection runs in SQL (group/max), not in memory. Paging and ordering run in the database, not over a merged in-memory set.

## 9. Formatting

Formatting is tooling-owned. Flag deviations only where tooling does not already catch them, at LOW or nitpick severity. The repository `.editorconfig` wins over this section.

- **ST-FMT-01 [DEFAULT]** Spaces inside parentheses in calls, declarations and control statements: `if ( query is not null )`. Spaced attribute brackets: `[ Authorize ]`. Spaces inside generic declaration angles, none at use sites.
- **ST-FMT-02 [DEFAULT]** Column-align `=` in assignment blocks, field declarations and object initializers.
- **ST-FMT-03 [DEFAULT]** File-specific usings are explicit in one `#region Usings` before the namespace; shared imports live in `GlobalUsings.cs` (ST-STRUCT-05) and are never duplicated per file. An empty usings region is removed, not kept.
- **ST-FMT-04 [DEFAULT]** `var` everywhere, except when the declared type intentionally differs.
- **ST-FMT-05 [DEFAULT]** Expression-bodied members for single expressions. Braces always; single-statement blocks on one line.
- **ST-FMT-06 [DEFAULT]** Long parameter lists: parameters on indented continuation lines, closing `)` on its own line. Fluent chains: one call per line, aligned under the first `.`.
- **ST-FMT-07 [DEFAULT]** Two blank lines between logical steps inside a method body.
- **ST-FMT-08 [DEFAULT]** Modern C#: target-typed `new()`, collection expressions, `is null` / `is not null`, `??=`, patterns. Optional reference parameters are always nullable (`string? note = null`).
- **ST-FMT-09 [DEFAULT]** C# 14: use the `field` keyword for simple property validation or trimming; null-conditional assignment is fine; extension member blocks not yet (classic static extension methods); no primary constructors.
- **ST-FMT-10 [REQUIRED]** XML docs are errors when missing on public API (CS1591): every public type, member and parameter; every property on `*Request`/`*Response`/`*Settings`; service interfaces list error codes in `<returns>`.
- **ST-FMT-11 [REQUIRED]** No commented-out code; git keeps history.
- **ST-FMT-12 [DEFAULT]** TODOs only with a tracking issue: `// TODO@<Project>(#N): <what> — <why>`. No TODO without an issue.
- **ST-FMT-13 [REQUIRED]** No typographic or decorative Unicode in code: source code files contain printable ASCII (0x20-0x7E) plus tab and newline for punctuation and symbols — no smart quotes, em or en dashes, arrows, checkmarks or emoji in code, comments or string literals. Identifiers use ASCII letters, digits and underscore only — a homoglyph identifier (Cyrillic `а` for Latin `a`) or any mixed-script identifier is a defect, not a style choice. Human-language letters are ST-FMT-15, not this rule.
- **ST-FMT-14 [REQUIRED]** Invisible and control characters are forbidden in every text file, documentation included: zero-width characters, byte-order marks (files are UTF-8 without BOM), bidi controls (the Trojan Source attack class), non-breaking spaces, soft hyphens, and control characters other than tab and newline. These characters survive copy-paste invisibly and break builds, diffs and reviews.
- **ST-FMT-15 [DEFAULT]** Human-language text (Arabic, CJK, accented Latin, any script) belongs in localization resources and user-facing content files, not inline in code. The project declares its content languages in `zh.json` (`"languages": ["en", "ar"]`); declared-language letters in content files are expected, letters inline in code, comments or string literals are grouped warnings, and a code file that genuinely needs a non-ASCII literal (test data, i18n fixtures, currency symbols in format strings) records an `OVERRIDE ST-FMT-15` with a scope covering exactly those files. Content files are still checked for invisible characters (ST-FMT-14) and typographic characters (ST-FMT-13).
- **ST-FMT-16 [REQUIRED]** Every text file uses LF line endings only (no CRLF, no lone CR), ends with exactly one final newline, and has no blank lines at end of file (`end_of_line = lf`, `insert_final_newline = true`). A missing trailing newline produces "No new line at end of file" diff noise, breaks line-based tooling, and concatenates badly in reviews; CRLF churns whole files across Windows and Linux clones. Files their generators rewrite without a trailing newline (NuGet's `packages.lock.json`) are exempt from the final-newline part — the generator owns that file, and fighting it rewrites the file on every restore. Adopt writes `.gitattributes` (`* text=auto eol=lf`) so the rule survives `core.autocrlf`.
- **ST-FMT-17 [REQUIRED]** No trailing whitespace on any line, and no space before a tab in indentation (`trim_trailing_whitespace = true`). These are git's own `git diff --check` defaults: trailing whitespace is invisible diff noise, and a space before a tab renders differently in every editor.
- **ST-FMT-18 [REQUIRED]** No leftover merge conflict markers (`<<<<<<<`, `=======`, `>>>>>>>`, `|||||||`) in any tracked text file. A marker that survives a merge resolution is a broken file that still compiles in formats that treat it as content (Markdown, YAML, JSON strings).

## 10. Dependencies

- **ST-DEP-01 [REQUIRED]** Shipped dependencies must be free and permissive (MIT, Apache-2.0, BSD). Copyleft, commercial, or licences that pass obligations to consumers fail. Licensed build tooling that does not ship is exempt.
- **ST-DEP-02 [REQUIRED]** Every third-party package passes the health gate before it is added and before any major bump. Fail criteria: latest stable release older than 18 months or prerelease-only; no commit in 12 months or archived; unmaintained backlog; any unpatched vulnerability advisory; does not run on the target frameworks; used slice could be written and tested in under roughly 1,000 lines (build it instead).
- **ST-DEP-03 [DEFAULT]** Health-gate warn criteria (release 12–18 months old; last commit 6–12 months; more than 50 open PRs or recent unanswered issues; compatibility-only target framework; single maintainer) need one decision line in the project guide: which check, why accepted, review date within 6 months.
- **ST-DEP-04 [DEFAULT]** Every third-party pin carries evidence: a checked-date comment with last release, last commit and licence.
- **ST-DEP-05 [DEFAULT]** Re-check all pins before every promotion and quarterly: outdated plus vulnerable, including transitive.
- **ST-DEP-06 [DEFAULT]** One choice per purpose. JSON is `System.Text.Json` by default; alternatives only where a dependency forces it, documented.

- **ST-DEP-07 [REQUIRED]** Application projects commit `packages.lock.json` (`RestorePackagesWithLockFile`) and CI restores with `--locked-mode`, so a changed resolution fails the build instead of drifting.
- **ST-DEP-08 [REQUIRED]** NuGet audit warnings for high and critical advisories (NU1903/NU1904) are build errors, including transitive packages (`NuGetAuditMode=all`). Suppressing an advisory needs its URL, a reason and an expiry recorded beside the suppression.
- **ST-DEP-09 [REQUIRED]** Package source mapping pins each package ID pattern to its intended feed, with inherited sources cleared. A package arriving from the wrong feed fails restore.
- **ST-DEP-10 [DEFAULT]** Releases generate an SBOM (CycloneDX or SPDX) from the locked dependency graph and keep it with the release artifacts.
- **ST-DEP-11 [DEFAULT]** Security analyzers run at `AnalysisLevelSecurity=latest-all` (or the repo's agreed equivalent) so security rules are enforced by the build, not by review memory.
- **ST-DEP-12 [REQUIRED]** Under central package management, `VersionOverride` is forbidden: versions live in `Directory.Packages.props` only. A per-project override silently bypasses the pinned, health-gated set.
- **ST-DEP-13 [REQUIRED]** Declared dependency licences pass an allow-list gate (`zh licenses`, in `check`/`pr`/`release` once agreed): default permissive set MIT, Apache-2.0, BSD, ISC, MPL-2.0; copyleft (GPL/AGPL/SSPL/LGPL) or any unlisted licence fails unless explicitly allowed — an SPDX id added to `licenses.allow`, or one package in `licenses.allow_packages` with a reason — in `zh.json` or `.slopthreshold/licenses.json`. Evidence is local metadata only (installed dist-info, `node_modules`, NuGet global packages); a licence that cannot be determined offline warns, never fails, and never silently passes as allowed.
- **ST-DEP-14 [REQUIRED]** Packaging metadata is complete and runtimes are supported (`zh packaging`, opt-in, in `check`/`release` once agreed): `pyproject.toml` declares name, version, readme and licence with a `requires-python` floor that is not end-of-life; `package.json` declares name, version and licence (or `private`) with an `engines.node` floor that is not end-of-life; `TargetFramework` is not end-of-life; Dockerfile base images are pinned to a version tag or digest, never `latest` or untagged; workflow actions are pinned by full SHA (ST-CI-01). The EOL table is dated in the gate: past EOL fails, EOL within six months warns, and a deliberate EOL runtime is allowed per target only with a recorded reason (`packaging.allow` in `zh.json` or `.slopthreshold/packaging.json`).

## 11. Build and versioning

- **ST-BUILD-01 [DEFAULT]** `global.json` pins the SDK with feature roll-forward. Central package management: one version per package.
- **ST-BUILD-02 [REQUIRED]** Exact version pins; no floating versions.
- **ST-BUILD-03 [DEFAULT]** `Directory.Build.props` carries target framework, `Nullable`, `ImplicitUsings`, `TreatWarningsAsErrors`, latest-recommended analysis level, code-style enforcement in build, and documentation file generation.
- **ST-BUILD-04 [REQUIRED]** Feed credentials never go in a repository feed config: user-level config locally, secrets in CI.
- **ST-BUILD-05 [REQUIRED]** Libraries use SemVer per package. Breaking changes only in a major version, deprecated first where a deprecation path exists.

- **ST-BUILD-06 [DEFAULT]** Container images are multi-stage, run as non-root, ship no secrets or build tools in the final layer, and prefer chiseled/distroless bases. The image carries a health check matching ST-OBS-04.
- **ST-BUILD-07 [DEFAULT]** CI restores in locked mode (ST-DEP-07) and caches by lock-file hash; a cache hit never changes resolution.
- **ST-BUILD-08 [DEFAULT]** Architecture decisions with lasting cost (transport, storage, auth, major dependencies) are recorded as short ADRs in `docs/adr/`, linked from the project guide.

## 12. Testing

- **ST-TEST-01 [REQUIRED]** Core and data code is tested comprehensively, not sampled: unit and integration tests, in CI, for every package. A feature is not done until its tests are green in CI.
- **ST-TEST-02 [REQUIRED]** Integration tests run against real databases. Never fake the database in a way that hides SQL; do not mock `DbContext` or the database for data-access tests.
- **ST-TEST-03 [REQUIRED]** A skipped integration test is never a passing one: skip explicitly and do not claim green until CI runs it.
- **ST-TEST-04 [REQUIRED]** Test isolation: each test starts from a known state; tests never depend on each other's data or on run order.
- **ST-TEST-05 [DEFAULT]** Test names: `Method_Scenario_ExpectedResult` (backend); `does X when Y` in `describe` blocks (frontend).
- **ST-TEST-06 [REQUIRED]** Coverage on new code is at least 80% as a floor, not the goal. A bug fix ships with the test that failed before the fix. Branch coverage is reported for branching code; an untested branch is a gap.
- **ST-TEST-07 [REQUIRED]** Behaviour-preserving refactors follow the protocol, in order: read line and branch coverage and list uncovered branches; characterization tests per uncovered branch asserting today's behaviour (fix the test, not the code; commit tests alone, green); mutation check (every mutant must fail a test); one extraction per commit with zero warnings and tests green after each; repeat the mutation check; confirm the quality gate after push.
- **ST-TEST-08 [DEFAULT]** Test methods obey the same size thresholds as production code (ST-PAT-11); long arrange blocks move into builders or fixtures instead of growing the test.
- **ST-TEST-09 [REQUIRED]** Unreachable branches are never deleted silently: throw `UnreachableException` naming the invariant, in its own commit, linked to an issue.
- **ST-TEST-10 [DEFAULT]** Test projects relax library rules by test `.editorconfig` only: no `Async` suffix requirement and no XML docs in tests.

- **ST-TEST-11 [DEFAULT]** Mutation testing (Stryker.NET) grades test quality on critical paths: diff-scoped runs on pull requests, full runs nightly. Surviving mutants on auth, money or access-control paths become tests; 100% is not the target.
- **ST-TEST-12 [DEFAULT]** Service boundaries carry contract tests (consumer-driven, for example Pact) so producer changes break CI, not consumers.
- **ST-TEST-13 [DEFAULT]** Pure logic with wide input spaces (parsers, calculators, encoders) gets property-based tests (FsCheck) for its invariants, beside example tests.
- **ST-TEST-14 [REQUIRED]** Tests never sleep or widen assertions to pass. A flaky test is fixed or quarantined with an issue and an owner in the same change that quarantines it.

## 13. Quality gate

- **ST-GATE-01 [REQUIRED]** On new code: zero new issues at any severity, coverage at least 80%, duplication at most 3%. A red gate fails the build.
- **ST-GATE-02 [DEFAULT]** Run the scanner locally before push; CI is the second check, not the first place a failing gate is discovered.
- **ST-GATE-03 [REQUIRED]** Suppressions live in code with justification, or as `.editorconfig` severity `none` with a comment when a rule conflicts everywhere. Never UI-only accepted or false-positive marks; a line edit re-raises them.
- **ST-GATE-04 [DEFAULT]** Fix in order: vulnerabilities, bugs, security hotspots, code smells.
- **ST-GATE-05 [DEFAULT]** The gate judges new work only (new-code definition: previous version). Clean old issues while touching them, not in one sweep.
- **ST-GATE-06 [DEFAULT]** AI agents working in the repo run the edit hook (`zh hook`): deterministic findings block the agent in the same turn, and the full check runs before the session ends. Layer 1 applies to agents exactly as it applies to humans.
- **ST-GATE-07 [REQUIRED]** Suppression governance: a suppression added in a change names the rule(s) it silences and carries a justification on the same line or in the comment directly above (ST-GATE-03 made machine-checked). Blanket forms fail outright - uncoded `noqa` / `type: ignore`, `#pragma warning disable` with codes omitted, `eslint-disable` / `stylelint-disable` without rule names, `@ts-nocheck`, file-level `mypy: ignore-errors`; `SuppressMessage` needs its `Justification`, `NOSONAR` and `@ts-ignore` / `@ts-expect-error` need a reason (prefer `@ts-expect-error`, so a fixed error re-raises). Debt registers follow the same rule: baseline counts may shrink freely, but growth records a reason per grown check in `baseline.json` (`"reasons"`); a baseline may refine debt per file and rule (`"entries"`: check/file/rule/count/reason beside `"counts"`, old files unchanged) so debt cannot move between files, and each new or grown entry carries its own reason (`zh baseline` shows entries, `zh baseline add` records one), and type-exemption entries carry a reason and only shrink. `zh suppressions` (in `check` / `pr` / `release`) grades only what the diff introduces - pre-existing suppressions are legacy debt, judged when touched, never a surprise sweep.
- **ST-GATE-08 [REQUIRED]** Docs claims that are mechanically checkable match reality: the guide rule count, version stamps and install pins, `zh` subcommand names, and adopt template/smell names in README/docs are verified by `zh docs-drift` (in `check` / `pr`); a count, version or unknown-command mismatch fails, an undocumented command warns in the zh repository itself (adopters are not expected to document every zh command). Prose that cannot be checked mechanically is reviewed like code - a stale claim is a defect, not a typo.
- **ST-GATE-09 [REQUIRED]** Dead code and copied blocks are removed, not kept "just in case": code nothing calls is deleted (or named in the dead-code allow list with the wiring that reaches it), and a block that appears twice is extracted and shared instead of copied a third time. `zh deadcode` (in `check` / `pr` once agreed; opt-in group, pending-decision default off) warns on Python dead code - vulture when installed, else a built-in AST scan for unused private definitions and unused imports - and on normalized clone blocks across source files (`min_clone_lines`, default 8, in `zh.json` `"deadcode"` or `.slopthreshold/deadcode.json`); a clone the diff introduces fails, pre-existing clones warn with both locations (ST-GATE-05: judge the change, not repo history).
- **ST-GATE-10 [REQUIRED]** Functions stay small enough to hold in one head: cyclomatic complexity at most 10, nesting depth at most 4, length at most 80 lines by default (config in `zh.json` `"complexity"` or `.slopthreshold/complexity.json`: `max_cyclomatic`, `max_depth`, `max_length`, `allow` for a name kept deliberately). `zh complexity` (in `check` / `pr` once agreed; opt-in group, pending-decision default off) measures Python from the AST - nested functions judged on their own, their branches do not inflate the outer function - and C# regex-light (brace-matched method bodies, keyword-counted branches; multi-line signatures approximate). A new or changed function over a threshold fails - split it instead of growing it; pre-existing findings warn, a baseline count at or above them grandfathers them, and growth past the baseline fails (ST-GATE-05/07: judge the change, ratchet the debt).

- **ST-GATE-11 [REQUIRED]** Tests must notice when the code changes, not only cover it: a mutation score is measured on release/nightly cadence - never in the PR gate, it is too expensive - with the repo's own engine (mutmut for Python when installed, Stryker for .NET/JS when configured; neither present skips with the reason named, never a silent pass). `zh mutation` (in `release` once agreed; opt-in group, pending-decision default off) mutates the configured `paths`, else the source files changed vs the base ref. The default threshold is 60 and only warns; a threshold the repo explicitly configures (`min_score` in `zh.json` `"mutation"` or `.slopthreshold/mutation.json`, or `"fail_below": true`) fails below it - raise it as surviving mutants get killed, never lower it to go green.
- **ST-GATE-12 [REQUIRED]** A test that passes and fails on the same code is fixed or quarantined visibly, never retried into silence: no sleep-based waiting (wait on a condition), no wall-clock or unseeded-random dependence (inject a clock, seed or use fixed data), no real network at the boundary (fake it), no order-dependence, and no shared mutable state or session/module-scoped fixture state leaking between tests. `zh flaky` (in `check` / `pr` once agreed; opt-in group, pending-decision default off) warns on those static heuristics in test sources and grades the recorded CI history in `.slopthreshold/flaky.json`: a test whose recorded runs flip between pass and fail is flagged by name, a quarantine entry parks it only with a reason and an expiry date, and an expired quarantine - or one without a reason/expiry - fails, so the park cannot become permanent (ST-GATE-07: debt is recorded with a reason and a way out).

## 14. Git

- **ST-GIT-01 [REQUIRED]** Changes land through a feature branch with a pull request into the integration branch. No direct pushes to protected branches; no direct commits to release branches.
- **ST-GIT-02 [DEFAULT]** Conventional Commits: `feat:`, `fix:`, `refactor:`, `docs:`, `test:`, `chore:`, `feat!:` for breaking. Scope is the feature or package name. A repo with a house format declares it in zh.json `"msg": {"subject_prefix_pattern": "^\\d{8} - "}` (stripped before grading) or `"subject_pattern"` (full alternative); the default stays Conventional where nothing is declared. Message files may live outside the repo - `zh msg` grades read-only.
- **ST-GIT-03 [REQUIRED]** Each commit builds, passes tests and passes the gate on its own. One commit per feature; foundation pieces land first. Small pull requests, in order.
- **ST-GIT-04 [REQUIRED]** Generated output is never tracked: no files under `bin/`, `obj/`, `node_modules/`, `TestResults/`, `.vs/`, `artifacts/`, `coverage/`, `.angular/` or `.next/` in the index. Generated files churn every build and bury real changes in diffs.
- **ST-GIT-05 [REQUIRED]** Ignore rules and the index agree: a tracked file that `.gitignore` (root or nested) would ignore is removed from the index (`git rm --cached`) or the rule is narrowed; generated directories present on disk are covered by `.gitignore` before they get committed by accident. Adopt writes the baseline `.gitignore`.
- **ST-GIT-06 [REQUIRED]** No tracked file over 10 MB. Large blobs belong in Git LFS or release assets; GitHub warns at 50 MB and rejects pushes at 100 MB, and every clone pays for the blob forever.
- **ST-GIT-07 [REQUIRED]** Hooks and shell scripts are tracked with the executable bit (mode `100755`): `.githooks/*` and `*.sh` committed as `100644` silently never run on a fresh clone.
- **ST-GIT-08 [REQUIRED]** No two tracked paths collide case-insensitively (`Foo.cs` vs `foo.cs`). Case-insensitive filesystems (Windows, default macOS) cannot check both out, and the collision corrupts working trees.
- **ST-GIT-09 [REQUIRED]** No Windows-reserved path components: `CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9` (with or without extension), and no component ending in a dot or space. Windows cannot create these paths, so the repository cannot be cloned there.
- **ST-GIT-10 [DEFAULT]** Agent-written commits carry an AI attribution trailer; human-only commits carry none. Recognized forms, in preference order: `Co-Authored-By: <Model> <vendor noreply>` (tool default, e.g. Claude Code, Copilot, Codex), `Assisted-by: <tool>:<model>` (open-source standard: Linux kernel, OpenInfra, Mesa; human curated the output), `Generated-by: <tool> [model]` (mostly machine-authored; Apache, OpenInfra), `Made-with: <tool>` (Cursor), plus provenance trailers `Agent-Logs-Url: <https URL>` and `Claude-Session: <https URL or id>`. Caveat: `Co-Authored-By` implies legal authorship, which some projects ban for AI — follow the project policy where one exists and prefer `Assisted-by`/`Generated-by` there. PR descriptions carry no attribution footer: a `Generated with <tool>` line fails `zh pr-description` by default (zh.json `"pr_attribution": "warn"` downgrades, `"allow"` passes where visible attribution is welcome), because prompt instructions and a warn default both failed to stop tools appending it. An agent must never add `Signed-off-by` — sign-off is a human legal attestation (DCO); the human who takes responsibility signs. Session/log provenance trailers (`Claude-Session`, `Agent-Logs-Url`) can leak internal links into permanent, widely cloned history: keep them only where the repo audience may see them. The commit-msg hook (`zh msg`) validates the format of any recognized trailer present, fails an agent/vendor `Signed-off-by`, and warns on session/log trailers; it never strips attribution and never requires it.
- **ST-GIT-11 [DEFAULT]** Commit and pull-request messages disclose the minimum: feature-level what and why only. No settings or config keys (`Section:Key`, AppSettings paths), no infrastructure or deploy prerequisites, no security mechanics, no idempotency-key or data formats, and no recipient/data handling details in shared or public repositories — history is permanent and readable by everyone with clone access, long after the detail stops being useful. Sensitive detail goes through a private channel (direct message, private ticket, runbook with restricted access), never the message. Bad: "feat(notifications): outbox worker; sends when `Notifications:WorkerEnabled` and shared `Gateway:Enabled` are on, key `{Event}-Request-{id}-Customer`, fallback provider on NotReached only; deploy prerequisites: migration columns, gateway allowlist, IIS AlwaysRunning". Good: "feat(notifications): send queued notifications through the gateway, with one-time fallback". The commit-msg hook (`zh msg`) warns (never fails) on settings-like tokens, prerequisite/deploy sections, and over-long detail bodies; the same discipline applies to PR descriptions — keep the PR template to summary, risk, and test evidence.
- **ST-CI-01 [REQUIRED]** Third-party and first-party actions are pinned by full commit SHA with a version comment (`uses: owner/action@<40-hex> # vX.Y.Z`). Mutable tags and branch refs are forbidden: a moved tag is a supply-chain hole that runs with your token.
- **ST-CI-02 [REQUIRED]** Least-privilege pipeline token: workflows declare `permissions: {}` (or read-only) at the top level and grant write scopes per job only where the job needs them (`id-token: write` only on publish jobs, `contents: write` only on release jobs). `write-all` is forbidden. Scope: GitHub Actions workflows; other pipeline systems (Azure Pipelines, GitLab CI) apply the same least-privilege intent through their own token controls, and the deterministic checker classifies files by system instead of demanding GitHub keys everywhere.
- **ST-CI-03 [REQUIRED]** Untrusted code never runs with secrets. No `pull_request_target` or `workflow_run` job checks out and executes pull-request head code; fork pull requests receive no secrets; secrets are never echoed, printed, or passed into untrusted scripts.
- **ST-CI-04 [REQUIRED]** No download-and-execute in pipelines (piping a fetched script into a shell, unpinned installers). Tools come from pinned versions through package managers or checksum-verified downloads, and pipeline tools pass the same health gate as dependencies (ST-DEP-02).
- **ST-CI-05 [DEFAULT]** Every job declares `timeout-minutes`; concurrency groups cancel superseded runs on pull requests and integration branches; deployments run through protected environments.
- **ST-CI-06 [DEFAULT]** Workflow files are code: they are reviewed like code (CODEOWNERS covers `.github/workflows`), linted (actionlint or equivalent), and publish/deploy workflow changes follow the same pull-request discipline as product code (ST-GIT-01).
- **ST-CI-07 [REQUIRED]** Long-lived cloud or registry credentials in CI are forbidden where OIDC federation exists (Trusted Publishing, cloud OIDC roles). Stored tokens are scoped to one job's need, expire, and rotate on schedule (ST-SEC-14).
- **ST-CI-08 [REQUIRED]** `actions/checkout` sets `persist-credentials: false`. The persisted token sits in git config where later steps and uploaded artifacts can leak it. A job that pushes authenticates explicitly (token input or environment) and records why beside the step.
- **ST-CI-09 [REQUIRED]** `run:` scripts never interpolate untrusted contexts (`github.event.*`, `github.head_ref`, `github.ref`/`ref_name`, dispatch inputs, secrets) through `${{ }}`: template expansion happens before the shell parses, so attacker-controlled text becomes code. Pass values through `env:` and reference shell variables.
- **ST-CI-10 [DEFAULT]** Pull requests run dependency review: a change that introduces a dependency with a high or critical advisory fails the pull request before merge.
- **ST-CI-11 [DEFAULT]** Published packages carry build provenance attestations generated in the publish pipeline, so consumers can verify the artifact came from this repository and workflow.
- **ST-CI-12 [DEFAULT]** Workflow files pass a dedicated security lint (zizmor or equivalent) in CI, offline where the tool supports it. The lint complements the deterministic checker; it does not replace it.
- **ST-COMPOSE-01 [DEFAULT]** Compose service images are pinned to a version tag or digest; `latest` and untagged images are forbidden (a moved tag changes the runtime without a code change).
- **ST-COMPOSE-02 [DEFAULT]** Services do not run `privileged`, host network/pid/ipc namespaces, or added capabilities beyond the default set without a justification recorded beside the service (`zh-compose-ok` marker with the reason).
- **ST-COMPOSE-03 [DEFAULT]** Every long-running service declares a `healthcheck`, so dependents and orchestrators can tell ready from merely started.
- **ST-COMPOSE-04 [DEFAULT]** Every service declares a `restart` policy; the default (no restart) is a decision, not an accident.
- **ST-COMPOSE-05 [DEFAULT]** Secrets reach services through env files or secret references, never plaintext values in the compose file (ST-SEC-01 applies to compose files as committed config).

## 15. Security

- **ST-SEC-01 [REQUIRED]** No secrets in code or committed config. Local: user-secrets or environment variables. Server: environment variables or a secret store.
- **ST-SEC-02 [REQUIRED]** Raw SQL is parameterised only. String concatenation into SQL is forbidden (see ST-PAT-01).
- **ST-SEC-03 [REQUIRED]** Injection defences hold on every input path: SQL, command, path traversal, LDAP and XSS sinks are parameterised, validated or encoded as their context requires.
- **ST-SEC-04 [REQUIRED]** Authentication and authorization are checked on the server for every endpoint and hub method. Client-side checks are never the authorization. Object-level access checks prevent IDOR.
- **ST-SEC-05 [REQUIRED]** No tokens, connection strings or user data in logs, build reports or error responses.
- **ST-SEC-06 [REQUIRED]** AI features send only what the feature needs; never secrets or other users' data to an AI provider.
- **ST-SEC-07 [REQUIRED]** Encryption is AES-GCM only. Passwords use `PasswordHasher<T>` or PBKDF2. Integrity hashes are SHA-256 or stronger. Never 3DES, ECB or MD5.
- **ST-SEC-08 [REQUIRED]** No unsafe deserialization, no disabled TLS validation, no hand-rolled cryptography.

- **ST-SEC-09 [REQUIRED]** Server-side request forgery is treated as broken access control: outbound URLs from user input are allow-listed by scheme and host, redirects are re-validated, and cloud metadata endpoints are unreachable from application code.
- **ST-SEC-10 [REQUIRED]** Secure configuration is code-reviewed like code: debug modes off, default credentials removed, directory listing and verbose errors off, security headers set, and configuration drift is checked in CI where the platform supports it.
- **ST-SEC-11 [REQUIRED]** Exceptional conditions fail safe: timeouts, resource exhaustion and partial failures leave data consistent (transactions, compensation) and never bypass authorization or validation. Fail-open paths are forbidden.
- **ST-SEC-12 [REQUIRED]** Security events are logged and alerted, not only recorded: authentication failures, authorization denials and integrity failures raise alerts with an owner. Logs are tamper-evident where the platform supports it.
- **ST-SEC-13 [DEFAULT]** Passwordless sign-in (passkeys/WebAuthn) is offered where the identity stack supports it; passwords remain only where passkeys cannot serve the users.
- **ST-SEC-14 [REQUIRED]** CI runs secret scanning on every change. A leaked secret is rotated, not only removed from history.
- **ST-SEC-15 [REQUIRED]** CI workflow files never hardcode environment-specific identifiers or endpoints. Sonar project keys, Sonar host URLs, cloud account IDs, registry hosts and tokens come from repository variables or secrets (`${{ vars.* }}`, `${{ secrets.* }}`) or environment configuration, never inline literals in YAML. A checked-in `sonar-project.properties` carries analysis scope (sources, tests, exclusions) but not the project key or host; CI passes them from variables. Inline copies go stale, break forks and instance moves, and invite token pasting beside them.
- **ST-SEC-16 [DEFAULT]** Deep security scanning (CodeQL or equivalent whole-program taint analysis) runs on every PR targeting UAT or Prod and on manual demand (`zh codeql` locally, workflow dispatch in CI); it is not an edit-time or every-PR gate. Error-level results block the promotion. Results publish to the repo Security tab (SARIF) and to the BuildReports security page. Private-code licensing constraints are recorded as an OVERRIDE with the compensating control (Sonar taint rules) named.

## 16. Observability

Logging rules live in section 7; this section covers traces, metrics and health.

- **ST-OBS-01 [REQUIRED]** Services emit the three signals through OpenTelemetry: traces (`ActivitySource`), metrics (`Meter`) and structured logs (`ILogger`), exported over OTLP to a collector. Vendor SDKs are not referenced directly in application code.
- **ST-OBS-02 [REQUIRED]** Logs carry the current trace and span IDs (logging scopes or the OpenTelemetry log bridge), so a log line joins its trace. Error responses expose the trace ID for support correlation.
- **ST-OBS-03 [REQUIRED]** Metric tags are low-cardinality and bounded. Per-request values (user IDs, entity IDs) belong in traces and logs, never in metric dimensions.
- **ST-OBS-04 [REQUIRED]** Health endpoints split liveness from readiness: liveness checks only that the process answers; readiness checks dependencies. Dependency checks never sit on liveness (a database failover must not restart every instance). Health output is minimal: no versions, connection strings or exception details.
- **ST-OBS-05 [DEFAULT]** Instrument business operations with custom spans and counters (orders placed, messages processed, latency percentiles). Automatic instrumentation covers plumbing; domain questions need domain telemetry. Sampling and exporter cost are decided in the project guide.
- **ST-OBS-06 [DEFAULT]** Counters count what their name says: a counter named per-X increments once per X, and fan-out counting is named per fan-out unit. Loss and drop counters are exposed in metrics and status surfaces; a drop recorded only in a log line is not counted.

## 17. Time handling

- **ST-TIME-01 [REQUIRED]** Production code never reads the system clock directly. Inject `TimeProvider`, register `TimeProvider.System` once, and call `GetUtcNow()`. Read the clock once per operation and reuse the value.
- **ST-TIME-02 [REQUIRED]** Delays, timers and timeouts use the `TimeProvider` overloads (`Task.Delay(delay, time, ct)`, `PeriodicTimer(period, time)`, `WaitAsync(timeout, time)`), so tests control waiting without sleeping.
- **ST-TIME-03 [REQUIRED]** Instants are stored and exchanged in UTC as `DateTimeOffset`. Local time and time zones are presentation concerns, converted at the edge. Calendar and recurrence math uses a calendar-aware library (NodaTime) decided in the project guide, never hand-rolled `AddMonths` arithmetic.
- **ST-TIME-04 [DEFAULT]** Time-dependent rules are tested at the boundary: one tick before, exactly on, and just after, including across midnight UTC, with `FakeTimeProvider`. No tolerance windows or sleeps to make time tests pass.

## 18. Backend API contract

- **ST-API-01 [REQUIRED]** One error contract per API: the library envelope (ST-LIB-01) with server-decided HTTP status, or RFC 9457 Problem Details where the project guide chooses it. Error bodies carry code, messages and trace ID only (ST-ERR-07).
- **ST-API-02 [REQUIRED]** Mutating endpoints that clients may retry (payments, orders, submissions) support an `Idempotency-Key` header: the first response is stored with the key and replayed for duplicates within its retention window. Duplicate execution on retry is a defect.
- **ST-API-03 [REQUIRED]** List endpoints are paged. Large or fast-changing collections use keyset (cursor) pagination; offset pagination is limited to small, stable sets. Page size has a server-enforced maximum.
- **ST-API-04 [REQUIRED]** Public and partner APIs are rate-limited with partitioned policies (per client, user or IP) returning 429 with `Retry-After`. Expensive operations (exports, reports, search) carry concurrency limits.
- **ST-API-05 [DEFAULT]** Breaking changes ship in a new contract version (ST-LIB-12). Deprecated versions announce sunset with `Deprecation`/`Sunset` headers and a removal date in the project guide.
- **ST-API-06 [DEFAULT]** Cacheable GET responses send validators (`ETag`/`Last-Modified`) and honor conditional requests. Responses that must not be stored send explicit `Cache-Control: no-store`.
- **ST-API-07 [REQUIRED]** A client disconnect is not a server error: cancellation caused by the client going away ends the request silently, never as a 500 or an error log. Global error handlers must not throw; guard response writes against an already-aborted token. ST-ERR-04 still applies: the cancellation propagates to the transport boundary, which treats client abort as disconnect, not failure.
- **ST-API-08 [REQUIRED]** Absent is not zero: an unknown or absent value in any contract is nullable or an explicit state, never 0, false or empty. No sentinel value stands for absence; a real zero and "unknown" must be distinguishable by the consumer.
- **ST-API-09 [DEFAULT]** Unknown-resource behavior is consistent: the same unknown identifier yields the same outcome class (not-found error vs empty result) across endpoints and across store implementations, never depending on which store is wired in.
- **ST-API-10 [REQUIRED]** Public API breaks are declared, never slipped in: removing or renaming a public member, or changing its signature incompatibly, ships only with a major version step (0.x: a minor step) or a breaking-changes note changed in the same diff naming each break. Additions and new optional parameters are not breaks. `zh api-diff` (opt-in, in `pr`/`release` once agreed) snapshots the public Python (`__all__`/public names, AST) and C# (public types/members) surface of the files a diff touches against the base ref and fails undeclared breaks (ST-API-05 made machine-checked).

## 19. Messaging

- **ST-MSG-01 [REQUIRED]** Message handlers are idempotent. Every transport delivers at least once; duplicate delivery must not duplicate effects (dedupe keys, upserts, or processed-message records).
- **ST-MSG-02 [REQUIRED]** State changes and their outgoing messages commit together (transactional outbox or equivalent). Publishing after commit without an outbox is forbidden where a lost message loses business data.
- **ST-MSG-03 [REQUIRED]** Poison messages go to a dead-letter destination with the failure reason recorded, and dead letters are monitored and replayable. No infinite retry loops.
- **ST-MSG-04 [DEFAULT]** Transport choice is recorded in the project guide. House default for internal fan-out is Redis Pub/Sub, with Streams where replay is needed; a durable broker (or MassTransit over one) is adopted when durable replay, independent consumers that must not miss messages, or ingress beyond roughly 10k messages/second requires it.
- **ST-MSG-05 [DEFAULT]** Consumers acknowledge only after successful processing (manual offset/ack management), bound prefetch/concurrency, and shut down gracefully without dropping in-flight messages.
- **ST-MSG-06 [REQUIRED]** Where consumers apply messages in order, publishes are awaited in order or flow through a bounded ordered channel drained on shutdown (ST-HOST-05). Fire-and-forget publishing is allowed only where loss and reordering are documented as acceptable for that stream, with failures observed (ST-ASYNC-05); a synchronous publisher today does not excuse a fire-and-forget call site.
- **ST-MSG-07 [REQUIRED]** Every bounded queue or channel declares its full behavior (block, drop-oldest, drop-newest, reject) chosen per stream criticality, written where the queue is created. Routing and filtering happen before enqueue, so shared capacity is not spent on work that will be discarded. Every drop increments a surfaced counter (ST-OBS-06), and drops on critical streams alert. An unbounded queue on a live path is a finding unless its growth is bounded by construction.
- **ST-MSG-08 [REQUIRED]** Consumers of sequenced streams verify monotonicity: duplicates are dropped, gaps are detected and trigger resync, and out-of-order items follow a stated per-stream policy (drop, buffer, apply) that keeps derived state consistent. Sequence values are never assigned blindly from incoming items; the late-item policy, including its effect on derived state, is stated per stream.
- **ST-MSG-09 [DEFAULT]** Batching closes on size or time, whichever comes first, and the time bound is an actual wait (for example `WaitToReadAsync` with a timeout), not a non-blocking drain loop beside an unused token. Recurring sweeps run on deadline cadence (ST-HOST-04): the period is the interval, not interval plus work duration. A declared latency ceiling is measured (ST-LOG-04); an unmeasured ceiling is a comment, not a budget.
- **ST-MSG-10 [REQUIRED]** Subscriptions to live state validate and build the snapshot before the connection joins live groups, or buffer live items during the snapshot and dedupe by sequence (ST-MSG-08). Snapshot items carry their real sequence or position, and the snapshot states the sequence it is current as of. A failed snapshot never leaves a joined-but-unserved connection.
- **ST-MSG-11 [DEFAULT]** Reconnection recovery is single-flight: one recovery runs at a time and triggers during recovery mark state dirty instead of queuing full recoveries. The recovery state machine always has a path back to live driven by recovery completion, never gated on the state it is restoring. Recovery failures are observed, not fire-and-forget.

## 20. Hosting and background work

- **ST-HOST-01 [REQUIRED]** Background loops catch, log and keep running, or exit non-zero so the supervisor restarts the process. An unhandled exception that stops the host silently is a defect.
- **ST-HOST-02 [REQUIRED]** Every loop and delay honors the stopping token; shutdown finishes within the host timeout, draining or checkpointing in-flight work.
- **ST-HOST-03 [DEFAULT]** Scheduled jobs are idempotent and overlap-safe: a second instance or a retry must not double-apply effects (leases, dedupe keys, or single-runner locks).
- **ST-HOST-04 [DEFAULT]** Periodic work uses `PeriodicTimer` with the injected `TimeProvider` (ST-TIME-02); missed ticks coalesce by design and the job tolerates it.
- **ST-HOST-05 [REQUIRED]** Shutdown drains queued work: on stop, writers complete and queued items drain within a bounded timeout. Work that cannot drain is counted and logged as dropped-on-shutdown with its count, never silently discarded.

## 21. Performance measurement

- **ST-PERF-01 [REQUIRED]** Performance claims come from measurement, never from intuition: a fixed harness (BenchmarkDotNet for micro-benchmarks; the same scenario and load for system measurements) so numbers stay comparable across changes.
- **ST-PERF-02 [DEFAULT]** Latency-critical paths record p50/p95/p99 and throughput before and after a change, and the decision (including runtime choices such as Native AOT per phase) is written down with its numbers.
- **ST-PERF-03 [DEFAULT]** Hot paths avoid avoidable allocations: span-based parsing, pooled buffers and writers where profiling shows allocation pressure. Optimization without a profile is a review finding.
- **ST-PERF-04 [DEFAULT]** Libraries stay trim/AOT compatible where their consumers need it (`IsAotCompatible`, no unannotated reflection); trim warnings in library builds are errors or justified suppressions.
- **ST-PERF-05 [DEFAULT]** A bounded cache shared across keys, tenants or instruments evicts fairly per key (per-key caps, segmented eviction or weighted shares), so one hot key cannot evict other keys' entries. The policy and its fairness bound are stated where the cache is defined; evictions are counted per ST-OBS-06.

## 22. Money

- **ST-MONEY-01 [REQUIRED]** Money is `decimal` (or integer minor units), never `float`/`double`. Amounts always travel with their currency code.
- **ST-MONEY-02 [REQUIRED]** Rounding mode is explicit at every money boundary (calculation, storage, display) and recorded in the project guide. Midpoint cases are tested.
- **ST-MONEY-03 [DEFAULT]** Money crosses APIs as decimal strings or minor units per the contract, never as binary floating point.

## 23. Privacy

- **ST-PRIV-01 [REQUIRED]** Personal data is classified in the project guide (what is collected, why, retention period). Logs and telemetry never carry personal data beyond identifiers needed for support (extends ST-LOG-03).
- **ST-PRIV-02 [DEFAULT]** User data has an export path and a delete path before public release, including derived data and backups policy.
- **ST-PRIV-03 [DEFAULT]** Data residency (where user data is stored and processed) is decided in the project guide and enforced by configuration, not by convention.

## 24. AI features

- **ST-AI-01 [REQUIRED]** AI features degrade gracefully: provider timeouts, rate limits and outages produce a defined fallback (cached, reduced, or a clear error), never a hung request or silent wrong output.
- **ST-AI-02 [DEFAULT]** Prompts, models and tool definitions are versioned artifacts in the repo; a change to any of them runs the feature's eval set before merge.
- **ST-AI-03 [DEFAULT]** AI calls carry cost and token budgets per request and per tenant where applicable, enforced in code, with usage logged (without user content, ST-SEC-06).
- **ST-AI-04 [DEFAULT]** Model output is untrusted input: validated against schemas and authorization before it drives actions, exactly like user input.

# Part 2 — Frontend

## 25. TypeScript core

- **ST-FE-TS-01 [REQUIRED]** `strict: true` plus `noUncheckedIndexedAccess`, `noImplicitOverride`, `exactOptionalPropertyTypes`.
- **ST-FE-TS-02 [REQUIRED]** No `any`; use `unknown` and narrow. Non-null `!` only right after a check the compiler cannot see, with a comment.
- **ST-FE-TS-03 [DEFAULT]** PascalCase types with no `I` prefix; camelCase functions, variables and properties; `UPPER_SNAKE_CASE` true constants.
- **ST-FE-TS-04 [REQUIRED]** Transport models are `*Request` / `*Response` / `*Settings`; no `Dto` suffix (same as backend).
- **ST-FE-TS-05 [DEFAULT]** Booleans read as questions. No `Async` suffix on promise functions; observables end in `$`.
- **ST-FE-TS-06 [DEFAULT]** Prefer union string literals over `enum`; `as const` objects for runtime values. Discriminated unions for results and states.
- **ST-FE-TS-07 [DEFAULT]** `readonly` on properties and arrays callers must not change.
- **ST-FE-TS-08 [DEFAULT]** Files are `kebab-case`, one exported concept per file. A package's public API is its entry point only. No default exports.
- **ST-FE-TS-09 [DEFAULT]** Package or brand prefix lives in the package scope only, never in type, function, component, selector or CSS class names.
- **ST-FE-TS-10 [REQUIRED]** The backend size thresholds apply unchanged (ST-PAT-09 to ST-PAT-13): function at most 50 lines, component or service class at most 500 lines, file at most 1000 lines, complexity at most 10, nesting at most 3, parameters at most 7. A component renders and binds; data shaping and business rules live in services or pure functions.

## 26. API contract and results

- **ST-FE-API-01 [REQUIRED]** Never hand-write API types. Generate them from the OpenAPI document or schema; generated files are never edited by hand.
- **ST-FE-API-02 [REQUIRED]** Unwrap the server envelope in one place (interceptor or client wrapper) into a `Result<T>` discriminated union. Components never see the raw envelope.
- **ST-FE-API-03 [REQUIRED]** Read the error `code`; never parse message text to decide behaviour. HTTP status is decided by the server.
- **ST-FE-API-04 [REQUIRED]** The browser draws, the server decides: no SQL, permission logic or business rules in the browser. Client checks are UX only; the server re-checks everything.
- **ST-FE-API-05 [REQUIRED]** Auth tokens never live in `localStorage` or `sessionStorage`. Prefer an HttpOnly, Secure, SameSite cookie or a BFF; credentialed requests only to the app's own API origin.
- **ST-FE-API-06 [REQUIRED]** Fallible calls return a result, not a thrown error. Throw only for programmer errors.
- **ST-FE-API-07 [REQUIRED]** Never swallow errors: no empty `catch`, no stream error handler that completes silently without logging and a user-visible state.
- **ST-FE-API-08 [DEFAULT]** Network, timeout and cancellation map to fixed client codes (`Network`, `Timeout`, `Cancelled`). Cancellation is not shown as an error.
- **ST-FE-API-09 [REQUIRED]** Pick the localized message by locale. Never show error codes or stack traces to users.

## 27. Localisation, RTL and dates

- **ST-FE-I18N-01 [DEFAULT]** Every app supports its locales, including RTL, from day one. `lang` and `dir` come from the active locale.
- **ST-FE-I18N-02 [REQUIRED]** CSS logical properties only (`margin-inline-start`, `inset-inline-start`, `text-align: start`); never `left`/`right` for layout. Directional icons mirror under RTL.
- **ST-FE-I18N-03 [REQUIRED]** No hard-coded user-facing text in templates or code in a multilingual app; every string goes through the i18n layer.
- **ST-FE-I18N-04 [DEFAULT]** Numbers, money and dates go through `Intl`; never string-concatenate dates. Hijri dates use the built-in Islamic calendar via `Intl`; the server stays the source of truth for stored values.
- **ST-FE-I18N-05 [DEFAULT]** Dates cross the wire as ISO 8601 strings and convert at the edge, not in components.

## 28. Styling and accessibility

- **ST-FE-STYLE-01 [DEFAULT]** Design tokens are CSS custom properties (`--zh-*`) defined once and themed by overriding. No raw hex or pixel values in components; spacing and type scales come from tokens, no magic numbers.
- **ST-FE-STYLE-02 [DEFAULT]** Component styles are encapsulated; globals live only in the app styles folder. Class names are kebab-case, prefixed in shared libraries.
- **ST-FE-STYLE-03 [DEFAULT]** No `!important` except to override unreachable third-party styles, with a comment.
- **ST-FE-A11Y-01 [REQUIRED]** Target WCAG 2.2 AA. Semantic HTML first; ARIA only when no native element fits.
- **ST-FE-A11Y-02 [REQUIRED]** Every interactive element is keyboard-reachable with a visible focus style; no `outline: none` without a replacement.
- **ST-FE-A11Y-03 [REQUIRED]** Every form control has a label; errors are linked with `aria-describedby`. Contrast at least 4.5:1 for text; never colour alone to carry meaning.
- **ST-FE-A11Y-04 [DEFAULT]** Automated axe checks run in component tests for shared components.

## 29. Frontend security

- **ST-FE-SEC-01 [REQUIRED]** No secrets in shipped frontend code or environment files; anything shipped to the browser is public.
- **ST-FE-SEC-02 [REQUIRED]** No raw HTML from users or the server into the DOM. Render sanitised HTML in a sandboxed iframe; any sanitizer bypass is reviewed and commented with the source and why it is safe.
- **ST-FE-SEC-03 [REQUIRED]** No `eval`, `new Function`, inline handler strings or custom user JavaScript. Pages are data, not code.
- **ST-FE-SEC-04 [REQUIRED]** Ship a Content Security Policy without `unsafe-eval`. External links open with `rel="noopener noreferrer"`.
- **ST-FE-SEC-05 [REQUIRED]** `npm audit` high and critical findings fail CI.

## 30. Frontend dependencies, formatting, testing, packaging

- **ST-FE-DEP-01 [REQUIRED]** Every third-party npm package passes the section 10 health gate before it is added. No vendor-licensed packages in libraries; licences are MIT, Apache-2.0 or BSD.
- **ST-FE-DEP-02 [REQUIRED]** Libraries declare framework packages as `peerDependencies`, never `dependencies`.
- **ST-FE-DEP-03 [DEFAULT]** Apps pin exact versions through the committed lockfile and install with `npm ci` in CI. Libraries use caret ranges on peers matching supported majors.
- **ST-FE-FMT-01 [DEFAULT]** Prettier owns formatting (print width 120, single quotes). The C# spacing profile does not apply to TypeScript, HTML or SCSS.
- **ST-FE-FMT-02 [DEFAULT]** ESLint owns correctness: no explicit any, explicit module boundary types on public APIs, no floating promises, strict equality, no console beyond warn/error, import ordering.
- **ST-FE-FMT-03 [DEFAULT]** TSDoc on every exported library symbol: summary, params, returns, throws where it can throw, example on entry points. Apps document only non-obvious code.
- **ST-FE-TEST-01 [DEFAULT]** Test behaviour through the public surface, not private internals. No real network in unit tests; mock at the HTTP layer.
- **ST-FE-TEST-02 [DEFAULT]** Shared components cover rendering, keyboard interaction, RTL layout and axe. End-to-end tests cover critical journeys only.
- **ST-FE-PKG-01 [REQUIRED]** SemVer per package, bumped in the same commit as the change. Breaking changes only in a major version, deprecated first.
- **ST-FE-PKG-02 [DEFAULT]** Libraries ship ESM with types and `sideEffects: false` unless they register global styles. Every package ships a README and a changelog.

## 31. Angular addendum

- **ST-FE-NG-01 [DEFAULT]** Standalone components only, zoneless change detection, `strictTemplates`, `strictInjectionParameters` and `strictInputAccessModifiers` on. Follow the official Angular style guide and CLI defaults unless this guide says otherwise.
- **ST-FE-NG-02 [DEFAULT]** Selector prefix `zh` in libraries; a short app prefix set in `angular.json` in apps. Injection tokens are `UPPER_SNAKE_CASE`. Provider functions are `provide<Thing>()`.
- **ST-FE-NG-03 [REQUIRED]** `OnPush` on every component (explicit before v22; the default on v22+, where it is not set explicitly).
- **ST-FE-NG-04 [REQUIRED]** Signal APIs for inputs and outputs (`input()`, `input.required()`, `output()`, `model()`); no `@Input` / `@Output` decorators.
- **ST-FE-NG-05 [REQUIRED]** Built-in control flow (`@if`, `@for` with `track`, `@switch`, `@defer`); no structural-directive control flow.
- **ST-FE-NG-06 [DEFAULT]** Route-level components load data; shared components take inputs and emit outputs only. No template logic beyond simple reads; derive with `computed()`. Host bindings via `host` metadata.
- **ST-FE-NG-07 [DEFAULT]** Signals for state; RxJS only for streams. Async data via the resource APIs. Bridge with `toSignal()` / `toObservable()`; never `subscribe()` in a component without `takeUntilDestroyed()`. `effect()` only for side effects that leave Angular, never to copy one signal into another.
- **ST-FE-NG-08 [DEFAULT]** `inject()` in field initializers. Services are `providedIn: 'root'` unless they hold per-feature state. Library configuration goes through one `provide<Thing>()` returning `EnvironmentProviders` with a typed `*Settings` and an `InjectionToken`.
- **ST-FE-NG-09 [DEFAULT]** Angular CDK for behaviour, Angular Material for app chrome. Libraries do not force a theme; they read the design tokens and the host app themes them. RTL logic uses the CDK `Directionality` service, never `document.dir` directly.
- **ST-FE-NG-10 [DEFAULT]** i18n uses built-in `@angular/localize` with per-locale builds; switching language reloads into the other locale build. A runtime i18n library only when an app must switch without reload, through the health gate.
- **ST-FE-NG-11 [REQUIRED]** Functional interceptors only. One envelope interceptor turns the server envelope into `Result<T>`; one error interceptor maps network, timeout and cancel to the fixed client codes. Every request is cancellable; search-as-you-type uses `switchMap` with debounce.
- **ST-FE-NG-12 [DEFAULT]** New forms use Signal Forms (v22+); existing reactive forms may stay until touched. Validation messages are keyed by the same error codes the backend returns. Client validation is UX only; the server result is final.
- **ST-FE-NG-13 [REQUIRED]** Never mark untrusted values as trusted through the DomSanitizer bypass-trust methods without a review comment naming the value's source and why it is safe. No `[innerHTML]` with server or user data; use the sandboxed preview iframe. XSRF configuration when the API uses cookie auth.
- **ST-FE-NG-14 [DEFAULT]** Tests run zoneless with `await fixture.whenStable()`; no `fakeAsync` reliance. Shared components use TestBed with CDK component harnesses.

## 32. Frontend performance

- **ST-FE-PERF-01 [DEFAULT]** Public pages meet Core Web Vitals at p75 field data (LCP, INP, CLS within Google's good thresholds), measured in CI with budgets per route; a budget breach is a finding, not a suggestion.
- **ST-FE-PERF-02 [DEFAULT]** Images ship responsive sizes in modern formats with explicit dimensions; fonts load with `font-display: swap` and subsetting. Third-party scripts load deferred and budgeted.

# Part 3 — MAUI

## 33. MAUI

- **ST-MAUI-01 [REQUIRED]** MVVM with CommunityToolkit.Mvvm source generators (`[ObservableProperty]`, `[RelayCommand]`). Views bind to view models; code-behind holds no business logic.
- **ST-MAUI-02 [REQUIRED]** Compiled bindings everywhere: `x:DataType` on every binding scope, binding warnings (XC0022/XC0025) treated as errors. Reflection-based bindings are forbidden in shipped builds.
- **ST-MAUI-03 [REQUIRED]** The UI thread does no I/O or CPU-heavy work. Async work marshals only UI updates back through the dispatcher. Startup registers services without doing work; non-essential initialization waits until after the first page renders.
- **ST-MAUI-04 [DEFAULT]** Lists use `CollectionView` with flat item templates and virtualization. Layouts prefer flat `Grid` over nested stacks; `Border` replaces `Frame`; `ListView` is not used.
- **ST-MAUI-05 [DEFAULT]** Platform code lives in `Platforms/` folders or partial classes behind interfaces. Handlers and mappers customize controls; renderers are migration steps only. Each platform follows its own conventions (navigation, back behavior, safe areas, text scaling).
- **ST-MAUI-06 [DEFAULT]** The compilation strategy is chosen per platform and recorded: ReadyToRun by default, NativeAOT where the app and its libraries are trim/AOT compatible. Trim warnings are fixed or justified, never shipped unexplained. Performance is measured on real devices in Release builds against a baseline.

# Part 4 — Python

## 34. Python

Detail lives in the skill reference `references/python.md`; each rule
below is that section's ID, cited in findings and named by
OVERRIDE/BYPASS tags.

- **ST-PY-01 [DEFAULT]** Check the declared Python version first (`requires-python`, `setup.py`, CI matrix); do not push newer syntax onto older targets without flagging the upgrade.
- **ST-PY-02 [DEFAULT]** Correctness traps: no mutable defaults or shared mutable class state, no late-binding closures, `is` only for `None`/sentinels, no binary floats for money, timezone-aware datetimes across boundaries, no shadowing builtins still needed in scope.
- **ST-PY-03 [REQUIRED]** Error handling: no bare or swallowing `except`; catch narrowly, never mask failure as a legitimate result, let cancellation propagate, leave no partial state, chain causes, retry only idempotent transient failures with bounds, timeout every external call, log once at the boundary with no secrets/PII.
- **ST-PY-04 [DEFAULT]** Resources: context managers for files, locks, connections and temp dirs; generator close semantics stated; timeouts on subprocess/HTTP clients.
- **ST-PY-05 [DEFAULT]** Excessive I/O: no N+1 or per-item calls/commits in loops; bound reads, pagination, caches and upload/response sizes; reuse sessions/pools; no sync I/O on the async path.
- **ST-PY-06 [REQUIRED]** Security: subprocess argv list form, never interpolated shell; path containment checked at the sink; no unsafe deserialization of untrusted data; secrets out of code, logs, messages and argv; parameterized SQL; TLS verification stays on; `secrets` for tokens.
- **ST-PY-07 [DEFAULT]** Typing and boundaries: annotations on public functions, parse external data into typed objects once at the edge, no `Any` holes at boundaries, abstractions only where a second implementation or test seam exists.
- **ST-PY-08 [DEFAULT]** Async: no blocking calls on the event loop; every task awaited, gathered or owned; cancellation propagates after cleanup; shared state across awaits is guarded.
- **ST-PY-09 [DEFAULT]** Imports and structure: top-level imports, no wildcard imports or import-time side effects, circular imports treated as a design finding, `__init__.py` re-exports are deliberate public API.
- **ST-PY-10 [DEFAULT]** Logging: `logging` not `print` in library/service code, lazy arguments, failure logged once where handled, no tokens/PII, expected caller-handled failures are not ERROR.
- **ST-PY-11 [DEFAULT]** Tests: match the repo framework (`unittest` assertions where used), assert behavior not implementation, fake time/randomness/network/filesystem seams, regression test fails before the bug fix.
- **ST-PY-12 [DEFAULT]** Enforcement: adopted `ruff.toml` in editor and CI on the supported matrix; reviewers do not re-report what ruff or `zh check` already catches.

# Part 5 — Angular

## 35. Angular

Detail lives in the skill reference `references/angular.md`; each rule
below is that section's ID, cited in findings and named by
OVERRIDE/BYPASS tags. It complements the Angular addendum in
section 31 (ST-FE-NG-01..14).

- **ST-NG-01 [DEFAULT]** Check the declared Angular version first (`@angular/core` in `package.json`); do not push newer idioms onto older apps without flagging the upgrade.
- **ST-NG-02 [DEFAULT]** Standalone components, not NgModules (no explicit `standalone: true` on v20+); small single-responsibility components; import only what the template uses, never `CommonModule`.
- **ST-NG-03 [REQUIRED]** OnPush on every component (explicit before v22, the default on v22+); zoneless where supported; no `detectChanges()` to paper over state that should be a signal.
- **ST-NG-04 [DEFAULT]** Signals for local state, `computed()` for derived state, `linkedSignal()` for tied state; pure `set`/`update`, never `mutate`; `effect()` only for side effects leaving Angular.
- **ST-NG-05 [REQUIRED]** Signal APIs for inputs and outputs (`input()`, `output()`, `model()`), `host` metadata over `@HostBinding`/`@HostListener`, `class`/`style` bindings over `ngClass`/`ngStyle`.
- **ST-NG-06 [REQUIRED]** Built-in control flow (`@if`, `@for` with meaningful `track`, `@switch`, `@defer`); no structural-directive control flow, no complex template logic, no per-pass function calls in bindings.
- **ST-NG-07 [REQUIRED]** No subscription leaks: `takeUntilDestroyed()`, `async` pipe or `toSignal()`; no nested `subscribe()`; flattening operator picked on purpose (`switchMap` search, `exhaustMap` submit, `concatMap` ordered writes).
- **ST-NG-08 [DEFAULT]** `inject()` in field initializers; one responsibility per service; `providedIn: 'root'` unless per-feature state; library config through one `provide<Thing>()` with typed settings.
- **ST-NG-09 [DEFAULT]** New forms use Signal Forms (v22+) or reactive forms over template-driven; validation messages keyed by backend error codes; client validation is UX only.
- **ST-NG-10 [DEFAULT]** Lazy-load feature routes, `@defer` heavy below-the-fold UI, respect bundle budgets; route components load data, shared components take inputs and emit outputs.
- **ST-NG-11 [REQUIRED]** Never DomSanitizer bypass-trust on user-controlled data (BLOCKER); no `[innerHTML]` with unsanitized data; XSRF for cookie-auth APIs; no secrets in shipped environment files.
- **ST-NG-12 [REQUIRED]** WCAG AA with AXE passing: semantic HTML first, focus management, contrast, valid ARIA, label-to-control, keyboard-paired click handlers.
- **ST-NG-13 [DEFAULT]** angular-eslint recommended + template/accessibility and typescript-eslint strict in CI; zoneless tests with `whenStable()`; reviewers do not re-report analyzer findings.

## Overrides template

Copy this into the project guide and keep every tag in this one section:

```markdown
## Generalized guide overrides

<!-- DEFAULT rules: replace freely. -->
- OVERRIDE ST-FMT-03: <replacement rule> — <reason>

<!-- REQUIRED rules: force-override only with approval and a review date. -->
- BYPASS ST-SEC-04: <reason> — approved: <name>, review: YYYY-MM-DD

<!-- Libraries: one tag per bypassed package. -->
- BYPASS-LIB <PackageId>: <reason> — alternative: <what replaces it>

<!-- Optional scope limits any tag to matching paths. -->
- OVERRIDE ST-NAME-07: <replacement rule> — <reason> [scope: src/legacy/**]
```

## Reviewer checklist

1. Find the project guide and its overrides section. Collect every `OVERRIDE`, `BYPASS` and `BYPASS-LIB` tag.
2. Validate each tag: ID exists, reason present, bypass approver and unexpired review date present, scope covers the changed code.
3. Check the library map before judging infrastructure code: a covering Available package must be used unless a valid `BYPASS-LIB` covers it.
4. Judge conventions against project rules first, then REQUIRED rules, then DEFAULT rules. Framework correctness and security also follow the stack references.
5. Cite the rule ID (and the tag, when one applies) in every guide finding's `Ref`.
6. Judge responsibility, not just size: a method under the line cap can still break ST-PAT-09 by mixing orchestration with work, and a small class can still break ST-PAT-10 by mixing concerns. Analyzers enforce the caps; the reviewer enforces the responsibility.
