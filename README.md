# State Ledger

Deterministic, append-only **State Ledger** — a standalone high-assurance
primitive.

## Authority

[`CONTRACT.md`](CONTRACT.md) is the sole normative authority for the public API
and externally observable behavior. Internal modules are non-contractual.

Normal consumers should import public surfaces from the package root:

```python
from state_ledger import StateLedger, MemoryStorage, SqliteStorage
```

## Scope

This repository contains only the State Ledger product. It has no host-product
dependencies and does not include networking, UI, orchestration, policy engines,
or consumer-specific integration adapters.

## Python

Requires **Python 3.12+**.

The runtime library uses the Python standard library only.

**Package version:** `0.1.0`

## Adapters (v0.1)

Standalone v0.1 includes:

- `MemoryStorage` — in-process adapter for tests and embedding
- `SqliteStorage` — durable single-process SQLite adapter

## Development tests

```bash
python -m pip install -e ".[dev]"
python -m pytest -q \
  tests/unit \
  tests/conformance \
  tests/adapter \
  tests/concurrency \
  tests/durable
```

## Standalone qualification

Offline qualification gate (requires the `[dev]` extra for pytest):

```bash
python -m state_ledger.qualify
```

This runs the full approved test tree, deterministic repeat checks, and a clean
temporary-environment install/import smoke test. Receipts are written under
`qualification/out/` (not committed). See `docs/QUALIFICATION.md`.
