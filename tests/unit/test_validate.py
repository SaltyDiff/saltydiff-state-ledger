"""Unit tests for storage-independent candidate validation."""

from __future__ import annotations

import pytest

from state_ledger import (
    ENVELOPE_SCHEMA_V1,
    ErrorCode,
    LedgerError,
    compute_event_digest,
    compute_event_id,
    compute_payload_digest,
    validate_candidate,
    validate_candidate_shape,
)


def _valid_dict(**overrides: object) -> dict:
    payload = {"x": 1}
    pd = compute_payload_digest(payload)
    parents: list[str] = []
    eid = compute_event_id(
        attempt_id="att:1",
        classification="observed",
        ledger_id="led:x",
        lineage_gap=False,
        operation="task.start",
        parents=parents,
        payload_digest=pd,
        recording_mode="native",
        stream_id="str:x",
    )
    ed = compute_event_digest(
        actor_id="act:a",
        attempt_id="att:1",
        classification="observed",
        correlation=None,
        event_id=eid,
        ledger_id="led:x",
        lineage_gap=False,
        metadata={},
        occurred_at="2026-08-02T12:00:00.000Z",
        operation="task.start",
        parents=parents,
        payload=payload,
        payload_digest=pd,
        recording_mode="native",
        stream_id="str:x",
        subject_id="sub:x",
    )
    base = {
        "envelope_schema": ENVELOPE_SCHEMA_V1,
        "ledger_id": "led:x",
        "stream_id": "str:x",
        "event_id": eid,
        "event_digest": ed,
        "parents": parents,
        "classification": "observed",
        "recording_mode": "native",
        "lineage_gap": False,
        "operation": "task.start",
        "attempt_id": "att:1",
        "actor_id": "act:a",
        "subject_id": "sub:x",
        "occurred_at": "2026-08-02T12:00:00.000Z",
        "correlation": None,
        "payload": payload,
        "payload_digest": pd,
        "metadata": {},
    }
    base.update(overrides)
    return base


def test_validate_ok() -> None:
    v = validate_candidate(_valid_dict())
    assert v.candidate.envelope_schema == ENVELOPE_SCHEMA_V1


def test_unknown_field() -> None:
    d = _valid_dict()
    d["extra"] = 1
    with pytest.raises(LedgerError) as ei:
        validate_candidate_shape(d)
    assert ei.value.code == ErrorCode.MALFORMED
    assert ei.value.message == "malformed value"


def test_schema_unsupported() -> None:
    d = _valid_dict(envelope_schema="state-ledger-envelope-v0")
    with pytest.raises(LedgerError) as ei:
        validate_candidate_shape(d)
    assert ei.value.code == ErrorCode.SCHEMA_UNSUPPORTED
    assert ei.value.message == "unsupported envelope schema"


def test_native_lineage_gap_rejected() -> None:
    d = _valid_dict(lineage_gap=True)
    with pytest.raises(LedgerError) as ei:
        validate_candidate_shape(d)
    assert ei.value.code == ErrorCode.MALFORMED


def test_self_parent_rejected() -> None:
    d = _valid_dict()
    d["parents"] = [d["event_id"]]
    with pytest.raises(LedgerError) as ei:
        validate_candidate_shape(d)
    assert ei.value.code == ErrorCode.PARENT_INVALID
    assert ei.value.message == "parent reference invalid"


def test_too_many_parents() -> None:
    parents = [f"evt:p{i}" for i in range(17)]
    d = _valid_dict(parents=parents)
    with pytest.raises(LedgerError) as ei:
        validate_candidate_shape(d)
    assert ei.value.code == ErrorCode.LIMIT_EXCEEDED
    assert ei.value.message == "resource limit exceeded"


def test_bad_timestamp_calendar() -> None:
    d = _valid_dict(occurred_at="2026-02-30T00:00:00.000Z")
    with pytest.raises(LedgerError) as ei:
        validate_candidate_shape(d)
    assert ei.value.code == ErrorCode.MALFORMED


def test_digest_mismatch_stable_message() -> None:
    d = _valid_dict()
    d["payload_digest"] = "0" * 64
    with pytest.raises(LedgerError) as ei:
        validate_candidate(d)
    assert ei.value.code == ErrorCode.DIGEST_MISMATCH
    assert ei.value.message == "digest mismatch"


def test_identity_mismatch_stable_message() -> None:
    d = _valid_dict()
    d["event_id"] = "evt:" + "0" * 64
    with pytest.raises(LedgerError) as ei:
        validate_candidate(d)
    assert ei.value.code == ErrorCode.IDENTITY_MISMATCH
    assert ei.value.message == "event identity mismatch"


def test_imported_root_and_gap_allowed() -> None:
    payload: dict = {}
    pd = compute_payload_digest(payload)
    for gap in (False, True):
        eid = compute_event_id(
            attempt_id="att:i",
            classification="observed",
            ledger_id="led:x",
            lineage_gap=gap,
            operation="legacy.step",
            parents=[],
            payload_digest=pd,
            recording_mode="imported",
            stream_id="str:i",
        )
        ed = compute_event_digest(
            actor_id="act:a",
            attempt_id="att:i",
            classification="observed",
            correlation=None,
            event_id=eid,
            ledger_id="led:x",
            lineage_gap=gap,
            metadata={},
            occurred_at="2026-08-02T12:00:00.000Z",
            operation="legacy.step",
            parents=[],
            payload=payload,
            payload_digest=pd,
            recording_mode="imported",
            stream_id="str:i",
            subject_id="sub:x",
        )
        validate_candidate(
            {
                "envelope_schema": ENVELOPE_SCHEMA_V1,
                "ledger_id": "led:x",
                "stream_id": "str:i",
                "event_id": eid,
                "event_digest": ed,
                "parents": [],
                "classification": "observed",
                "recording_mode": "imported",
                "lineage_gap": gap,
                "operation": "legacy.step",
                "attempt_id": "att:i",
                "actor_id": "act:a",
                "subject_id": "sub:x",
                "occurred_at": "2026-08-02T12:00:00.000Z",
                "correlation": None,
                "payload": payload,
                "payload_digest": pd,
                "metadata": {},
            }
        )


def test_correlation_exact_keys() -> None:
    d = _valid_dict(correlation={"system": "s", "ref": "r", "extra": "x"})
    with pytest.raises(LedgerError) as ei:
        validate_candidate_shape(d)
    assert ei.value.code == ErrorCode.MALFORMED


def test_operation_length_limit() -> None:
    d = _valid_dict(operation="a" * 129)
    with pytest.raises(LedgerError) as ei:
        validate_candidate_shape(d)
    assert ei.value.code == ErrorCode.MALFORMED
    assert ei.value.message == "malformed value"
