"""Restart persistence across SqliteStorage reopen."""

from __future__ import annotations

from pathlib import Path

from state_ledger import ENVELOPE_SCHEMA_V1, ReplayMode, SqliteStorage, StateLedger
from tests.adapter.conftest import build_candidate, make_clock, prepare_stream


def test_restart_preserves_graph_and_replay(tmp_path: Path) -> None:
    path = tmp_path / "persist.sqlite"
    store = SqliteStorage(path)
    try:
        sl = StateLedger(store)
        prepare_stream(sl)
        root = build_candidate(attempt_id="att:r")
        sl.append(root, clock=make_clock("2026-08-02T12:00:00.000Z"))
        b1 = build_candidate(
            attempt_id="att:b1",
            parents=[root["event_id"]],
            operation="task.run",
            payload={"b": 1},
        )
        b2 = build_candidate(
            attempt_id="att:b2",
            parents=[root["event_id"]],
            operation="task.run",
            payload={"b": 2},
        )
        sl.append(b1, clock=make_clock("2026-08-02T12:00:01.000Z"))
        sl.append(b2, clock=make_clock("2026-08-02T12:00:02.000Z"))
        join = build_candidate(
            attempt_id="att:j",
            parents=[b1["event_id"], b2["event_id"]],
            operation="task.join",
            payload={"j": True},
        )
        sl.append(join, clock=make_clock("2026-08-02T12:00:03.000Z"))
        gap = build_candidate(
            attempt_id="att:gap",
            recording_mode="imported",
            lineage_gap=True,
            operation="legacy.gap",
            parents=[],
            payload={"gap": True},
        )
        gap_res = sl.append(gap, clock=make_clock("2026-08-02T12:00:04.000Z"))
        assert gap_res.event.sequence_token == "5"
        tips_before = sl.tips("led:a", "str:a")
        causal_before = [e.event_id for e in sl.replay("led:a", "str:a", ReplayMode.CAUSAL)]
        anc_before = [
            e.event_id
            for e in sl.replay(
                "led:a", "str:a", ReplayMode.ANCESTORS, event_id=join["event_id"]
            )
        ]
    finally:
        store.close()

    store2 = SqliteStorage(path)
    try:
        sl2 = StateLedger(store2)
        assert sl2.get_event("led:a", "str:a", root["event_id"]) is not None
        assert sl2.list_children("led:a", "str:a", root["event_id"]) == tuple(
            sorted([b1["event_id"], b2["event_id"]])
        )
        assert sl2.tips("led:a", "str:a") == tips_before
        assert [e.event_id for e in sl2.replay("led:a", "str:a", "acceptance")][
            -1
        ] == gap["event_id"]
        assert [
            e.event_id for e in sl2.replay("led:a", "str:a", ReplayMode.CAUSAL)
        ] == causal_before
        assert [
            e.event_id
            for e in sl2.replay(
                "led:a", "str:a", ReplayMode.ANCESTORS, event_id=join["event_id"]
            )
        ] == anc_before

        # duplicate returns original acceptance fields
        dup = sl2.append(root, clock=make_clock("2099-01-01T00:00:00.000Z"))
        assert dup.status == "duplicate"
        assert dup.event.sequence_token == "1"
        assert dup.event.accepted_at == "2026-08-02T12:00:00.000Z"

        nxt = build_candidate(attempt_id="att:next", payload={"n": 9})
        r = sl2.append(nxt, clock=make_clock("2026-08-02T12:00:05.000Z"))
        assert r.event.sequence_token == "6"
    finally:
        store2.close()
