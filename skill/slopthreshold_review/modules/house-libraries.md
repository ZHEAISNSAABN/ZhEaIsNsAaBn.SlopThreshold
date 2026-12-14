# House libraries module (load only for ZhEaIsNsAaBn-adopting repos)

Detect adoption by any of: the project guide's adoption line naming the
Generalized Style Guide, `ZhEaIsNsAaBn.*` package references, or
`@zheaisnsaabn/*` npm packages. When none is present, skip this module and
judge library use by the generic rules in the guide instead.

## The checks

The guide's ST-LIB rules are REQUIRED as a class: where an Available house
package covers a need, using it is mandatory and hand-rolling a duplicate
is a HIGH finding unless a valid `BYPASS-LIB` tag names the reason and the
alternative used.

1. Map the change's needs to the guide's package map (Available / Planned /
   Held). For each need an Available package covers, verify the package is
   used — or that a valid BYPASS-LIB tag exists.
2. Hand-rolled duplicates to hunt: response envelopes, exception handling,
   OpenAPI wiring (Swashbuckle is forbidden — OpenAPI.Basics with
   Microsoft.AspNetCore.OpenApi + Scalar), logging setup, validation
   plumbing, data-query builders, seeding, PDF printing, test bases,
   frontend page models and UiKit tokens.
3. Do-not-use list: ValidationResponses (duplicates LayerResponse),
   AspNetCore.Swagger, Xamarin, APPSettings (Held). Finding one in new
   code is a HIGH finding.
4. Planned/Not-yet needs (auth, SignalR helpers, API versioning): the code
   must sit behind an interface with a library-candidate TODO, so the
   future package can replace it without a rewrite.
5. Package health still applies: house packages are exempt from the
   third-party health gate, but their third-party dependencies are not.

## Package profile

The built-in `zheaisnsaabn` package profile ships with this edition:
`zh adopt --profile zheaisnsaabn` copies the ZhEaIsNsAaBn package set
(preferred versions, purposes, usage rules) into the project. When a
repository carries that copy, its `usage.md` sections are the usage
rules for those packages, loaded on touch per the profile section of
the main skill. Core and Sonar editions do not ship the built-in
profile; their users bring their own profiles.

## Severity

- Available package bypassed without a valid BYPASS-LIB tag: HIGH.
- BYPASS-LIB with a reason but no named alternative: treat as no tag (HIGH).
- Planned package need hand-rolled without interface + TODO: MEDIUM.
- Stale or expired BYPASS-LIB review date: LOW (stale-tag rule).
