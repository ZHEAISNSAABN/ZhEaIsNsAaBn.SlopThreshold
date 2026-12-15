# ZhEaIsNsAaBn packages - usage rules

Loaded on touch only: when a diff uses one of these packages, load that
package's section. Guidance for the reviewing agent, not a build gate.

## ZhEaIsNsAaBn.LayerResponse
- Expected failures return a failed Result; do not throw for control flow.
- Check IsFailureOrEmpty for "no value" - it covers failure, null, empty
  string and empty collection; 0 and false are real values, never "empty".
- Error equality is Code+Type+Arguments; do not compare Message text.
- Message is the dev/fallback text; LocalizedMessage is the resolved
  output. Never surface Message to end users when localization is wired.
- OperationCanceledException propagates - never wrap it into a Result.
- Use CommonErrors codes before inventing new error codes.

## ZhEaIsNsAaBn.AspNetCore.APIResponses
- Every HTTP response uses the BaseResponse envelope; no bare DTO returns,
  no ad-hoc anonymous error objects.
- Status mapping goes through the package; do not hand-map error codes to
  status codes in controllers.
- Internal surrogate keys never appear in response DTOs.

## ZhEaIsNsAaBn.AspNetCore.ExceptionHandlers
- Register via the fluent builder; handlers emit the same BaseResponse
  envelope - do not add a second error format beside it.
- Cancellation is not an error response; let it propagate.

## ZhEaIsNsAaBn.Serilog.BasicLog
- Registration dialect: fluent builder ending in Build();
  ReadFromConfiguration coexists. Granular pieces only as needed.
- No bundled vendor sinks; consumer sinks are never force-wrapped in async.
- [LogIgnore] Omit/Mask is recursive; mark sensitive DTO properties
  instead of hand-redacting log calls.
- DB request-log storage is the consumer's via IRequestLogStore; capture
  activates only when a store is registered.

## ZhEaIsNsAaBn.OpenAPI.Basics
- net10.0-only. Native Microsoft.AspNetCore.OpenApi, not Swashbuckle.
- Examples are endpoint-local; envelope error examples are generated, do
  not hand-write them.

## ZhEaIsNsAaBn.Domain
- Contracts and attributes only - no behavior, no infrastructure
  references leaking into the domain package.

## ZhEaIsNsAaBn.EFCore
- Planned, not yet on nuget.org; do not add a PackageReference until
  0.9.0 publishes.
- Provider-neutral core: base DbContexts, fluent registration, auditing
  and soft delete, value converters, classified error ladder. Provider
  specifics belong in the provider package, never in core.
- DbContext extensions return LayerResponse; expected database failures
  are failed Results, not thrown exceptions.
- Model conventions are configurable; Default is the full behavior,
  None opts out - do not fork conventions per project.

## ZhEaIsNsAaBn.EFCore.SqlServer
- Planned, not yet on nuget.org.
- Register per DbContext with WithSqlServer(); SQL error classification
  and parameterised stored procedures come from here, not hand-written
  error-number switches.

## ZhEaIsNsAaBn.ViewModels
- Planned, not yet on nuget.org.
- PagedResult and OrderDirection live here; do not copy them per project.

## ZhEaIsNsAaBn.AspNetCore.ExceptionHandlers.EFCore
- Planned, not yet on nuget.org.
- Register with WithDatabaseHandler() on the exception-handlers builder;
  database exceptions map to the same BaseResponse envelope through the
  context's IDbErrorClassifier - no second error format.

## ZhEaIsNsAaBn.EFCore.PhoneNumbers
- Planned, not yet on nuget.org. Opt-in satellite: only apps with phone
  columns take the libphonenumber dependency.
- PhoneNumber properties store as E.164 text; default region is
  configurable, null means international format - never hardcode a region.

## ZhEaIsNsAaBn.EFCore.Identity
- Planned, not yet on nuget.org. Opt-in satellite: apps without Identity
  never carry the Identity EF package through core.
- BaseIdentityDbContext carries the shared conventions and sealed
  OnModelCreating; extend it, do not re-implement convention wiring.

## ZhEaIsNsAaBn.APPSettings
- Planned, not yet on nuget.org.
- Per-environment values (Dev, UAT, Production) picked by the bound
  EnvironmentSettings, UAT fallback when no environment is set; no
  scattered environment if/else config reads.
