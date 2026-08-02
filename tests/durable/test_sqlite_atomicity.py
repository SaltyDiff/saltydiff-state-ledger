"""Crash/rollback atomicity via SqliteStorage fault-injection seam."""

from __future__ import annotations

from pathlib import Path

import pytest

from state_ledger import ErrorCode, LedgerError, SqliteStorage, StateLedger
from tests.adapter.conftest import build_candidate, make_clock, prepare_stream


@pytest.mark.parametrize("fault", ["seq_inc", "event_insert", "parent_insert"])
def test_injected_fault_rolls_back(tmp_path: Path, fault: str) -> None:
    path = tmp_path / f"{fault}.sqlite"
    store = SqliteStorage(path)
    try:
        sl = StateLedger(store)
        prepare_stream(sl)
        # parent_insert needs a parent edge — use a child append
        root = build_candidate(attempt_id="att:r")
        sl.append(root, clock=make_clock("2026-08-02T12:00:00.000Z"))

        if fault == "parent_insert":
            cand = build_candidate(
                attempt_id="att:c",
                parents=[root["event_id"]],
                operation="task.run",
                payload={"c": 1},
            )
        else:
            # root already exists; use a new root for seq_inc/event_insert
            cand = build_candidate(attempt_id="att:x", payload={"x": 1})

        store._fault_after = fault  # noqa: SLF001 — test-only seam
        with pytest.raises(LedgerError) as ei:
            sl.append(cand, clock=make_clock("2026-08-02T12:00:01.000Z"))
        assert ei.value.code == ErrorCode.INTERNAL

        assert sl.get_event("led:a", "str:a", cand["event_id"]) is None
        assert sl.list_children("led:a", "str:a", root["event_id"]) == ()
        # sequence not consumed: next accept still gets expected token
        ok = sl.append(cand, clock=make_clock("2026-08-02T12:00:02.000Z"))
        assert ok.status == "accepted"
        assert ok.event.sequence_token == "2"
    finally:
        store.close()
