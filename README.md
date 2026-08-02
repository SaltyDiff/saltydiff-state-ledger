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

## Development tests (through Slice 4)

```bash
python -m pip install -e ".[dev]"
python -m pytest -q \
  tests/unit \
  tests/conformance \
  tests/adapter \
  tests/concurrency/test_memory_concurrent_append.py
```

## Implementation status

**Slice 4:** Deterministic replay modes (`acceptance`, `causal`, `ancestors`)
over in-memory accepted-event snapshots.

Durable SQLite storage is not implemented yet.
