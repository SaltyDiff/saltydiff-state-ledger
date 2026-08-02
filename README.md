# State Ledger

Deterministic, append-only **State Ledger** primitive.

## Purpose

State Ledger records immutable events in named streams and exposes them for
lookup and replay. The ledger is the authority for accepted history; projections
and mutable status documents are outside its trust boundary.

## Scope

This repository is a **clean, standalone** product. It has no host-product
dependencies and does not include networking, UI, orchestration, policy engines,
or integration adapters.

## Python

Requires **Python 3.12+**.

The runtime library uses the Python standard library only.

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

## Implementation status

**Slice 6:** Standalone offline qualification gate. Pre-release version remains
`0.1.0a1`. No package publication, host integration, or multi-host claims.
