# Live proofs

Some gates wrap external engines or whole CLI flows. Mocked unit
tests prove the wiring; these proofs run the real thing. They live
in `tools/test_zh_live_proofs.py` and run in CI's **Live proofs
(real mutmut)** job, which installs mutmut hash-pinned from
`tools/requirements-live-proofs.txt`. Where mutmut is not installed
the mutation proof skips honestly — it never fakes a pass.

## What is proven

- **Mutation (ST-GATE-11), real engine.** A sample project
  (`calc.py` with tests that kill every mutant) is scored by a real
  mutmut run through `zh mutation`; the gate must report the score
  and pass. First live run (2026-12-15, mutmut 3.10.0): score
  100.0%, gate PASS. It also caught two real incompatibilities the
  mocks had hidden: mutmut 3 dropped `--paths-to-mutate` (the repo's
  `source_paths` config scopes the run instead, and `zh` now retries
  without the flag) and its summary line is emoji counts with an
  empty `mutmut results` when everything is killed (`zh` now parses
  that summary).
- **Flaky history (ST-GATE-12), end to end.** The real `zh flaky`
  CLI runs on a fixture repo: recorded pass/fail flips warn by test
  name with flip counts, a valid quarantine parks the test visibly,
  and an expired quarantine fails the gate (exit 1).
- **Fresh review-pack, end to end.** The real `zh review-pack` CLI
  packs a sample diff: the pack carries the diff, the three review
  lenses, and the untrusted-data warning, with no author prose and
  no secret-shaped file contents.

## Running them yourself

```bash
pip install mutmut pytest   # mutation proof only; others need neither
cd tools && python3 -m unittest test_zh_live_proofs -v
```

Without mutmut you will see one honest skip; the flaky and
review-pack proofs still run.
