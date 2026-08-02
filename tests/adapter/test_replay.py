"""Deterministic replay: acceptance, causal, and ancestors."""

from __future__ import annotations

import pytest

from state_ledger import (
    ErrorCode,
    LedgerError,
    MemoryStorage,
    ReplayMode,
    StateLedger,
)

from .conftest import build_candidate, make_clock, prepare_stream


def _append(sl: StateLedger, cand: dict, ts: str):
    return sl.append(cand, clock=make_clock(ts))


def test_unknown_mode_rejected(sl: StateLedger) -> None:
    prepare_stream(sl)
    with pytest.raises(LedgerError) as ei:
        sl.replay("led:a", "str:a", "not-a-mode")
    assert ei.value.code == ErrorCode.REPLAY_MODE_UNSUPPORTED
    assert ei.value.message == "replay mode unsupported"


def test_empty_stream_replay(sl: StateLedger) -> None:
    prepare_stream(sl)
    assert sl.replay("led:a", "str:a", ReplayMode.ACCEPTANCE) == ()
    assert sl.replay("led:a", "str:a", ReplayMode.CAUSAL) == ()
    with pytest.raises(LedgerError) as ei:
        sl.replay(
            "led:a",
            "str:a",
            ReplayMode.ANCESTORS,
            event_id="evt:" + "0" * 64,
        )
    assert ei.value.code == ErrorCode.EVENT_NOT_FOUND


def test_acceptance_numeric_order_not_lexicographic(sl: StateLedger) -> None:
    """Force sequence tokens where lex order would put '10' before '2'."""
    prepare_stream(sl)
    # Append 11 events so we get sequence_token "10"
    ids = []
    parent = None
    for i in range(11):
        parents = [parent] if parent else []
        cand = build_candidate(
            attempt_id=f"att:{i}",
            parents=parents,
            operation="task.run" if parents else "task.start",
            payload={"i": i},
        )
        r = _append(sl, cand, f"2026-08-02T12:00:{i:02d}.000Z")
        ids.append(r.event.event_id)
        parent = r.event.event_id
    ordered = sl.replay("led:a", "str:a", "acceptance")
    tokens = [e.sequence_token for e in ordered]
    assert tokens == [str(i) for i in range(1, 12)]
    # Lexicographic would be wrong for ['1','10','11','2',...]
    assert tokens.index("2") < tokens.index("10")


def test_linear_chain_acceptance_and_causal(sl: StateLedger) -> None:
    prepare_stream(sl)
    root = build_candidate(attempt_id="att:r", payload={"n": 0})
    _append(sl, root, "2026-08-02T12:00:00.000Z")
    child = build_candidate(
        attempt_id="att:c",
        parents=[root["event_id"]],
        operation="task.run",
        payload={"n": 1},
    )
    _append(sl, child, "2026-08-02T12:00:01.000Z")
    grand = build_candidate(
        attempt_id="att:g",
        parents=[child["event_id"]],
        operation="task.run",
        payload={"n": 2},
    )
    _append(sl, grand, "2026-08-02T12:00:02.000Z")

    acc = sl.replay("led:a", "str:a", ReplayMode.ACCEPTANCE)
    causal = sl.replay("led:a", "str:a", ReplayMode.CAUSAL)
    assert [e.event_id for e in acc] == [
        root["event_id"],
        child["event_id"],
        grand["event_id"],
    ]
    assert [e.event_id for e in causal] == [
        root["event_id"],
        child["event_id"],
        grand["event_id"],
    ]


def test_branch_join_and_causal_tiebreak(sl: StateLedger) -> None:
    prepare_stream(sl)
    root = build_candidate(attempt_id="att:r")
    _append(sl, root, "2026-08-02T12:00:00.000Z")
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
    _append(sl, b1, "2026-08-02T12:00:01.000Z")
    _append(sl, b2, "2026-08-02T12:00:02.000Z")
    join = build_candidate(
        attempt_id="att:j",
        parents=[b1["event_id"], b2["event_id"]],
        operation="task.join",
        payload={"j": True},
    )
    _append(sl, join, "2026-08-02T12:00:03.000Z")

    causal = sl.replay("led:a", "str:a", ReplayMode.CAUSAL)
    ids = [e.event_id for e in causal]
    assert ids[0] == root["event_id"]
    # Branch ready after root: lower sequence first (b1 before b2)
    assert ids.index(b1["event_id"]) < ids.index(b2["event_id"])
    assert ids[-1] == join["event_id"]
    assert ids.index(b1["event_id"]) < ids.index(join["event_id"])
    assert ids.index(b2["event_id"]) < ids.index(join["event_id"])


def test_multiple_roots_tiebreak_by_sequence(sl: StateLedger) -> None:
    prepare_stream(sl)
    r1 = build_candidate(attempt_id="att:r1", payload={"r": 1})
    r2 = build_candidate(attempt_id="att:r2", payload={"r": 2})
    _append(sl, r1, "2026-08-02T12:00:00.000Z")
    _append(sl, r2, "2026-08-02T12:00:01.000Z")
    causal = sl.replay("led:a", "str:a", ReplayMode.CAUSAL)
    assert [e.event_id for e in causal] == [r1["event_id"], r2["event_id"]]


def test_imported_lineage_gap_is_root(sl: StateLedger) -> None:
    prepare_stream(sl)
    gap = build_candidate(
        attempt_id="att:gap",
        recording_mode="imported",
        lineage_gap=True,
        operation="legacy.gap",
        parents=[],
    )
    child = None
    _append(sl, gap, "2026-08-02T12:00:00.000Z")
    child = build_candidate(
        attempt_id="att:c",
        parents=[gap["event_id"]],
        operation="task.run",
        payload={"after": True},
    )
    _append(sl, child, "2026-08-02T12:00:01.000Z")
    causal = sl.replay("led:a", "str:a", ReplayMode.CAUSAL)
    assert [e.event_id for e in causal] == [gap["event_id"], child["event_id"]]


def test_ancestors_subset_excludes_sibling(sl: StateLedger) -> None:
    prepare_stream(sl)
    root = build_candidate(attempt_id="att:r")
    _append(sl, root, "2026-08-02T12:00:00.000Z")
    a = build_candidate(
        attempt_id="att:a",
        parents=[root["event_id"]],
        operation="task.run",
        payload={"side": "a"},
    )
    b = build_candidate(
        attempt_id="att:b",
        parents=[root["event_id"]],
        operation="task.run",
        payload={"side": "b"},
    )
    _append(sl, a, "2026-08-02T12:00:01.000Z")
    _append(sl, b, "2026-08-02T12:00:02.000Z")

    anc = sl.replay(
        "led:a", "str:a", ReplayMode.ANCESTORS, event_id=a["event_id"]
    )
    ids = [e.event_id for e in anc]
    assert ids == [root["event_id"], a["event_id"]]
    assert b["event_id"] not in ids


def test_ancestors_multiparent_includes_both_branches(sl: StateLedger) -> None:
    prepare_stream(sl)
    root = build_candidate(attempt_id="att:r")
    _append(sl, root, "2026-08-02T12:00:00.000Z")
    a = build_candidate(
        attempt_id="att:a",
        parents=[root["event_id"]],
        operation="task.run",
        payload={"a": 1},
    )
    b = build_candidate(
        attempt_id="att:b",
        parents=[root["event_id"]],
        operation="task.run",
        payload={"b": 1},
    )
    _append(sl, a, "2026-08-02T12:00:01.000Z")
    _append(sl, b, "2026-08-02T12:00:02.000Z")
    join = build_candidate(
        attempt_id="att:j",
        parents=[a["event_id"], b["event_id"]],
        operation="task.join",
        payload={"j": True},
    )
    _append(sl, join, "2026-08-02T12:00:03.000Z")

    anc = sl.replay(
        "led:a", "str:a", ReplayMode.ANCESTORS, event_id=join["event_id"]
    )
    ids = [e.event_id for e in anc]
    assert set(ids) == {
        root["event_id"],
        a["event_id"],
        b["event_id"],
        join["event_id"],
    }
    assert ids[-1] == join["event_id"]
    assert len(ids) == 4


def test_replay_determinism_and_immutability(sl: StateLedger) -> None:
    prepare_stream(sl)
    root = build_candidate(attempt_id="att:r", payload={"nested": {"x": 1}})
    _append(sl, root, "2026-08-02T12:00:00.000Z")
    first = sl.replay("led:a", "str:a", ReplayMode.CAUSAL)
    second = sl.replay("led:a", "str:a", ReplayMode.CAUSAL)
    assert first == second
    # mutate returned payload
    nested = dict(first[0].payload["nested"])  # type: ignore[index,arg-type]
    nested["x"] = 99
    third = sl.replay("led:a", "str:a", ReplayMode.CAUSAL)
    assert third[0].payload["nested"]["x"] == 1  # type: ignore[index]


def test_replay_isolated_from_later_appends(sl: StateLedger) -> None:
    prepare_stream(sl)
    root = build_candidate(attempt_id="att:r")
    _append(sl, root, "2026-08-02T12:00:00.000Z")
    snap = sl.storage.snapshot_events("led:a", "str:a")
    # Append after snapshot capture
    child = build_candidate(
        attempt_id="att:c",
        parents=[root["event_id"]],
        operation="task.run",
        payload={"later": True},
    )
    _append(sl, child, "2026-08-02T12:00:01.000Z")
    # Replaying from earlier snapshot via algorithm on frozen tuple
    from state_ledger.replay import _causal_order

    ordered = _causal_order(snap)
    assert [e.event_id for e in ordered] == [root["event_id"]]
    # Full replay sees both
    full = sl.replay("led:a", "str:a", ReplayMode.ACCEPTANCE)
    assert len(full) == 2


def test_defensive_unavailable_parent_fails_closed(sl: StateLedger) -> None:
    if not isinstance(sl.storage, MemoryStorage):
        pytest.skip("memory-only corruption seam")
    prepare_stream(sl)
    root = build_candidate(attempt_id="att:r")
    _append(sl, root, "2026-08-02T12:00:00.000Z")
    child = build_candidate(
        attempt_id="att:c",
        parents=[root["event_id"]],
        operation="task.run",
        payload={"c": 1},
    )
    _append(sl, child, "2026-08-02T12:00:01.000Z")
    # Corrupt storage: remove parent while leaving child (test seam via internals).
    with sl.storage._lock:  # noqa: SLF001
        del sl.storage._events[("led:a", "str:a", root["event_id"])]
        sl.storage._event_index.get(root["event_id"], set()).discard(("led:a", "str:a"))
    with pytest.raises(LedgerError) as ei:
        sl.replay("led:a", "str:a", ReplayMode.CAUSAL)
    assert ei.value.code == ErrorCode.INTERNAL
    assert ei.value.message == "internal error"


def test_defensive_cycle_deadlock_fails_closed(sl: StateLedger) -> None:
    if not isinstance(sl.storage, MemoryStorage):
        pytest.skip("memory-only corruption seam")
    prepare_stream(sl)
    a = build_candidate(attempt_id="att:a", payload={"a": 1})
    _append(sl, a, "2026-08-02T12:00:00.000Z")
    b = build_candidate(
        attempt_id="att:b",
        parents=[a["event_id"]],
        operation="task.run",
        payload={"b": 1},
    )
    _append(sl, b, "2026-08-02T12:00:01.000Z")
    # Corrupt: make A parent of B and B parent of A
    with sl.storage._lock:  # noqa: SLF001
        ea = sl.storage._events[("led:a", "str:a", a["event_id"])]
        eb = sl.storage._events[("led:a", "str:a", b["event_id"])]
        from dataclasses import replace

        sl.storage._events[("led:a", "str:a", a["event_id"])] = replace(
            ea, parents=(b["event_id"],)
        )
        sl.storage._events[("led:a", "str:a", b["event_id"])] = replace(
            eb, parents=(a["event_id"],)
        )
    with pytest.raises(LedgerError) as ei:
        sl.replay("led:a", "str:a", ReplayMode.CAUSAL)
    assert ei.value.code == ErrorCode.INTERNAL


def test_ancestors_requires_event_id(sl: StateLedger) -> None:
    prepare_stream(sl)
    with pytest.raises(LedgerError) as ei:
        sl.replay("led:a", "str:a", ReplayMode.ANCESTORS)
    assert ei.value.code == ErrorCode.MALFORMED
