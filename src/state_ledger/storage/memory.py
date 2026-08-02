"""Thread-safe in-memory Storage adapter (no durability claims)."""

from __future__ import annotations

import copy
import threading
from typing import Any

from state_ledger.digest import compute_acceptance_digest
from state_ledger.errors import ErrorCode, LedgerError
from state_ledger.ids import assert_id
from state_ledger.storage import Clock, default_utc_clock
from state_ledger.types import (
    AcceptedEvent,
    AppendResult,
    CandidateEvent,
    Identifier,
    JSONValue,
    Ledger,
    Stream,
)


def _deep_copy_json(value: Any) -> Any:
    return copy.deepcopy(value)


def _freeze_correlation(
    correlation: dict[str, str] | None,
) -> dict[str, str] | None:
    if correlation is None:
        return None
    return {"system": correlation["system"], "ref": correlation["ref"]}


def _accepted_from_candidate(
    candidate: CandidateEvent,
    *,
    sequence_token: str,
    accepted_at: str,
    acceptance_digest: str,
) -> AcceptedEvent:
    return AcceptedEvent(
        envelope_schema=candidate.envelope_schema,
        ledger_id=candidate.ledger_id,
        stream_id=candidate.stream_id,
        event_id=candidate.event_id,
        event_digest=candidate.event_digest,
        parents=tuple(candidate.parents),
        classification=candidate.classification,
        recording_mode=candidate.recording_mode,
        lineage_gap=candidate.lineage_gap,
        operation=candidate.operation,
        attempt_id=candidate.attempt_id,
        actor_id=candidate.actor_id,
        subject_id=candidate.subject_id,
        occurred_at=candidate.occurred_at,
        correlation=_freeze_correlation(
            None if candidate.correlation is None else dict(candidate.correlation)
        ),
        payload=_deep_copy_json(dict(candidate.payload)),
        payload_digest=candidate.payload_digest,
        metadata=_deep_copy_json(dict(candidate.metadata)),
        sequence_token=sequence_token,
        accepted_at=accepted_at,
        acceptance_digest=acceptance_digest,
    )


def _safe_event(event: AcceptedEvent) -> AcceptedEvent:
    """Return a deep-copied AcceptedEvent so callers cannot mutate storage."""
    return AcceptedEvent(
        envelope_schema=event.envelope_schema,
        ledger_id=event.ledger_id,
        stream_id=event.stream_id,
        event_id=event.event_id,
        event_digest=event.event_digest,
        parents=tuple(event.parents),
        classification=event.classification,
        recording_mode=event.recording_mode,
        lineage_gap=event.lineage_gap,
        operation=event.operation,
        attempt_id=event.attempt_id,
        actor_id=event.actor_id,
        subject_id=event.subject_id,
        occurred_at=event.occurred_at,
        correlation=_freeze_correlation(
            None if event.correlation is None else dict(event.correlation)
        ),
        payload=_deep_copy_json(dict(event.payload)),
        payload_digest=event.payload_digest,
        metadata=_deep_copy_json(dict(event.metadata)),
        sequence_token=event.sequence_token,
        accepted_at=event.accepted_at,
        acceptance_digest=event.acceptance_digest,
    )


class MemoryStorage:
    """Process-local, thread-safe in-memory ledger store."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._ledgers: dict[str, Ledger] = {}
        # (ledger_id, stream_id) -> Stream
        self._streams: dict[tuple[str, str], Stream] = {}
        # (ledger_id, stream_id) -> next sequence int (first event uses 1)
        self._next_seq: dict[tuple[str, str], int] = {}
        # (ledger_id, stream_id, event_id) -> AcceptedEvent
        self._events: dict[tuple[str, str, str], AcceptedEvent] = {}
        # (ledger_id, stream_id, parent_id) -> set(child_id)
        self._children: dict[tuple[str, str, str], set[str]] = {}
        # event_id -> set[(ledger_id, stream_id)] for cross-address parent checks
        self._event_index: dict[str, set[tuple[str, str]]] = {}

    def create_ledger(
        self,
        ledger_id: Identifier,
        schema_policy: list[str] | tuple[str, ...] | frozenset[str],
        *,
        clock: Clock | None = None,
    ) -> Ledger:
        lid = assert_id(ledger_id)
        if not isinstance(schema_policy, (list, tuple, frozenset, set)):
            raise LedgerError(ErrorCode.MALFORMED, detail="schema_policy type")
        policy_list = list(schema_policy)
        if not policy_list:
            raise LedgerError(ErrorCode.MALFORMED, detail="schema_policy empty")
        for item in policy_list:
            if not isinstance(item, str) or not item:
                raise LedgerError(ErrorCode.MALFORMED, detail="schema_policy entry")
        policy = frozenset(policy_list)
        tick = clock or default_utc_clock
        with self._lock:
            existing = self._ledgers.get(lid)
            if existing is not None:
                if existing.schema_policy == policy:
                    return existing
                raise LedgerError(
                    ErrorCode.CREATION_CONFLICT,
                    detail="ledger schema_policy mismatch",
                )
            created = Ledger(
                ledger_id=lid,
                schema_policy=policy,
                created_at=tick(),
            )
            self._ledgers[lid] = created
            return created

    def get_ledger(self, ledger_id: Identifier) -> Ledger | None:
        lid = assert_id(ledger_id)
        with self._lock:
            return self._ledgers.get(lid)

    def create_stream(
        self,
        ledger_id: Identifier,
        stream_id: Identifier,
        subject_id: Identifier,
        *,
        clock: Clock | None = None,
    ) -> Stream:
        lid = assert_id(ledger_id)
        sid = assert_id(stream_id)
        sub = assert_id(subject_id)
        tick = clock or default_utc_clock
        with self._lock:
            if lid not in self._ledgers:
                raise LedgerError(ErrorCode.LEDGER_NOT_FOUND)
            key = (lid, sid)
            existing = self._streams.get(key)
            if existing is not None:
                if existing.subject_id == sub:
                    return existing
                raise LedgerError(
                    ErrorCode.CREATION_CONFLICT,
                    detail="stream subject_id mismatch",
                )
            created = Stream(
                ledger_id=lid,
                stream_id=sid,
                subject_id=sub,
                created_at=tick(),
            )
            self._streams[key] = created
            self._next_seq[key] = 1
            return created

    def get_stream(
        self, ledger_id: Identifier, stream_id: Identifier
    ) -> Stream | None:
        key = (assert_id(ledger_id), assert_id(stream_id))
        with self._lock:
            return self._streams.get(key)

    def _parent_status(
        self, ledger_id: str, stream_id: str, parent_id: str
    ) -> str:
        """Return 'ok', 'missing', or 'invalid' for a parent reference."""
        if (ledger_id, stream_id, parent_id) in self._events:
            return "ok"
        elsewhere = self._event_index.get(parent_id)
        if elsewhere:
            for loc in elsewhere:
                if loc != (ledger_id, stream_id):
                    return "invalid"
        return "missing"

    def append_candidate(
        self,
        candidate: CandidateEvent,
        *,
        clock: Clock | None = None,
    ) -> AppendResult:
        tick = clock or default_utc_clock
        with self._lock:
            ledger = self._ledgers.get(candidate.ledger_id)
            if ledger is None:
                raise LedgerError(ErrorCode.LEDGER_NOT_FOUND)
            if candidate.envelope_schema not in ledger.schema_policy:
                raise LedgerError(ErrorCode.SCHEMA_UNSUPPORTED)

            key = (candidate.ledger_id, candidate.stream_id)
            stream = self._streams.get(key)
            if stream is None:
                raise LedgerError(ErrorCode.STREAM_NOT_FOUND)
            if candidate.subject_id != stream.subject_id:
                raise LedgerError(ErrorCode.SUBJECT_MISMATCH)

            # Fail-closed parent re-check (shape already checked uniqueness/self).
            seen_parents: set[str] = set()
            for parent_id in candidate.parents:
                if parent_id == candidate.event_id:
                    raise LedgerError(ErrorCode.PARENT_INVALID, detail="self-parent")
                if parent_id in seen_parents:
                    raise LedgerError(ErrorCode.PARENT_INVALID, detail="duplicate parent")
                seen_parents.add(parent_id)
                status = self._parent_status(
                    candidate.ledger_id, candidate.stream_id, parent_id
                )
                if status == "missing":
                    raise LedgerError(ErrorCode.PARENT_MISSING)
                if status == "invalid":
                    raise LedgerError(ErrorCode.PARENT_INVALID)

            event_key = (
                candidate.ledger_id,
                candidate.stream_id,
                candidate.event_id,
            )
            existing = self._events.get(event_key)
            if existing is not None:
                if existing.event_digest == candidate.event_digest:
                    return AppendResult(status="duplicate", event=_safe_event(existing))
                raise LedgerError(ErrorCode.IDENTITY_CONFLICT)

            seq_int = self._next_seq[key]
            sequence_token = str(seq_int)
            accepted_at = tick()
            acceptance_digest = compute_acceptance_digest(
                accepted_at, candidate.event_digest, sequence_token
            )
            stored = _accepted_from_candidate(
                candidate,
                sequence_token=sequence_token,
                accepted_at=accepted_at,
                acceptance_digest=acceptance_digest,
            )
            self._events[event_key] = stored
            self._next_seq[key] = seq_int + 1
            self._event_index.setdefault(candidate.event_id, set()).add(key)
            for parent_id in candidate.parents:
                ckey = (candidate.ledger_id, candidate.stream_id, parent_id)
                self._children.setdefault(ckey, set()).add(candidate.event_id)
            return AppendResult(status="accepted", event=_safe_event(stored))

    def get_event(
        self,
        ledger_id: Identifier,
        stream_id: Identifier,
        event_id: Identifier,
    ) -> AcceptedEvent | None:
        lid = assert_id(ledger_id)
        sid = assert_id(stream_id)
        eid = assert_id(event_id)
        with self._lock:
            if lid not in self._ledgers:
                raise LedgerError(ErrorCode.LEDGER_NOT_FOUND)
            if (lid, sid) not in self._streams:
                raise LedgerError(ErrorCode.STREAM_NOT_FOUND)
            event = self._events.get((lid, sid, eid))
            if event is None:
                return None
            return _safe_event(event)

    def list_children(
        self,
        ledger_id: Identifier,
        stream_id: Identifier,
        event_id: Identifier,
    ) -> tuple[Identifier, ...]:
        lid = assert_id(ledger_id)
        sid = assert_id(stream_id)
        eid = assert_id(event_id)
        with self._lock:
            if lid not in self._ledgers:
                raise LedgerError(ErrorCode.LEDGER_NOT_FOUND)
            if (lid, sid) not in self._streams:
                raise LedgerError(ErrorCode.STREAM_NOT_FOUND)
            # Unknown parent event → empty children (stream exists).
            children = self._children.get((lid, sid, eid), set())
            return tuple(sorted(children))

    def tips(
        self, ledger_id: Identifier, stream_id: Identifier
    ) -> tuple[Identifier, ...]:
        lid = assert_id(ledger_id)
        sid = assert_id(stream_id)
        with self._lock:
            if lid not in self._ledgers:
                raise LedgerError(ErrorCode.LEDGER_NOT_FOUND)
            if (lid, sid) not in self._streams:
                raise LedgerError(ErrorCode.STREAM_NOT_FOUND)
            events = [
                eid
                for (l, s, eid) in self._events
                if l == lid and s == sid
            ]
            tips: list[str] = []
            for eid in events:
                if not self._children.get((lid, sid, eid)):
                    tips.append(eid)
            return tuple(sorted(tips))

    def snapshot_events(
        self, ledger_id: Identifier, stream_id: Identifier
    ) -> tuple[AcceptedEvent, ...]:
        """Capture all accepted events under one lock; return safe copies.

        Sorted by numeric ``sequence_token`` ascending (acceptance order).
        """
        lid = assert_id(ledger_id)
        sid = assert_id(stream_id)
        with self._lock:
            if lid not in self._ledgers:
                raise LedgerError(ErrorCode.LEDGER_NOT_FOUND)
            if (lid, sid) not in self._streams:
                raise LedgerError(ErrorCode.STREAM_NOT_FOUND)
            events = [
                event
                for (l, s, _eid), event in self._events.items()
                if l == lid and s == sid
            ]
            events.sort(key=lambda e: int(e.sequence_token))
            return tuple(_safe_event(e) for e in events)
