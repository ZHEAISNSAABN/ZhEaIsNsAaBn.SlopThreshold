# Test oracle: `zh test-oracle` and the flaky lifecycle

Coverage proves a line ran. It does not prove anything checked
the result. `zh test-oracle` grades the **oracle** - the part of
a test that can fail when the code is wrong - under the guide's
existing rules: core code is tested comprehensively
(ST-TEST-01) and coverage is a floor, not the goal
(ST-TEST-06). A covered line with no oracle is execution, not
behaviour.

It is a **separate gate from `zh flaky`**, deliberately.
`zh flaky` grades nondeterminism and the quarantine lifecycle
(ST-GATE-12, ST-TEST-14): a test that flips on the same code,
and the record that parks it. `zh test-oracle` grades whether
the test asserts anything meaningful at all. The opt-in and
the severity differ: snapshot-only and mock-only suites are
legitimate in some repos and assertion-free smoke tests exist
in every legacy suite, so oracle findings **warn whole-repo**
and only a smell **the diff introduces fails**, while flaky
quarantine debt fails outright. One gate with two severities
would force one opt-in decision onto two different risks.

Everything is **static and offline**: Python from the AST,
C#/TS regex-light with brace-matched bodies, no test runner
runs. It is **opt-in, default off**: running `zh test-oracle`
directly always grades; declaring a `test_oracle` block in
`zh.json` grades it in `zh pr` (not in `zh check`). A repo
with no Python/C#/TS test sources skips and states the
position - never a silent pass.

## Opting in

```json
{
  "test_oracle": {
    "enabled": true,
    "allow": ["tests/LegacyTests.cs:snapshot-only"]
  }
}
```

`enabled: false` keeps the block but skips the gate in
`zh pr` (a direct run still grades). `allow` entries are a
path, or `path:kind`, kept deliberately - the same shape as
`zh flaky` allow entries. A malformed block - unknown key,
non-boolean `enabled`, non-list `allow` - fails named, so a
typo cannot silently disable the gate.

## The smells

One primary kind per test, at `file:line` with the test name;
a commented-out assertion beside a live oracle is reported
beside the primary kind. Precedence: commented-assertion
(when it is the only oracle) over empty, empty over
assertion-free, tautology/snapshot-only/mock-only when every
oracle in the test is that weak.

- **empty-test** - the body is `pass`, a docstring, an empty
  block, or only `return`/`Task.CompletedTask`. Write the
  oracle or delete the test.
- **assertion-free** - the test runs code and asserts
  nothing. Assert the behaviour, not the execution.
- **no-assert-async** - the async form of assertion-free:
  the test awaits (or returns a `Task`) and asserts nothing,
  so a rejected promise can still pass.
- **tautology** - the assertion is always true: `assert True`,
  `assert value == value`, `self.assertEqual(total, total)`,
  `Assert.True(true)`, `Assert.Equal(total, total)`,
  `Assert.Pass()`, `expect(true).toBe(true)`,
  `assert.equal(total, total)`. A tautology beside a real
  assertion still warns - it is dead weight that reads as
  coverage.
- **snapshot-only** - the only oracle is a snapshot:
  `snapshot.assert_match(...)`, `assert result == snapshot`,
  Verify.Xunit `await Verify(...)`,
  `expect(...).toMatchSnapshot()` and its inline/file forms.
  Snapshots bless whatever the code does today; add a
  behaviour assertion beside the snapshot and the test
  passes.
- **mock-only** - the only oracle verifies a mock
  interaction: `mock.save.assert_called_once()`,
  `_mock.Verify(...)`, `_service.Received(1).Save()`,
  `expect(save).toHaveBeenCalledTimes(1)`. Assert the
  outcome the interaction produced, beside the interaction
  check.
- **commented-assertion** - an assertion is commented out
  inside the test. Restore it, or delete it with the test;
  a commented oracle is how a regression ships under a green
  suite.

What counts as a real oracle, per language:

- **Python** (AST, `test*` functions and test-class methods):
  `assert` statements, `self.assert*`, `pytest.raises` /
  `pytest.warns`, and calls to `assert_*` / `verify_*` /
  `check_*` helpers. Assertions inside a nested helper
  function do not count - the helper is judged on its own
  only if it is itself a test.
- **C#** (`[Fact]`, `[Theory]`, `[Test]`, `[TestCase]`,
  `[TestMethod]`, `[DataTestMethod]` methods, including
  expression-bodied): `Assert.*`, `AssertThat`, Shouldly
  `ShouldBe`-family and FluentAssertions `.Should()`.
  Bare `Verify(...)` is the Verify.Xunit snapshot;
  `receiver.Verify(...)` is a mock verification.
- **TS/JS** (`it(...)` / `test(...)` blocks; `.skip` and
  `.todo` are ignored - a visibly skipped test is not an
  oracle smell): `expect(...)` chains, `assert(...)` /
  `assert.*(...)`, chai `.should`. Each `expect` chain is
  one oracle, classified by its matcher.

## Warn whole-repo, fail diff-introduced

A finding whose test overlaps the changed lines vs the base
ref (staged index, `--diff` vs `HEAD`, `--base` for a
PR-sized range; untracked test files count as introduced)
**fails** as `new/changed ...`. A pre-existing finding in a
committed, untouched test **warns**. With no base ref beyond
`HEAD`, only uncommitted or untracked tests can fail, and
the gate says so. This is the deadcode/complexity ratchet
shape: legacy debt stays visible without blocking, new debt
does not land.

## Flaky lifecycle (`zh flaky` extensions)

The lifecycle half of this slice extends the existing
`zh flaky` gate; it does not duplicate it. The static
heuristics (sleep, wall clock, unseeded random, network,
order-dependence, shared state) and the recorded-flip
grading are unchanged. Three lifecycle rules are new:

- **Quarantine needs an owner and an issue link**
  (ST-TEST-14: quarantined "with an issue and an owner in
  the same change that quarantines it"). A quarantine entry
  in `.slopthreshold/flaky.json` (or `zh.json` `flaky`) now
  parks a test only with all of `test`, `owner`, `issue`,
  `reason` (two words minimum) and `expires` (`YYYY-MM-DD`).
  `issue` is a link - `https://...`, or the `#123` /
  `owner/repo#123` shorthand. Missing any field fails
  named; an **expired quarantine still fails**, as before,
  so the park cannot become permanent.

  ```json
  {
    "history": {"tests/test_app.py::test_x": ["pass", "fail"]},
    "quarantine": [{
      "test": "tests/test_app.py::test_x",
      "owner": "hassan",
      "issue": "https://example.com/issues/12",
      "reason": "clock race in fixture",
      "expires": "2027-01-31"
    }],
    "flips_threshold": 3
  }
  ```

- **Flips past a threshold suggest auto-quarantine.** A test
  whose recorded runs flip at or past `flips_threshold`
  (default 3, in `zh.json` `flaky` or `flaky.json`; an
  invalid value fails named) and is not quarantined is
  flagged with an **auto-quarantine suggestion**: fix it, or
  quarantine it with owner + issue link + reason + expiry.
  zh suggests; a human quarantines - the gate never writes
  the quarantine record for you, because the owner and the
  issue are the point. Below the threshold, flips are named
  as before. A quarantined test past the threshold reports
  its park, not a suggestion.
- **CI retry counts warn as masking** (ST-GATE-12: never
  retried into silence). Retry configuration in
  `.github/workflows/*.yml`/`*.yaml`, `azure-pipelines.yml`,
  `.gitlab-ci.yml`, `bitbucket-pipelines.yml` or a
  `Jenkinsfile` - `max_attempts`, `retry_attempts`,
  `retryCountOnTaskFailure`, `retries`, `--reruns N`,
  `retryTimes(n)`, Jenkins `retry(n)`, or a retry action
  (`uses: ...retry...`) with no count beside it - warns at
  `file:line` as `ci-retry xN`. A retry that turns red
  green hides exactly the flip `flaky.json` history exists
  to record. `retries: 0` and commented-out retry lines do
  not warn; `allow` entries (`path` or `path:ci-retry` in
  the flaky config) silence a deliberate, recorded retry.
