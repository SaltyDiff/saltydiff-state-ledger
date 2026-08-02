"""Storage protocol and clock boundary for State Ledger adapters."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable, Mapping, Protocol, Sequence

from state_ledger.canonical import assert_timestamp
from state_ledger.types import (
    AcceptedEvent,
    AppendResult,
    CandidateEvent,
    Identifier,
    Ledger,
    Stream,
)

Clock = Callable[[], str]

# Re-export adapters for convenience (imported lazily by consumers via package root).
__all__ = ["Clock", "Storage", "default_utc_clock"]


def default_utc_clock() -> str:
    """Return current UTC time as ``YYYY-MM-DDTHH:MM:SS.mmmZ``."""
    now = datetime.now(timezone.utc)
    millis = now.microsecond // 1000
    # Truncate to millisecond precision (do not round up into next second here).
    text = (
        f"{now.year:04d}-{now.month:02d}-{now.day:02d}"
        f"T{now.hour:02d}:{now.minute:02d}:{now.second:02d}.{millis:03d}Z"
    )
    return assert_timestamp(text)


class Storage(Protocol):
    """Minimal durable/in-memory adapter surface for append and query.

    Business shape/digest validation stays in ``append.py``. Adapters own the
    atomic critical section for existence checks, parent re-check, sequence
    allocation, acceptance fields, and insertion.
    """

    def create_ledger(
        self,
        ledger_id: Identifier,
        schema_policy: Sequence[str] | frozenset[str],
        *,
        clock: Clock | None = None,
    ) -> Ledger: ...

    def get_ledger(self, ledger_id: Identifier) -> Ledger | None: ...

    def create_stream(
        self,
        ledger_id: Identifier,
        stream_id: Identifier,
        subject_id: Identifier,
        *,
        clock: Clock | None = None,
    ) -> Stream: ...

    def get_stream(
        self, ledger_id: Identifier, stream_id: Identifier
    ) -> Stream | None: ...

    def append_candidate(
        self,
        candidate: CandidateEvent,
        *,
        clock: Clock | None = None,
    ) -> AppendResult: ...

    def get_event(
        self,
        ledger_id: Identifier,
        stream_id: Identifier,
        event_id: Identifier,
    ) -> AcceptedEvent | None: ...

    def list_children(
        self,
        ledger_id: Identifier,
        stream_id: Identifier,
        event_id: Identifier,
    ) -> tuple[Identifier, ...]: ...

    def tips(
        self, ledger_id: Identifier, stream_id: Identifier
    ) -> tuple[Identifier, ...]: ...

    def snapshot_events(
        self, ledger_id: Identifier, stream_id: Identifier
    ) -> tuple[AcceptedEvent, ...]:
        """Return a safe immutable snapshot of all accepted events in a stream.

        Ordering is ascending numeric ``sequence_token`` (acceptance order).
        """
        ...
