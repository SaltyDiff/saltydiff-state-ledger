"""Compound (ledger_id, stream_id) isolation."""

from __future__ import annotations

from state_ledger import StateLedger

from .conftest import build_candidate, make_clock, prepare_stream


def test_compound_address_isolation() -> None:
    sl = StateLedger()
    prepare_stream(sl, ledger_id="led:a", stream_id="str:same", subject_id="sub:a")
    prepare_stream(sl, ledger_id="led:b", stream_id="str:same", subject_id="sub:b")

    a = build_candidate(
        ledger_id="led:a",
        stream_id="str:same",
        subject_id="sub:a",
        attempt_id="att:a",
        payload={"side": "a"},
    )
    b = build_candidate(
        ledger_id="led:b",
        stream_id="str:same",
        subject_id="sub:b",
        attempt_id="att:b",
        payload={"side": "b"},
    )
    sl.append(a, clock=make_clock("2026-08-02T12:00:00.000Z"))
    sl.append(b, clock=make_clock("2026-08-02T12:00:00.000Z"))

    assert sl.get_event("led:a", "str:same", a["event_id"]) is not None
    assert sl.get_event("led:a", "str:same", b["event_id"]) is None
    assert sl.get_event("led:b", "str:same", b["event_id"]) is not None
    assert sl.get_event("led:b", "str:same", a["event_id"]) is None
    assert sl.tips("led:a", "str:same") == (a["event_id"],)
    assert sl.tips("led:b", "str:same") == (b["event_id"],)
