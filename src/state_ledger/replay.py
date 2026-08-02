"""Deterministic stream replay (acceptance / causal / ancestors).

Snapshot semantics
------------------
Replay captures one immutable stream snapshot via ``Storage.snapshot_events``
under the adapter lock, then runs algorithms off-lock. Events accepted after
the snapshot are not interleaved into the result.
"""

from __future__ import annotations

import heapq
from enum import StrEnum
from typing import Iterable

from state_ledger.errors import ErrorCode, LedgerError
from state_ledger.ids import assert_id
from state_ledger.storage import Storage
from state_ledger.types import AcceptedEvent, Identifier


class ReplayMode(StrEnum):
    ACCEPTANCE = "acceptance"
    CAUSAL = "causal"
    ANCESTORS = "ancestors"


def _by_sequence(events: Iterable[AcceptedEvent]) -> tuple[AcceptedEvent, ...]:
    return tuple(sorted(events, key=lambda e: int(e.sequence_token)))


def _validate_sequence_unique(events: tuple[AcceptedEvent, ...]) -> dict[str, AcceptedEvent]:
    by_id: dict[str, AcceptedEvent] = {}
    seen_seq: set[int] = set()
    for event in events:
        try:
            seq = int(event.sequence_token)
        except ValueError as exc:
            raise LedgerError(
                ErrorCode.INTERNAL,
                detail="non-integer sequence_token in snapshot",
            ) from exc
        if seq in seen_seq:
            raise LedgerError(
                ErrorCode.INTERNAL,
                detail="duplicate sequence_token in snapshot",
            )
        seen_seq.add(seq)
        if event.event_id in by_id:
            raise LedgerError(
                ErrorCode.INTERNAL,
                detail="duplicate event_id in snapshot",
            )
        by_id[event.event_id] = event
    return by_id


def _causal_order(events: tuple[AcceptedEvent, ...]) -> tuple[AcceptedEvent, ...]:
    """Kahn-style causal walk; ties broken by ascending numeric sequence_token."""
    by_id = _validate_sequence_unique(events)
    if not events:
        return ()

    children: dict[str, list[str]] = {eid: [] for eid in by_id}
    indegree: dict[str, int] = {eid: 0 for eid in by_id}

    for event in events:
        for parent_id in event.parents:
            if parent_id not in by_id:
                raise LedgerError(
                    ErrorCode.INTERNAL,
                    detail="accepted event references unavailable parent",
                )
            children[parent_id].append(event.event_id)
            indegree[event.event_id] += 1

    # Min-heap of (sequence_int, event_id)
    ready: list[tuple[int, str]] = []
    for eid, deg in indegree.items():
        if deg == 0:
            heapq.heappush(ready, (int(by_id[eid].sequence_token), eid))

    ordered: list[AcceptedEvent] = []
    while ready:
        _seq, eid = heapq.heappop(ready)
        ordered.append(by_id[eid])
        for child_id in children[eid]:
            indegree[child_id] -= 1
            if indegree[child_id] == 0:
                heapq.heappush(
                    ready, (int(by_id[child_id].sequence_token), child_id)
                )

    if len(ordered) != len(events):
        raise LedgerError(
            ErrorCode.INTERNAL,
            detail="causal replay deadlock or cycle in snapshot",
        )
    return tuple(ordered)


def _ancestor_ids(target_id: str, by_id: dict[str, AcceptedEvent]) -> set[str]:
    """All ancestors of target inclusive, via declared parents."""
    if target_id not in by_id:
        raise LedgerError(ErrorCode.EVENT_NOT_FOUND)
    seen: set[str] = set()
    stack = [target_id]
    while stack:
        eid = stack.pop()
        if eid in seen:
            continue
        seen.add(eid)
        event = by_id[eid]
        for parent_id in event.parents:
            if parent_id not in by_id:
                raise LedgerError(
                    ErrorCode.INTERNAL,
                    detail="ancestor walk hit unavailable parent",
                )
            if parent_id not in seen:
                stack.append(parent_id)
    return seen


def replay(
    storage: Storage,
    ledger_id: Identifier,
    stream_id: Identifier,
    mode: ReplayMode | str,
    *,
    event_id: Identifier | None = None,
) -> tuple[AcceptedEvent, ...]:
    """Replay accepted events for ``(ledger_id, stream_id)`` in the given mode."""
    if not isinstance(mode, ReplayMode):
        try:
            mode = ReplayMode(str(mode))
        except ValueError as exc:
            raise LedgerError(ErrorCode.REPLAY_MODE_UNSUPPORTED) from exc

    snapshot = storage.snapshot_events(ledger_id, stream_id)

    if mode is ReplayMode.ACCEPTANCE:
        # snapshot_events already returns acceptance order; re-sort defensively.
        return _by_sequence(snapshot)

    if mode is ReplayMode.CAUSAL:
        return _causal_order(snapshot)

    if mode is ReplayMode.ANCESTORS:
        if event_id is None:
            raise LedgerError(
                ErrorCode.MALFORMED,
                detail="ancestors replay requires event_id",
            )
        target = assert_id(event_id)
        by_id = _validate_sequence_unique(snapshot)
        subset_ids = _ancestor_ids(target, by_id)
        subset = tuple(by_id[eid] for eid in subset_ids)
        return _causal_order(subset)

    raise LedgerError(ErrorCode.REPLAY_MODE_UNSUPPORTED)
