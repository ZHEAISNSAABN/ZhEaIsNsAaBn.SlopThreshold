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
