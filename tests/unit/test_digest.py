"""Unit tests for identity and digest computation."""

from __future__ import annotations

import pytest

from state_ledger import (
    ENVELOPE_SCHEMA_V1,
    ErrorCode,
    LedgerError,
    compute_acceptance_digest,
    compute_event_digest,
    compute_event_id,
    compute_payload_digest,
)


def test_payload_digest_deterministic() -> None:
    d1 = compute_payload_digest({"b": 1, "a": 2})
    d2 = compute_payload_digest({"a": 2, "b": 1})
    assert d1 == d2
    assert len(d1) == 64
    assert d1 == d1.lower()


def test_payload_must_be_object() -> None:
    with pytest.raises(LedgerError) as ei:
        compute_payload_digest([])  # type: ignore[arg-type]
    assert ei.value.code == ErrorCode.MALFORMED
    assert ei.value.message == "malformed value"


def test_event_id_parent_order_independent() -> None:
    kwargs = dict(
        attempt_id="att:1",
        classification="observed",
        envelope_schema=ENVELOPE_SCHEMA_V1,
        ledger_id="led:x",
        lineage_gap=False,
        operation="op.a",
        payload_digest=compute_payload_digest({}),
        recording_mode="native",
        stream_id="str:x",
    )
    a = ["evt:z_one", "evt:a_one"]
    b = list(reversed(a))
    assert compute_event_id(**kwargs, parents=a) == compute_event_id(**kwargs, parents=b)


def test_event_id_does_not_mutate_parents() -> None:
    parents = ["evt:z_one", "evt:a_one"]
    original = list(parents)
    compute_event_id(
        attempt_id="att:1",
        classification="observed",
        ledger_id="led:x",
        lineage_gap=False,
        operation="op.a",
        parents=parents,
        payload_digest=compute_payload_digest({}),
        recording_mode="native",
        stream_id="str:x",
    )
    assert parents == original


def test_duplicate_parents_rejected() -> None:
    with pytest.raises(LedgerError) as ei:
        compute_event_id(
            attempt_id="att:1",
            classification="observed",
            ledger_id="led:x",
            lineage_gap=False,
            operation="op.a",
            parents=["evt:a_one", "evt:a_one"],
            payload_digest=compute_payload_digest({}),
            recording_mode="native",
            stream_id="str:x",
        )
    assert ei.value.code == ErrorCode.PARENT_INVALID
    assert ei.value.message == "parent reference invalid"


def test_acceptance_digest_pure() -> None:
    ed = "a" * 64
    d = compute_acceptance_digest("2026-01-01T00:00:00.000Z", ed, "0")
    assert len(d) == 64
    assert d == compute_acceptance_digest("2026-01-01T00:00:00.000Z", ed, "0")


def test_acceptance_sequence_token_rejects_leading_zeros() -> None:
    with pytest.raises(LedgerError) as ei:
        compute_acceptance_digest("2026-01-01T00:00:00.000Z", "a" * 64, "01")
    assert ei.value.code == ErrorCode.MALFORMED
    assert ei.value.message == "malformed value"


def test_metadata_included_in_event_digest() -> None:
    common = dict(
        actor_id="act:a",
        attempt_id="att:1",
        classification="observed",
        correlation=None,
        event_id="evt:" + "1" * 64,
        ledger_id="led:x",
        lineage_gap=False,
        occurred_at="2026-01-01T00:00:00.000Z",
        operation="op.a",
        parents=[],
        payload={},
        payload_digest=compute_payload_digest({}),
        recording_mode="native",
        stream_id="str:x",
        subject_id="sub:x",
    )
    # event_id in material must be valid; use computed id
    eid = compute_event_id(
        attempt_id="att:1",
        classification="observed",
        ledger_id="led:x",
        lineage_gap=False,
        operation="op.a",
        parents=[],
        payload_digest=common["payload_digest"],
        recording_mode="native",
        stream_id="str:x",
    )
    common["event_id"] = eid
    d1 = compute_event_digest(**common, metadata={})
    d2 = compute_event_digest(**common, metadata={"k": 1})
    assert d1 != d2
