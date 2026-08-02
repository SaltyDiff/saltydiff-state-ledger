"""Public façade for State Ledger operations."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from state_ledger import append as append_mod
from state_ledger import query as query_mod
from state_ledger import replay as replay_mod
from state_ledger.replay import ReplayMode
from state_ledger.storage import Clock, Storage
from state_ledger.storage.memory import MemoryStorage
from state_ledger.types import (
    AcceptedEvent,
    AppendResult,
    CandidateEvent,
    Identifier,
    Ledger,
    Stream,
)


class StateLedger:
    """Facade over a Storage adapter (defaults to MemoryStorage)."""

    def __init__(self, storage: Storage | None = None) -> None:
        self._storage: Storage = (
            storage if storage is not None else MemoryStorage()
        )

    @property
    def storage(self) -> Storage:
        return self._storage

    def create_ledger(
        self,
        ledger_id: Identifier,
        schema_policy: Sequence[str],
        *,
        clock: Clock | None = None,
    ) -> Ledger:
        return self._storage.create_ledger(
            ledger_id, schema_policy, clock=clock
        )

    def create_stream(
        self,
        ledger_id: Identifier,
        stream_id: Identifier,
        subject_id: Identifier,
        *,
        clock: Clock | None = None,
    ) -> Stream:
        return self._storage.create_stream(
            ledger_id, stream_id, subject_id, clock=clock
        )

    def append(
        self,
        candidate: Mapping[str, Any] | CandidateEvent,
        *,
        clock: Clock | None = None,
    ) -> AppendResult:
        return append_mod.append(self._storage, candidate, clock=clock)

    def get_event(
        self,
        ledger_id: Identifier,
        stream_id: Identifier,
        event_id: Identifier,
    ) -> AcceptedEvent | None:
        return query_mod.get_event(self._storage, ledger_id, stream_id, event_id)

    def list_children(
        self,
        ledger_id: Identifier,
        stream_id: Identifier,
        event_id: Identifier,
    ) -> tuple[Identifier, ...]:
        return query_mod.list_children(
            self._storage, ledger_id, stream_id, event_id
        )

    def tips(
        self, ledger_id: Identifier, stream_id: Identifier
    ) -> tuple[Identifier, ...]:
        return query_mod.tips(self._storage, ledger_id, stream_id)

    def replay(
        self,
        ledger_id: Identifier,
        stream_id: Identifier,
        mode: ReplayMode | str,
        *,
        event_id: Identifier | None = None,
    ) -> tuple[AcceptedEvent, ...]:
        return replay_mod.replay(
            self._storage,
            ledger_id,
            stream_id,
            mode,
            event_id=event_id,
        )
