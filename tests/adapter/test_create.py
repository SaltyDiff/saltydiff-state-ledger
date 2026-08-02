"""Ledger and stream creation behavior."""

from __future__ import annotations

import pytest

from state_ledger import ENVELOPE_SCHEMA_V1, ErrorCode, LedgerError, StateLedger

from .conftest import make_clock


def test_create_ledger_and_identical_duplicate() -> None:
    sl = StateLedger()
    clock = make_clock("2026-08-02T10:00:00.000Z")
    a = sl.create_ledger("led:a", [ENVELOPE_SCHEMA_V1], clock=clock)
    b = sl.create_ledger("led:a", [ENVELOPE_SCHEMA_V1], clock=make_clock("2099-01-01T00:00:00.000Z"))
    assert a == b
    assert a.created_at == "2026-08-02T10:00:00.000Z"
    assert ENVELOPE_SCHEMA_V1 in a.schema_policy


def test_create_ledger_schema_conflict() -> None:
    sl = StateLedger()
    sl.create_ledger("led:a", [ENVELOPE_SCHEMA_V1], clock=make_clock("2026-08-02T10:00:00.000Z"))
    with pytest.raises(LedgerError) as ei:
        sl.create_ledger(
            "led:a",
            ["state-ledger-envelope-v9"],
            clock=make_clock("2026-08-02T10:00:00.000Z"),
        )
    assert ei.value.code == ErrorCode.CREATION_CONFLICT
    assert ei.value.message == "creation conflict"


def test_create_stream_duplicate_and_subject_conflict() -> None:
    sl = StateLedger()
    sl.create_ledger("led:a", [ENVELOPE_SCHEMA_V1], clock=make_clock("2026-08-02T10:00:00.000Z"))
    s1 = sl.create_stream(
        "led:a", "str:a", "sub:a", clock=make_clock("2026-08-02T10:00:01.000Z")
    )
    s2 = sl.create_stream(
        "led:a", "str:a", "sub:a", clock=make_clock("2099-01-01T00:00:00.000Z")
    )
    assert s1 == s2
    with pytest.raises(LedgerError) as ei:
        sl.create_stream(
            "led:a", "str:a", "sub:other", clock=make_clock("2026-08-02T10:00:02.000Z")
        )
    assert ei.value.code == ErrorCode.CREATION_CONFLICT


def test_same_stream_id_two_ledgers() -> None:
    sl = StateLedger()
    clock = make_clock("2026-08-02T10:00:00.000Z")
    sl.create_ledger("led:a", [ENVELOPE_SCHEMA_V1], clock=clock)
    sl.create_ledger("led:b", [ENVELOPE_SCHEMA_V1], clock=clock)
    sa = sl.create_stream("led:a", "str:same", "sub:a", clock=clock)
    sb = sl.create_stream("led:b", "str:same", "sub:b", clock=clock)
    assert sa.stream_id == sb.stream_id == "str:same"
    assert sa.ledger_id != sb.ledger_id


def test_stream_requires_ledger() -> None:
    sl = StateLedger()
    with pytest.raises(LedgerError) as ei:
        sl.create_stream("led:missing", "str:a", "sub:a", clock=make_clock("2026-08-02T10:00:00.000Z"))
    assert ei.value.code == ErrorCode.LEDGER_NOT_FOUND
