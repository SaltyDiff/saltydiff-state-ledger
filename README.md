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

## Development tests (through Slice 2)

```bash
python -m pip install -e ".[dev]"
python -m pytest -q \
  tests/unit/test_ids.py \
  tests/unit/test_canonical.py \
  tests/unit/test_digest.py \
  tests/unit/test_validate.py \
  tests/conformance/test_canonical_vectors.py \
  tests/conformance/test_identity_digest_vectors.py
```

## Implementation status

**Slice 2:** Slice 1 foundation plus payload/event/acceptance digests,
`event_id` computation, and storage-independent candidate validation with
golden vectors.

Append, persistence, query, and replay are not implemented yet.
