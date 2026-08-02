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

## Development tests (through Slice 5)

```bash
python -m pip install -e ".[dev]"
python -m pytest -q \
  tests/unit \
  tests/conformance \
  tests/adapter \
  tests/concurrency \
  tests/durable
```

## Implementation status

**Slice 5:** SQLite durable adapter with transactional append, restart
persistence, rollback fault injection, and parity with MemoryStorage.

Final qualification packaging is not implemented yet.
