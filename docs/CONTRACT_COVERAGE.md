# Sealed v0.1 contract → test coverage matrix

This matrix maps categories from root [`CONTRACT.md`](../CONTRACT.md) (sole
normative authority) to existing tests. Status reflects the repository at the
v0.1.0 gold-preparation surface.

`docs/CONTRACT_v0.1.md` is a non-normative historical pointer only.

| # | Category | Covering tests | Status |
| --- | --- | --- | --- |
| 1 | Canonicalization + timestamp rejection | `tests/conformance/test_canonical_vectors.py`, `tests/unit/test_canonical.py`, `tests/unit/test_validate.py::test_bad_timestamp_calendar` | covered |
| 2 | payload/event/acceptance digest stability | `tests/conformance/test_identity_digest_vectors.py`, `tests/unit/test_digest.py` | covered |
| 3 | Native root append | `tests/adapter/test_append.py::test_native_root_child_branch_join` | covered |
| 4 | Native child append | same | covered |
| 5 | Branch | `test_native_root_child_branch_join`, `test_replay.py::test_branch_join_and_causal_tiebreak` | covered |
| 6 | Multi-parent join | same | covered |
| 7 | Exact duplicate | `tests/adapter/test_idempotency.py` | covered |
| 8 | Identity conflict | `test_idempotency.py`, concurrency conflict tests | covered |
| 9 | Imported root vs lineage gap | `test_append.py::test_imported_root_gap_and_inferred`, `test_validate.py::test_imported_root_and_gap_allowed`, identity vectors | covered |
| 10 | Parent missing/self/duplicate/cross-stream/cross-ledger | `test_parents.py`, `test_validate.py::test_self_parent_rejected`, `test_digest.py::test_duplicate_parents_rejected` | covered |
| 11 | Native `lineage_gap=true` rejection | `test_validate.py::test_native_lineage_gap_rejected` | covered |
| 12 | Limits | depth/int/max_bytes vectors; `test_too_many_parents`; `test_operation_length_limit` | covered |
| 13 | Acceptance replay determinism | `test_replay.py` acceptance tests | covered |
| 14 | Causal replay, tips, children | `test_replay.py`, `test_query.py` | covered |
| 15 | Subject mismatch | `test_append.py::test_subject_mismatch` | covered |
| 16 | Mutation absence + immutability | `test_public_api_surface.py`, `test_query.py::test_immutability_*`, `test_replay_determinism_and_immutability` | covered |
| 17 | Concurrent same-id append | `tests/concurrency/test_memory_concurrent_append.py`, `test_sqlite_concurrent_append.py` | covered |
| 18 | Crash atomicity | `tests/durable/test_sqlite_atomicity.py` | covered |
| 19 | Root `CONTRACT.md` authority | `tests/unit/test_contract_authority.py` | covered |
| 20 | Public façade API | `test_public_api_surface.py`, `test_contract_authority.py` | covered |
| 21 | Creation conflicts | `tests/adapter/test_create.py` | covered |
| 22 | Unsupported replay mode | `tests/adapter/test_replay.py::test_unknown_mode_rejected` | covered |
| 23 | Missing ancestors target | `tests/adapter/test_replay.py::test_empty_stream_replay` | covered |
| 24 | Public version `0.1.0` | `tests/unit/test_contract_authority.py` | covered |
| 25 | Internal modules non-contractual | `tests/unit/test_contract_authority.py`, root `CONTRACT.md` Authority | covered |

## Clarified / implementation requirements

| Requirement | Covering tests | Status |
| --- | --- | --- |
| Compound `(ledger_id, stream_id)` isolation | `test_compound_address.py`, create same stream_id two ledgers | covered |
| Unknown-field rejection | `test_validate.py::test_unknown_field` | covered |
| Impossible timestamps | `test_bad_timestamp_calendar` | covered |
| Canonical parent sorting | `test_digest.py::test_event_id_parent_order_independent` | covered |
| Numeric sequence ordering | `test_replay.py::test_acceptance_numeric_order_not_lexicographic` | covered |
| Ancestor replay | `test_replay.py` ancestors tests | covered |
| SQLite restart persistence | `tests/durable/test_sqlite_persistence.py` | covered |
| Corruption fail-closed | `tests/durable/test_sqlite_schema.py` | covered |
| Clean package import | exercised by `python -m state_ledger.qualify` install phase | covered by gate |
| Historical pointer path | `tests/unit/test_contract_authority.py` | covered |
