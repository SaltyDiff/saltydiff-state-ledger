"""Shared helpers for adapter-contract tests (memory + SQLite)."""

from __future__ import annotations

from typing import Any, Callable, Iterator

import pytest

from state_ledger import (
    ENVELOPE_SCHEMA_V1,
    MemoryStorage,
    SqliteStorage,
    StateLedger,
    compute_event_digest,
    compute_event_id,
    compute_payload_digest,
)


@pytest.fixture(params=["memory", "sqlite"])
def sl(request: pytest.FixtureRequest, tmp_path) -> Iterator[StateLedger]:
    """Parametrized façade over MemoryStorage and SqliteStorage."""
    if request.param == "memory":
        yield StateLedger(MemoryStorage())
        return
    store = SqliteStorage(tmp_path / "adapter.db")
    try:
        yield StateLedger(store)
    finally:
        store.close()


def make_clock(fixed: str) -> Callable[[], str]:
    return lambda: fixed


def build_candidate(
    *,
    ledger_id: str = "led:a",
    stream_id: str = "str:a",
    subject_id: str = "sub:a",
    attempt_id: str = "att:1",
    operation: str = "task.start",
    classification: str = "observed",
    recording_mode: str = "native",
    lineage_gap: bool = False,
    parents: list[str] | None = None,
    payload: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    actor_id: str = "act:a",
    occurred_at: str = "2026-08-02T12:00:00.000Z",
    correlation: dict[str, str] | None = None,
) -> dict[str, Any]:
    parents = list(parents or [])
    payload = {} if payload is None else dict(payload)
    metadata = {} if metadata is None else dict(metadata)
    pd = compute_payload_digest(payload)
    eid = compute_event_id(
        attempt_id=attempt_id,
        classification=classification,
        ledger_id=ledger_id,
        lineage_gap=lineage_gap,
        operation=operation,
        parents=parents,
        payload_digest=pd,
        recording_mode=recording_mode,
        stream_id=stream_id,
    )
    ed = compute_event_digest(
        actor_id=actor_id,
        attempt_id=attempt_id,
        classification=classification,
        correlation=correlation,
        event_id=eid,
        ledger_id=ledger_id,
        lineage_gap=lineage_gap,
        metadata=metadata,
        occurred_at=occurred_at,
        operation=operation,
        parents=parents,
        payload=payload,
        payload_digest=pd,
        recording_mode=recording_mode,
        stream_id=stream_id,
        subject_id=subject_id,
    )
    return {
        "envelope_schema": ENVELOPE_SCHEMA_V1,
        "ledger_id": ledger_id,
        "stream_id": stream_id,
        "event_id": eid,
        "event_digest": ed,
        "parents": parents,
        "classification": classification,
        "recording_mode": recording_mode,
        "lineage_gap": lineage_gap,
        "operation": operation,
        "attempt_id": attempt_id,
        "actor_id": actor_id,
        "subject_id": subject_id,
        "occurred_at": occurred_at,
        "correlation": correlation,
        "payload": payload,
        "payload_digest": pd,
        "metadata": metadata,
    }


def prepare_stream(
    ledger: StateLedger,
    *,
    ledger_id: str = "led:a",
    stream_id: str = "str:a",
    subject_id: str = "sub:a",
    clock: Callable[[], str] | None = None,
) -> None:
    ledger.create_ledger(
        ledger_id,
        [ENVELOPE_SCHEMA_V1],
        clock=clock or make_clock("2026-08-02T10:00:00.000Z"),
    )
    ledger.create_stream(
        ledger_id,
        stream_id,
        subject_id,
        clock=clock or make_clock("2026-08-02T10:00:01.000Z"),
    )
