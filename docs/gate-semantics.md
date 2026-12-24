# Gate semantics: `zh gate-semantics`

`zh suppressions` judges the diff: a suppression the change
introduces names its rules and carries a reason. `zh
gate-semantics` judges the standing contract the diff leaves
behind (ST-GATE-07): every suppression that stays in the repo
carries a reason **and an expiry date**, baseline fingerprints
survive moving code, and recorded warning debt holds under
ceilings that only ratchet down. A suppression without an expiry
is a permanent park; a ceiling that can rise is a suggestion.
This gate makes both dated, reviewed decisions.

It is a separate gate, not an extension of `zh suppressions`,
because the scopes differ: suppressions is diff-scoped and
always on, so legacy debt is judged when touched, never in a
surprise sweep. Gate semantics is whole-repo and **opt-in,
default off**, so a repo adopts the sweep on its own schedule.
Running `zh gate-semantics` directly always grades; declaring a
`gate_semantics` block in `zh.json` grades it in `zh pr`.

## Opting in

```json
{
  "gate_semantics": {
    "missing": "warn",
    "max_warnings": 12,
    "ceilings": { "chars": 5, "complexity": 7 }
  }
}
```

- `missing`: severity for a suppression with no reason or no
  expiry - `"warn"` (default) or `"fail"`. Start at `warn`,
  sweep the repo, then flip to `fail` so new debt cannot land
  undated. An **expired** suppression, an invalid date, and a
  blanket suppression (uncoded `noqa`, `@ts-nocheck`, ...) fail
  under either setting.
- `max_warnings`: ceiling on total recorded warning debt.
- `ceilings`: per-check ceilings on recorded warning debt.
- `enabled`: `false` keeps the block but skips the gate in
  `zh pr` (a direct run still grades).

A malformed block - unknown key, non-integer or negative
ceiling, `missing` other than `warn`/`fail` - fails named, so a
typo cannot silently loosen the gate. When nothing exists to
grade (no suppressions, baseline, exemptions or ceilings), the
gate skips and states its position - never a silent pass.

## What carries a reason and an expiry

Every suppression carrier zh actually has. `zh.json` has no
suppression list and there is no `zh-suppress` token, so
`gate_semantics` is config, not a fourth carrier; config
exemptions owned by other gates (`chars_allow`, license
allowlists, flaky quarantine - which already requires reason
plus expiry) stay with those gates.

| Carrier | Reason | Expiry |
|---|---|---|
| Inline suppression (`noqa`, `type: ignore`, `NOSONAR`, `#pragma warning disable`, `SuppressMessage`, `eslint-disable`, `@ts-ignore`/`@ts-expect-error`) | Same line or comment directly above, as `zh suppressions` already requires | `zh-expires: YYYY-MM-DD` on the line or in the comment block directly above |
| `.slopthreshold/baseline.json` entry | Entry `reason` | Entry `expires` |
| `baseline.json` count | `reasons.<check>` | `expiries.<check>` |
| `baseline.json` health pins | `reasons.health` | `expiries.health` |
| `.slopthreshold/type-exemptions.txt` entry | Reason comment | `zh-expires: YYYY-MM-DD` in the reason comment |

```python
# zh-expires: 2027-03-01
# generated table stays wide until the codegen rewrite
x = render_table()  # noqa: E501
```

```json
{
  "version": 1,
  "counts": { "chars": 5 },
  "reasons": { "chars": "legacy files grandfathered at adopt" },
  "expiries": { "chars": "2027-03-01" },
  "entries": [
    { "check": "chars", "file": "src/a.cs", "rule": "ST-FMT-13",
      "count": 2, "reason": "legacy file grandfathered",
      "expires": "2027-03-01",
      "fingerprint": "sha256:0123456789abcdef" }
  ]
}
```

An expiry date alone is not a reason: `zh-expires: 2027-03-01`
with no justification still counts as missing its reason.
Expiring today still holds; expired yesterday fails - fix the
debt, remove the suppression, or renew it with a reason a
reviewer can act on. `zh baseline add <check> <file> <rule>
<count> --reason "..." --expires YYYY-MM-DD` records an entry
with its expiry and fingerprint stamped;
`zh baseline bootstrap-health --reason "..." --expires
YYYY-MM-DD` does the same for health pins.

Test sources are not scanned for inline suppressions: fixtures
deliberately contain suppression shapes as data, and grading
them would punish the suite for testing the gate. `zh
suppressions` still grades a test file the diff touches.

## Baseline fingerprint stability

A baseline entry may carry a `fingerprint`:
`sha256:<16 hex>` over check, file, rule and an optional
normalized `context` snippet. The fingerprint never covers a
line number, a count, a reason or an expiry, and normalization
strips volatile text from the context - `file:line` locations,
bare line numbers, dates/timestamps, hex hashes - and collapses
whitespace. Moving the code within the file, re-indenting it,
or re-recording it on another day keeps the fingerprint, so
grandfathered debt does not re-raise because code moved. This
is the audit result as well as the design: before this gate,
baseline identity was the `(check, file, rule)` key with no
fingerprint at all, so nothing volatile could leak in - the
fingerprint formalizes that identity instead of inventing a
line-numbered one.

The gate recomputes a declared fingerprint and fails a mismatch
(a stale or hand-edited fingerprint no longer names the debt it
grandfathers), fails the same fingerprint recorded twice, and
warns when an entry declares `context` without the fingerprint
stamp, naming the stamp to record.

## Hold-the-line ceilings

`max_warnings` and per-check `ceilings` cap the recorded
warning debt in `baseline.json` - zh has no persisted warning
ledger, so the baseline counts are that record (per-check debt
falls back to entry sums when no count is recorded, exactly as
baseline coverage does; the total never double-counts counts
plus entries). Debt above a ceiling fails, naming the count and
the ceiling. A ceiling for a check with no recorded debt holds
at zero.

Ceilings only ratchet **down** against the base ref: raising a
ceiling, or removing one while the gate stays declared, fails
with both values named. Adopting the first ceiling is allowed
and stated in the result (`ceiling ratchet not determinable vs
<base> ... first ceiling adopted`) when the base ref records
none - no `zh.json`, no block, or a malformed one there.
Deleting the whole `gate_semantics` block is the reviewed
opt-out: it is visible in the config diff, and the ratchet
grades every ceiling change short of that. Lower a ceiling as
debt is fixed; never raise it to go green - that is the line
the gate exists to hold.

In `--diff`/`--staged` mode a failure on untouched files is
reported as pre-existing debt, like the other whole-repo gates;
a relevant changed file keeps it blocking.
