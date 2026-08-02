"""GetEvent, ListChildren, Tips, and immutability."""

from __future__ import annotations

import pytest

from state_ledger import ErrorCode, LedgerError, StateLedger

from .conftest import build_candidate, make_clock, prepare_stream


def test_get_event_and_absent() -> None:
    sl = StateLedger()
    prepare_stream(sl)
    cand = build_candidate()
    sl.append(cand, clock=make_clock("2026-08-02T12:00:00.000Z"))
    got = sl.get_event("led:a", "str:a", cand["event_id"])
    assert got is not None
    assert got.event_id == cand["event_id"]
    assert sl.get_event("led:a", "str:a", "evt:" + "0" * 64) is None


def test_list_children_unknown_parent_empty() -> None:
    sl = StateLedger()
    prepare_stream(sl)
    assert sl.list_children("led:a", "str:a", "evt:" + "f" * 64) == ()


def test_tips_empty_root_branch_join() -> None:
    sl = StateLedger()
    prepare_stream(sl)
    assert sl.tips("led:a", "str:a") == ()

    root = build_candidate(attempt_id="att:root")
    sl.append(root, clock=make_clock("2026-08-02T12:00:00.000Z"))
    assert sl.tips("led:a", "str:a") == (root["event_id"],)

    c1 = build_candidate(
        attempt_id="att:c1", parents=[root["event_id"]], operation="task.run", payload={"a": 1}
    )
    c2 = build_candidate(
        attempt_id="att:c2", parents=[root["event_id"]], operation="task.run", payload={"a": 2}
    )
    sl.append(c1, clock=make_clock("2026-08-02T12:00:01.000Z"))
    sl.append(c2, clock=make_clock("2026-08-02T12:00:02.000Z"))
    assert set(sl.tips("led:a", "str:a")) == {c1["event_id"], c2["event_id"]}
    assert sl.tips("led:a", "str:a") == tuple(sorted([c1["event_id"], c2["event_id"]]))

    join = build_candidate(
        attempt_id="att:join",
        parents=[c1["event_id"], c2["event_id"]],
        operation="task.join",
        payload={"j": True},
    )
    sl.append(join, clock=make_clock("2026-08-02T12:00:03.000Z"))
    assert sl.tips("led:a", "str:a") == (join["event_id"],)


def test_immutability_of_nested_payload_and_metadata() -> None:
    sl = StateLedger()
    prepare_stream(sl)
    cand = build_candidate(
        payload={"nested": {"x": 1}, "arr": [1, 2]},
        metadata={"m": {"y": 2}},
        correlation={"system": "s", "ref": "r"},
    )
    sl.append(cand, clock=make_clock("2026-08-02T12:00:00.000Z"))
    got = sl.get_event("led:a", "str:a", cand["event_id"])
    assert got is not None
    # mutate returned structures
    payload = dict(got.payload)
    nested = dict(payload["nested"])  # type: ignore[index,arg-type]
    nested["x"] = 99
    payload["nested"] = nested
    arr = list(payload["arr"])  # type: ignore[arg-type]
    arr.append(3)
    meta = dict(got.metadata)
    meta_m = dict(meta["m"])  # type: ignore[index,arg-type]
    meta_m["y"] = 99
    if got.correlation is not None:
        corr = dict(got.correlation)
        corr["ref"] = "mutated"

    again = sl.get_event("led:a", "str:a", cand["event_id"])
    assert again is not None
    assert again.payload["nested"]["x"] == 1  # type: ignore[index]
    assert again.payload["arr"] == [1, 2]
    assert again.metadata["m"]["y"] == 2  # type: ignore[index]
    assert again.correlation == {"system": "s", "ref": "r"}
    assert again.parents == ()


def test_query_requires_stream() -> None:
    sl = StateLedger()
    sl.create_ledger("led:a", ["state-ledger-envelope-v1"], clock=make_clock("2026-08-02T10:00:00.000Z"))
    with pytest.raises(LedgerError) as ei:
        sl.tips("led:a", "str:missing")
    assert ei.value.code == ErrorCode.STREAM_NOT_FOUND
