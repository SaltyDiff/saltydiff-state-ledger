# Standalone qualification (v0.1)

## Command

```bash
python -m pip install -e ".[dev]"
python -m state_ledger.qualify
```

Qualification is **offline**. It does not require network services or external
repositories.

Normative behavior is defined solely by root [`CONTRACT.md`](../CONTRACT.md).
The coverage matrix in `docs/CONTRACT_COVERAGE.md` maps that contract to tests.
`docs/CONTRACT_v0.1.md` is a historical pointer only.

## What the gate runs

1. Static sealed-contract coverage audit (`docs/CONTRACT_COVERAGE.md` matrix),
   including presence of root `CONTRACT.md`
2. Full pytest tree: `tests/unit`, `tests/conformance`, `tests/adapter`,
   `tests/concurrency`, `tests/durable`
3. Deterministic subset re-run (2 rounds):
   - canonical golden vectors
   - identity/digest golden vectors
   - replay/digest determinism tests (explicit node ids)
4. Clean temporary virtualenv install from a locally built wheel (`--no-index`),
   then MemoryStorage and SqliteStorage public-API smoke tests

## Outputs

Written under `qualification/out/` (gitignored):

- `qual-result.json` — machine-readable receipt (`state-ledger-qualification-v1`)
- `qual-summary.txt` — short human summary

Do not commit these receipts; they bind to `repository_head` and would create a
self-referential commit loop.

## PASS / FAIL

- Exit `0` only when every phase passes.
- Exit nonzero on failed tests, determinism mismatch, install/import/smoke
  failure, uncovered contract category, or incomplete execution.
- A FAIL receipt is written when possible.
- Flaky tests are not retried until they pass.
