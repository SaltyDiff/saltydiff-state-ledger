"""Fail-closed reads on corrupted SQLite rows."""

from __future__ import annotations

from pathlib import Path

import pytest

from state_ledger import ErrorCode, LedgerError, SqliteStorage, StateLedger
from state_ledger.storage.sqlite import encode_accepted_event
from tests.adapter.conftest import build_candidate, make_clock, prepare_stream


def _append_one(tmp_path: Path) -> tuple[Path, str]:
    path = tmp_path / "corrupt.sqlite"
    store = SqliteStorage(path)
    try:
        sl = StateLedger(store)
        prepare_stream(sl)
        cand = build_candidate(payload={"nested": {"x": 1}})
        sl.append(cand, clock=make_clock("2026-08-02T12:00:00.000Z"))
        eid = cand["event_id"]
    finally:
        store.close()
    return path, eid


def test_blob_event_id_mismatch(tmp_path: Path) -> None:
    path, eid = _append_one(tmp_path)
    store = SqliteStorage(path)
    try:
        store._conn.execute(  # noqa: SLF001
            "UPDATE events SET event_id = ? WHERE event_id = ?",
            ("evt:" + "f" * 64, eid),
        )
        # Indexed id changed; lookup by new id fails closed (blob still has old id).
        with pytest.raises(LedgerError) as ei:
            StateLedger(store).get_event("led:a", "str:a", "evt:" + "f" * 64)
        assert ei.value.code == ErrorCode.INTERNAL
    finally:
        store.close()


def test_sequence_token_mismatch(tmp_path: Path) -> None:
    path, eid = _append_one(tmp_path)
    store = SqliteStorage(path)
    try:
        store._conn.execute(  # noqa: SLF001
            "UPDATE events SET sequence_token = '9' WHERE event_id = ?",
            (eid,),
        )
        with pytest.raises(LedgerError) as ei:
            StateLedger(store).get_event("led:a", "str:a", eid)
        assert ei.value.code == ErrorCode.INTERNAL
    finally:
        store.close()


def test_event_digest_index_mismatch(tmp_path: Path) -> None:
    path, eid = _append_one(tmp_path)
    store = SqliteStorage(path)
    try:
        store._conn.execute(  # noqa: SLF001
            "UPDATE events SET event_digest = ? WHERE event_id = ?",
            ("0" * 64, eid),
        )
        with pytest.raises(LedgerError) as ei:
            StateLedger(store).get_event("led:a", "str:a", eid)
        assert ei.value.code == ErrorCode.INTERNAL
    finally:
        store.close()


def test_malformed_envelope_blob(tmp_path: Path) -> None:
    path, eid = _append_one(tmp_path)
    store = SqliteStorage(path)
    try:
        store._conn.execute(  # noqa: SLF001
            "UPDATE events SET envelope_blob = ? WHERE event_id = ?",
            (b"{", eid),
        )
        with pytest.raises(LedgerError) as ei:
            StateLedger(store).get_event("led:a", "str:a", eid)
        assert ei.value.code == ErrorCode.INTERNAL
    finally:
        store.close()


def test_acceptance_digest_mismatch(tmp_path: Path) -> None:
    path, eid = _append_one(tmp_path)
    store = SqliteStorage(path)
    try:
        store._conn.execute(  # noqa: SLF001
            "UPDATE events SET acceptance_digest = ? WHERE event_id = ?",
            ("0" * 64, eid),
        )
        with pytest.raises(LedgerError) as ei:
            StateLedger(store).get_event("led:a", "str:a", eid)
        assert ei.value.code == ErrorCode.INTERNAL
    finally:
        store.close()
