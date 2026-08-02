"""Concurrent append races against MemoryStorage."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

from state_ledger import ErrorCode, LedgerError, StateLedger, compute_event_digest

from tests.adapter.conftest import build_candidate, make_clock, prepare_stream


def test_concurrent_exact_same_candidate() -> None:
    sl = StateLedger()
    prepare_stream(sl)
    cand = build_candidate(payload={"race": True})
    clock = make_clock("2026-08-02T12:00:00.000Z")
    results: list[str] = []
    errors: list[BaseException] = []
    barrier = threading.Barrier(8)

    def worker() -> None:
        barrier.wait()
        try:
            r = sl.append(cand, clock=clock)
            results.append(r.status)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(worker) for _ in range(8)]
        for f in as_completed(futs):
            f.result()

    assert not errors
    assert results.count("accepted") == 1
    assert results.count("duplicate") == 7
    assert sl.get_event("led:a", "str:a", cand["event_id"]) is not None


def test_concurrent_conflicting_content_same_event_id() -> None:
    sl = StateLedger()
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
        futs = []
        for i in range(10):
            futs.append(pool.submit(worker, base if i % 2 == 0 else alt))
        for f in as_completed(futs):
            f.result()

    assert outcomes.count("accepted") == 1
    assert ErrorCode.IDENTITY_CONFLICT.value in outcomes or outcomes.count("duplicate") >= 1
    # Exactly one stored content
    stored = sl.get_event("led:a", "str:a", base["event_id"])
    assert stored is not None
    assert stored.event_digest in {base["event_digest"], alt["event_digest"]}
    assert stored.metadata in ({"k": 1}, {"k": 2})


def test_independent_streams_allocate_sequence_one() -> None:
    sl = StateLedger()
    prepare_stream(sl, stream_id="str:a", subject_id="sub:a")
    prepare_stream(sl, stream_id="str:b", subject_id="sub:b")
    a = build_candidate(stream_id="str:a", subject_id="sub:a", attempt_id="att:a")
    b = build_candidate(stream_id="str:b", subject_id="sub:b", attempt_id="att:b")
    clock = make_clock("2026-08-02T12:00:00.000Z")
    barrier = threading.Barrier(2)
    results: dict[str, str] = {}

    def worker(name: str, cand: dict) -> None:
        barrier.wait()
        r = sl.append(cand, clock=clock)
        results[name] = r.event.sequence_token

    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(worker, "a", a)
        fb = pool.submit(worker, "b", b)
        fa.result()
        fb.result()

    assert results["a"] == "1"
    assert results["b"] == "1"
