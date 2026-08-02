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

## Development tests (Slice 1)

```bash
python -m pip install -e ".[dev]"
python -m pytest -q \
  tests/unit/test_ids.py \
  tests/unit/test_canonical.py \
  tests/conformance/test_canonical_vectors.py
```

## Implementation status

**Slice 1 only:** packaging foundation, deterministic error codes, identifier
validation, and owned canonical JSON encoding/parsing with golden vectors.

The complete ledger (append, storage, replay) is not implemented yet.
