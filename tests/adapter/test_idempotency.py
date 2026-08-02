"""Idempotency, conflict, and sequence consumption."""

from __future__ import annotations

import pytest

from state_ledger import ErrorCode, LedgerError, StateLedger, compute_event_digest

from .conftest import build_candidate, make_clock, prepare_stream


def test_duplicate_returns_original_acceptance_fields() -> None:
    sl = StateLedger()
    prepare_stream(sl)
    cand = build_candidate()
    first = sl.append(cand, clock=make_clock("2026-08-02T12:00:00.000Z"))
    second = sl.append(cand, clock=make_clock("2099-01-01T00:00:00.000Z"))
    assert first.status == "accepted"
    assert second.status == "duplicate"
    assert second.event.sequence_token == first.event.sequence_token == "1"
    assert second.event.accepted_at == first.event.accepted_at
    assert second.event.acceptance_digest == first.event.acceptance_digest


def test_duplicate_does_not_consume_sequence() -> None:
    sl = StateLedger()
    prepare_stream(sl)
    a = build_candidate(attempt_id="att:a", payload={"i": 1})
    sl.append(a, clock=make_clock("2026-08-02T12:00:00.000Z"))
    sl.append(a, clock=make_clock("2026-08-02T12:00:00.000Z"))
    b = build_candidate(attempt_id="att:b", payload={"i": 2})
    r = sl.append(b, clock=make_clock("2026-08-02T12:00:01.000Z"))
    assert r.event.sequence_token == "2"


def test_identity_conflict_on_metadata_change() -> None:
    sl = StateLedger()
    prepare_stream(sl)
    base = build_candidate(metadata={"k": 1})
    sl.append(base, clock=make_clock("2026-08-02T12:00:00.000Z"))
    conflict = dict(base)
    conflict["metadata"] = {"k": 2}
    conflict["event_digest"] = compute_event_digest(
        actor_id=conflict["actor_id"],
        attempt_id=conflict["attempt_id"],
        classification=conflict["classification"],
        correlation=conflict["correlation"],
        event_id=conflict["event_id"],
        ledger_id=conflict["ledger_id"],
        lineage_gap=conflict["lineage_gap"],
        metadata=conflict["metadata"],
        occurred_at=conflict["occurred_at"],
        operation=conflict["operation"],
        parents=conflict["parents"],
        payload=conflict["payload"],
        payload_digest=conflict["payload_digest"],
        recording_mode=conflict["recording_mode"],
        stream_id=conflict["stream_id"],
        subject_id=conflict["subject_id"],
    )
    with pytest.raises(LedgerError) as ei:
        sl.append(conflict, clock=make_clock("2026-08-02T12:00:01.000Z"))
    assert ei.value.code == ErrorCode.IDENTITY_CONFLICT
    assert ei.value.message == "event identity conflict"
    # failure does not consume sequence
    other = build_candidate(attempt_id="att:other", payload={"z": 1})
    r = sl.append(other, clock=make_clock("2026-08-02T12:00:02.000Z"))
    assert r.event.sequence_token == "2"


def test_distinct_event_id_same_payload_accepted() -> None:
    sl = StateLedger()
    prepare_stream(sl)
    payload = {"same": True}
    a = build_candidate(attempt_id="att:1", payload=payload)
    b = build_candidate(attempt_id="att:2", payload=payload)
    assert a["event_id"] != b["event_id"]
    assert sl.append(a, clock=make_clock("2026-08-02T12:00:00.000Z")).status == "accepted"
    assert sl.append(b, clock=make_clock("2026-08-02T12:00:01.000Z")).status == "accepted"
