"""Concurrent append races against SqliteStorage."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from state_ledger import (
    ErrorCode,
    LedgerError,
    SqliteStorage,
    StateLedger,
    compute_event_digest,
)
from tests.adapter.conftest import build_candidate, make_clock, prepare_stream


def test_sqlite_concurrent_exact_same_candidate_one_instance(tmp_path: Path) -> None:
    path = tmp_path / "one.sqlite"
    store = SqliteStorage(path)
    try:
        sl = StateLedger(store)
        prepare_stream(sl)
        cand = build_candidate(payload={"race": True})
        clock = make_clock("2026-08-02T12:00:00.000Z")
        results: list[str] = []
        barrier = threading.Barrier(8)

        def worker() -> None:
            barrier.wait()
            r = sl.append(cand, clock=clock)
            results.append(r.status)

        with ThreadPoolExecutor(max_workers=8) as pool:
            futs = [pool.submit(worker) for _ in range(8)]
            for f in as_completed(futs):
                f.result()
        assert results.count("accepted") == 1
        assert results.count("duplicate") == 7
        nxt = build_candidate(attempt_id="att:next", payload={"n": 2})
        assert (
            sl.append(nxt, clock=make_clock("2026-08-02T12:00:01.000Z")).event.sequence_token
            == "2"
        )
    finally:
        store.close()


def test_sqlite_concurrent_same_db_two_instances(tmp_path: Path) -> None:
    path = tmp_path / "two.sqlite"
    store_a = SqliteStorage(path)
    store_b = SqliteStorage(path)
    try:
        sl_a = StateLedger(store_a)
        prepare_stream(sl_a)
        cand = build_candidate(payload={"two": True})
        clock = make_clock("2026-08-02T12:00:00.000Z")
        results: list[str] = []
        barrier = threading.Barrier(2)

        def worker(sl: StateLedger) -> None:
            barrier.wait()
            r = sl.append(cand, clock=clock)
            results.append(r.status)

        with ThreadPoolExecutor(max_workers=2) as pool:
            fa = pool.submit(worker, sl_a)
            fb = pool.submit(worker, StateLedger(store_b))
            fa.result()
            fb.result()
        assert sorted(results) == ["accepted", "duplicate"]
        # both see same acceptance fields
        got = StateLedger(store_b).get_event("led:a", "str:a", cand["event_id"])
        assert got is not None
        assert got.sequence_token == "1"
        assert got.accepted_at == "2026-08-02T12:00:00.000Z"
    finally:
        store_a.close()
        store_b.close()


def test_sqlite_concurrent_conflict(tmp_path: Path) -> None:
    path = tmp_path / "conflict.sqlite"
    store = SqliteStorage(path)
    try:
        sl = StateLedger(store)
        prepare_stream(sl)
        base = build_candidate(metadata={"k": 1}, payload={"x": 1})
        alt = dict(base)
        alt["metadata"] = {"k": 2}
        alt["event_digest"] = compute_event_digest(
            actor_id=alt["actor_id"],
            attempt_id=alt["attempt_id"],
            classification=alt["classification"],
            correlation=alt["correlation"],
            event_id=alt["event_id"],
            ledger_id=alt["ledger_id"],
            lineage_gap=alt["lineage_gap"],
            metadata=alt["metadata"],
            occurred_at=alt["occurred_at"],
            operation=alt["operation"],
            parents=alt["parents"],
            payload=alt["payload"],
            payload_digest=alt["payload_digest"],
            recording_mode=alt["recording_mode"],
            stream_id=alt["stream_id"],
            subject_id=alt["subject_id"],
        )
        clock = make_clock("2026-08-02T12:00:00.000Z")
        outcomes: list[str] = []
        lock = threading.Lock()
        barrier = threading.Barrier(10)

        def worker(candidate: dict) -> None:
            barrier.wait()
            try:
                r = sl.append(candidate, clock=clock)
                with lock:
                    outcomes.append(r.status)
            except LedgerError as exc:
                with lock:
                    outcomes.append(exc.code.value)

        with ThreadPoolExecutor(max_workers=10) as pool:
            futs = [
                pool.submit(worker, base if i % 2 == 0 else alt) for i in range(10)
            ]
            for f in as_completed(futs):
                f.result()
        assert outcomes.count("accepted") == 1
        assert ErrorCode.IDENTITY_CONFLICT.value in outcomes or "duplicate" in outcomes
        stored = sl.get_event("led:a", "str:a", base["event_id"])
        assert stored is not None
        assert stored.event_digest in {base["event_digest"], alt["event_digest"]}
    finally:
        store.close()
