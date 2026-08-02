"""Append behavior against MemoryStorage."""

from __future__ import annotations

import pytest

from state_ledger import (
    ENVELOPE_SCHEMA_V1,
    ErrorCode,
    LedgerError,
    StateLedger,
    compute_acceptance_digest,
)

from .conftest import build_candidate, make_clock, prepare_stream


def test_native_root_child_branch_join() -> None:
    sl = StateLedger()
    prepare_stream(sl)
    clock = make_clock("2026-08-02T12:00:00.000Z")

    root = build_candidate(attempt_id="att:root", payload={"n": 0})
    r = sl.append(root, clock=clock)
    assert r.status == "accepted"
    assert r.event.sequence_token == "1"

    child = build_candidate(
        attempt_id="att:child",
        parents=[root["event_id"]],
        payload={"n": 1},
        operation="task.run",
    )
    c = sl.append(child, clock=make_clock("2026-08-02T12:00:01.000Z"))
    assert c.status == "accepted"
    assert c.event.sequence_token == "2"

    b1 = build_candidate(
        attempt_id="att:b1",
        parents=[child["event_id"]],
        payload={"branch": 1},
        operation="task.run",
    )
    b2 = build_candidate(
        attempt_id="att:b2",
        parents=[child["event_id"]],
        payload={"branch": 2},
        operation="task.run",
    )
    sl.append(b1, clock=make_clock("2026-08-02T12:00:02.000Z"))
    sl.append(b2, clock=make_clock("2026-08-02T12:00:03.000Z"))
    join = build_candidate(
        attempt_id="att:join",
        parents=[b1["event_id"], b2["event_id"]],
        payload={"joined": True},
        operation="task.join",
    )
    j = sl.append(join, clock=make_clock("2026-08-02T12:00:04.000Z"))
    assert j.status == "accepted"
    assert set(sl.tips("led:a", "str:a")) == {join["event_id"]}


def test_imported_root_gap_and_inferred() -> None:
    sl = StateLedger()
    prepare_stream(sl, stream_id="str:imp")
    root = build_candidate(
        stream_id="str:imp",
        attempt_id="att:imp-root",
        recording_mode="imported",
        lineage_gap=False,
        operation="legacy.root",
    )
    gap = build_candidate(
        stream_id="str:imp",
        attempt_id="att:imp-gap",
        recording_mode="imported",
        lineage_gap=True,
        operation="legacy.gap",
    )
    inferred = build_candidate(
        stream_id="str:imp",
        attempt_id="att:inf",
        classification="inferred",
        recording_mode="native",
        operation="guess.step",
        parents=[root["event_id"]],
    )
    assert sl.append(root, clock=make_clock("2026-08-02T12:00:00.000Z")).status == "accepted"
    assert sl.append(gap, clock=make_clock("2026-08-02T12:00:01.000Z")).status == "accepted"
    assert sl.append(inferred, clock=make_clock("2026-08-02T12:00:02.000Z")).status == "accepted"


def test_schema_disallowed_by_ledger() -> None:
    sl = StateLedger()
    sl.create_ledger(
        "led:a",
        ["state-ledger-envelope-v9"],
        clock=make_clock("2026-08-02T10:00:00.000Z"),
    )
    sl.create_stream(
        "led:a", "str:a", "sub:a", clock=make_clock("2026-08-02T10:00:01.000Z")
    )
    cand = build_candidate()
    with pytest.raises(LedgerError) as ei:
        sl.append(cand, clock=make_clock("2026-08-02T12:00:00.000Z"))
    assert ei.value.code == ErrorCode.SCHEMA_UNSUPPORTED


def test_subject_mismatch() -> None:
    sl = StateLedger()
    prepare_stream(sl, subject_id="sub:a")
    cand = build_candidate(subject_id="sub:other")
    with pytest.raises(LedgerError) as ei:
        sl.append(cand, clock=make_clock("2026-08-02T12:00:00.000Z"))
    assert ei.value.code == ErrorCode.SUBJECT_MISMATCH


def test_acceptance_digest_matches_clock_and_sequence() -> None:
    sl = StateLedger()
    prepare_stream(sl)
    cand = build_candidate()
    accepted_at = "2026-08-02T15:30:00.123Z"
    result = sl.append(cand, clock=make_clock(accepted_at))
    assert result.event.sequence_token == "1"
    assert result.event.accepted_at == accepted_at
    assert result.event.acceptance_digest == compute_acceptance_digest(
        accepted_at, cand["event_digest"], "1"
    )
