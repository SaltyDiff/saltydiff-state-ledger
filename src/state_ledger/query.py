"""Read-side query helpers over a Storage adapter."""

from __future__ import annotations

from state_ledger.storage import Storage
from state_ledger.types import AcceptedEvent, Identifier


def get_event(
    storage: Storage,
    ledger_id: Identifier,
    stream_id: Identifier,
    event_id: Identifier,
) -> AcceptedEvent | None:
    return storage.get_event(ledger_id, stream_id, event_id)


def list_children(
    storage: Storage,
    ledger_id: Identifier,
    stream_id: Identifier,
    event_id: Identifier,
) -> tuple[Identifier, ...]:
    return storage.list_children(ledger_id, stream_id, event_id)


def tips(
    storage: Storage,
    ledger_id: Identifier,
    stream_id: Identifier,
) -> tuple[Identifier, ...]:
    return storage.tips(ledger_id, stream_id)
