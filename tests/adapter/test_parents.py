"""Parent lookup and cross-address behavior."""

from __future__ import annotations

import pytest

from state_ledger import ErrorCode, LedgerError, StateLedger

from .conftest import build_candidate, make_clock, prepare_stream


def test_missing_parent() -> None:
    sl = StateLedger()
    prepare_stream(sl)
    cand = build_candidate(
        attempt_id="att:child",
        parents=["evt:" + "a" * 64],
        operation="task.run",
    )
    with pytest.raises(LedgerError) as ei:
        sl.append(cand, clock=make_clock("2026-08-02T12:00:00.000Z"))
    assert ei.value.code == ErrorCode.PARENT_MISSING


def test_cross_stream_parent_invalid() -> None:
    sl = StateLedger()
    prepare_stream(sl, stream_id="str:a")
    prepare_stream(sl, stream_id="str:b", subject_id="sub:b")
    root = build_candidate(stream_id="str:a", attempt_id="att:root")
    sl.append(root, clock=make_clock("2026-08-02T12:00:00.000Z"))
    # Force a parent id that exists only in str:a into str:b candidate.
    # Shape validation allows any parent id syntax; adapter detects elsewhere.
    foreign = build_candidate(
        stream_id="str:b",
        subject_id="sub:b",
        attempt_id="att:x",
        parents=[root["event_id"]],
        operation="task.run",
    )
    with pytest.raises(LedgerError) as ei:
        sl.append(foreign, clock=make_clock("2026-08-02T12:00:01.000Z"))
    assert ei.value.code == ErrorCode.PARENT_INVALID


def test_cross_ledger_parent_invalid() -> None:
    sl = StateLedger()
    prepare_stream(sl, ledger_id="led:a", stream_id="str:a")
    prepare_stream(sl, ledger_id="led:b", stream_id="str:a", subject_id="sub:a")
    root = build_candidate(ledger_id="led:a", attempt_id="att:root")
    sl.append(root, clock=make_clock("2026-08-02T12:00:00.000Z"))
    foreign = build_candidate(
        ledger_id="led:b",
        attempt_id="att:x",
        parents=[root["event_id"]],
        operation="task.run",
    )
    with pytest.raises(LedgerError) as ei:
        sl.append(foreign, clock=make_clock("2026-08-02T12:00:01.000Z"))
    assert ei.value.code == ErrorCode.PARENT_INVALID


def test_parent_edges_preserved() -> None:
    sl = StateLedger()
    prepare_stream(sl)
    root = build_candidate(attempt_id="att:root")
    sl.append(root, clock=make_clock("2026-08-02T12:00:00.000Z"))
    child = build_candidate(
        attempt_id="att:child",
        parents=[root["event_id"]],
        operation="task.run",
    )
    sl.append(child, clock=make_clock("2026-08-02T12:00:01.000Z"))
    assert sl.list_children("led:a", "str:a", root["event_id"]) == (child["event_id"],)
