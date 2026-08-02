"""SQLite-specific creation behavior."""

from __future__ import annotations

from pathlib import Path

import pytest

from state_ledger import (
    ENVELOPE_SCHEMA_V1,
    ErrorCode,
    LedgerError,
    SqliteStorage,
    StateLedger,
)
from tests.adapter.conftest import make_clock


def test_reopen_preserves_ledger_and_stream(tmp_path: Path) -> None:
    path = tmp_path / "db.sqlite"
    clock = make_clock("2026-08-02T10:00:00.000Z")
    store = SqliteStorage(path)
    try:
        sl = StateLedger(store)
        led = sl.create_ledger("led:a", [ENVELOPE_SCHEMA_V1], clock=clock)
        stream = sl.create_stream(
            "led:a", "str:a", "sub:a", clock=make_clock("2026-08-02T10:00:01.000Z")
        )
    finally:
        store.close()

    store2 = SqliteStorage(path)
    try:
        sl2 = StateLedger(store2)
        led2 = sl2.create_ledger("led:a", [ENVELOPE_SCHEMA_V1], clock=make_clock("2099-01-01T00:00:00.000Z"))
        stream2 = sl2.create_stream(
            "led:a", "str:a", "sub:a", clock=make_clock("2099-01-01T00:00:00.000Z")
        )
        assert led2.created_at == led.created_at
        assert stream2.created_at == stream.created_at
        assert stream2.subject_id == "sub:a"
    finally:
        store2.close()


def test_context_manager_closes(tmp_path: Path) -> None:
    path = tmp_path / "ctx.sqlite"
    with SqliteStorage(path) as store:
        StateLedger(store).create_ledger(
            "led:a", [ENVELOPE_SCHEMA_V1], clock=make_clock("2026-08-02T10:00:00.000Z")
        )
    assert path.is_file()
