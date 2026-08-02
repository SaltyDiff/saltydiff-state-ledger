"""SQLite durable Storage adapter (stdlib sqlite3 only).

Connection model
----------------
Each ``SqliteStorage`` owns one ``sqlite3.Connection`` with
``check_same_thread=False`` so approved multi-thread tests can share an
instance under an internal ``RLock``. Write operations use
``BEGIN IMMEDIATE``. A bounded busy timeout serializes cross-instance writers
on the same database file.

PRAGMA settings
---------------
* ``foreign_keys = ON`` (every connection)
* ``busy_timeout = 5000`` (milliseconds)
* ``journal_mode = WAL`` (portable durability; callers should ``close()``)
* ``synchronous = NORMAL`` (SQLite default for WAL; not a stronger fsync claim)
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any, Sequence

from state_ledger.canonical import canonicalize, loads_strict
from state_ledger.digest import (
    compute_acceptance_digest,
    compute_event_digest,
    compute_payload_digest,
)
from state_ledger.errors import ErrorCode, LedgerError
from state_ledger.ids import assert_id
from state_ledger.storage import Clock, default_utc_clock
from state_ledger.storage.memory import _accepted_from_candidate, _safe_event
from state_ledger.types import (
    AcceptedEvent,
    AppendResult,
    CandidateEvent,
    Identifier,
    Ledger,
    Stream,
)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS ledgers (
  ledger_id TEXT PRIMARY KEY NOT NULL,
  schema_policy BLOB NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS streams (
  ledger_id TEXT NOT NULL,
  stream_id TEXT NOT NULL,
  subject_id TEXT NOT NULL,
  created_at TEXT NOT NULL,
  next_seq INTEGER NOT NULL,
  PRIMARY KEY (ledger_id, stream_id),
  FOREIGN KEY (ledger_id) REFERENCES ledgers(ledger_id)
);

CREATE TABLE IF NOT EXISTS events (
  ledger_id TEXT NOT NULL,
  stream_id TEXT NOT NULL,
  event_id TEXT NOT NULL,
  sequence_token TEXT NOT NULL,
  sequence_int INTEGER NOT NULL,
  accepted_at TEXT NOT NULL,
  event_digest TEXT NOT NULL,
  acceptance_digest TEXT NOT NULL,
  envelope_blob BLOB NOT NULL,
  PRIMARY KEY (ledger_id, stream_id, event_id),
  UNIQUE (ledger_id, stream_id, sequence_int),
  FOREIGN KEY (ledger_id, stream_id)
    REFERENCES streams(ledger_id, stream_id)
);

CREATE TABLE IF NOT EXISTS event_parents (
  ledger_id TEXT NOT NULL,
  stream_id TEXT NOT NULL,
  child_id TEXT NOT NULL,
  parent_id TEXT NOT NULL,
  PRIMARY KEY (ledger_id, stream_id, child_id, parent_id),
  FOREIGN KEY (ledger_id, stream_id, child_id)
    REFERENCES events(ledger_id, stream_id, event_id),
  FOREIGN KEY (ledger_id, stream_id, parent_id)
    REFERENCES events(ledger_id, stream_id, event_id)
);

CREATE INDEX IF NOT EXISTS idx_event_parents_parent
  ON event_parents(ledger_id, stream_id, parent_id);
"""

_ACCEPTED_FIELDS = frozenset(
    {
        "envelope_schema",
        "ledger_id",
        "stream_id",
        "event_id",
        "event_digest",
        "parents",
        "classification",
        "recording_mode",
        "lineage_gap",
        "operation",
        "attempt_id",
        "actor_id",
        "subject_id",
        "occurred_at",
        "correlation",
        "payload",
        "payload_digest",
        "metadata",
        "sequence_token",
        "accepted_at",
        "acceptance_digest",
    }
)


def _policy_bytes(policy: frozenset[str]) -> bytes:
    return canonicalize(sorted(policy))


def _policy_from_bytes(data: bytes) -> frozenset[str]:
    value = loads_strict(data)
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        raise LedgerError(ErrorCode.INTERNAL, detail="corrupt schema_policy")
    return frozenset(value)


def accepted_event_to_canonical(event: AcceptedEvent) -> dict[str, Any]:
    corr = None
    if event.correlation is not None:
        corr = {"ref": event.correlation["ref"], "system": event.correlation["system"]}
    return {
        "acceptance_digest": event.acceptance_digest,
        "accepted_at": event.accepted_at,
        "actor_id": event.actor_id,
        "attempt_id": event.attempt_id,
        "classification": event.classification,
        "correlation": corr,
        "envelope_schema": event.envelope_schema,
        "event_digest": event.event_digest,
        "event_id": event.event_id,
        "ledger_id": event.ledger_id,
        "lineage_gap": event.lineage_gap,
        "metadata": dict(event.metadata),
        "occurred_at": event.occurred_at,
        "operation": event.operation,
        "parents": list(event.parents),
        "payload": dict(event.payload),
        "payload_digest": event.payload_digest,
        "recording_mode": event.recording_mode,
        "sequence_token": event.sequence_token,
        "stream_id": event.stream_id,
        "subject_id": event.subject_id,
    }


def encode_accepted_event(event: AcceptedEvent) -> bytes:
    return canonicalize(accepted_event_to_canonical(event))


def decode_accepted_event(
    blob: bytes,
    *,
    ledger_id: str,
    stream_id: str,
    event_id: str,
    sequence_int: int,
    sequence_token: str,
    accepted_at: str,
    event_digest: str,
    acceptance_digest: str,
) -> AcceptedEvent:
    try:
        raw = loads_strict(blob)
    except LedgerError as exc:
        raise LedgerError(ErrorCode.INTERNAL, detail="malformed envelope blob") from exc
    if not isinstance(raw, dict):
        raise LedgerError(ErrorCode.INTERNAL, detail="envelope blob not object")
    keys = set(raw.keys())
    if keys != _ACCEPTED_FIELDS:
        raise LedgerError(ErrorCode.INTERNAL, detail="envelope field set mismatch")

    # Indexed column consistency
    if raw["ledger_id"] != ledger_id or raw["stream_id"] != stream_id:
        raise LedgerError(ErrorCode.INTERNAL, detail="address mismatch")
    if raw["event_id"] != event_id:
        raise LedgerError(ErrorCode.INTERNAL, detail="event_id mismatch")
    if raw["sequence_token"] != sequence_token or str(sequence_int) != sequence_token:
        raise LedgerError(ErrorCode.INTERNAL, detail="sequence mismatch")
    if raw["accepted_at"] != accepted_at:
        raise LedgerError(ErrorCode.INTERNAL, detail="accepted_at mismatch")
    if raw["event_digest"] != event_digest:
        raise LedgerError(ErrorCode.INTERNAL, detail="event_digest index mismatch")
    if raw["acceptance_digest"] != acceptance_digest:
        raise LedgerError(ErrorCode.INTERNAL, detail="acceptance_digest index mismatch")

    if not isinstance(raw["parents"], list) or not all(
        isinstance(p, str) for p in raw["parents"]
    ):
        raise LedgerError(ErrorCode.INTERNAL, detail="parents corrupt")
    if not isinstance(raw["payload"], dict) or not isinstance(raw["metadata"], dict):
        raise LedgerError(ErrorCode.INTERNAL, detail="payload/metadata corrupt")
    if type(raw["lineage_gap"]) is not bool:
        raise LedgerError(ErrorCode.INTERNAL, detail="lineage_gap corrupt")

    corr = raw["correlation"]
    if corr is not None:
        if not isinstance(corr, dict) or set(corr.keys()) != {"system", "ref"}:
            raise LedgerError(ErrorCode.INTERNAL, detail="correlation corrupt")
        if not isinstance(corr["system"], str) or not isinstance(corr["ref"], str):
            raise LedgerError(ErrorCode.INTERNAL, detail="correlation corrupt")

    # Digest integrity against sealed preimages
    try:
        expected_pd = compute_payload_digest(raw["payload"])
        if expected_pd != raw["payload_digest"]:
            raise LedgerError(ErrorCode.INTERNAL, detail="payload_digest mismatch")
        expected_ed = compute_event_digest(
            actor_id=raw["actor_id"],
            attempt_id=raw["attempt_id"],
            classification=raw["classification"],
            correlation=None if corr is None else dict(corr),
            envelope_schema=raw["envelope_schema"],
            event_id=raw["event_id"],
            ledger_id=raw["ledger_id"],
            lineage_gap=raw["lineage_gap"],
            metadata=raw["metadata"],
            occurred_at=raw["occurred_at"],
            operation=raw["operation"],
            parents=raw["parents"],
            payload=raw["payload"],
            payload_digest=raw["payload_digest"],
            recording_mode=raw["recording_mode"],
            stream_id=raw["stream_id"],
            subject_id=raw["subject_id"],
        )
        if expected_ed != raw["event_digest"]:
            raise LedgerError(ErrorCode.INTERNAL, detail="event_digest mismatch")
        expected_ad = compute_acceptance_digest(
            raw["accepted_at"], raw["event_digest"], raw["sequence_token"]
        )
        if expected_ad != raw["acceptance_digest"]:
            raise LedgerError(ErrorCode.INTERNAL, detail="acceptance_digest mismatch")
    except LedgerError as exc:
        if exc.code is ErrorCode.INTERNAL:
            raise
        raise LedgerError(ErrorCode.INTERNAL, detail="digest verification failed") from exc

    event = AcceptedEvent(
        envelope_schema=raw["envelope_schema"],
        ledger_id=raw["ledger_id"],
        stream_id=raw["stream_id"],
        event_id=raw["event_id"],
        event_digest=raw["event_digest"],
        parents=tuple(raw["parents"]),
        classification=raw["classification"],
        recording_mode=raw["recording_mode"],
        lineage_gap=raw["lineage_gap"],
        operation=raw["operation"],
        attempt_id=raw["attempt_id"],
        actor_id=raw["actor_id"],
        subject_id=raw["subject_id"],
        occurred_at=raw["occurred_at"],
        correlation=None if corr is None else {"system": corr["system"], "ref": corr["ref"]},
        payload=dict(raw["payload"]),
        payload_digest=raw["payload_digest"],
        metadata=dict(raw["metadata"]),
        sequence_token=raw["sequence_token"],
        accepted_at=raw["accepted_at"],
        acceptance_digest=raw["acceptance_digest"],
    )
    return _safe_event(event)


class SqliteStorage:
    """Durable Storage backed by a single SQLite database file."""

    def __init__(
        self,
        path: str | Path,
        *,
        clock: Clock | None = None,
    ) -> None:
        self._path = str(Path(path))
        self._clock = clock
        self._lock = threading.RLock()
        self._fault_after: str | None = None
        self._conn = sqlite3.connect(
            self._path,
            check_same_thread=False,
            isolation_level=None,  # manual transactions
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA busy_timeout = 5000")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA synchronous = NORMAL")
        self._init_schema()

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                self._conn.close()
                self._conn = None  # type: ignore[assignment]

    def __enter__(self) -> SqliteStorage:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(_SCHEMA_SQL)

    def _tick(self, clock: Clock | None) -> str:
        fn = clock or self._clock or default_utc_clock
        return fn()

    def _begin_immediate(self) -> None:
        self._conn.execute("BEGIN IMMEDIATE")

    def _commit(self) -> None:
        self._conn.execute("COMMIT")

    def _rollback(self) -> None:
        try:
            self._conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass

    def _fault(self, point: str) -> None:
        """Test-only seam: raise INTERNAL once when ``_fault_after == point``."""
        if self._fault_after == point:
            self._fault_after = None
            raise LedgerError(ErrorCode.INTERNAL, detail=f"injected:{point}")

    def create_ledger(
        self,
        ledger_id: Identifier,
        schema_policy: Sequence[str] | frozenset[str],
        *,
        clock: Clock | None = None,
    ) -> Ledger:
        lid = assert_id(ledger_id)
        if not isinstance(schema_policy, (list, tuple, frozenset, set)):
            raise LedgerError(ErrorCode.MALFORMED, detail="schema_policy type")
        items = list(schema_policy)
        if not items or any(not isinstance(x, str) or not x for x in items):
            raise LedgerError(ErrorCode.MALFORMED, detail="schema_policy")
        policy = frozenset(items)
        policy_blob = _policy_bytes(policy)
        created_at = self._tick(clock)
        with self._lock:
            try:
                self._begin_immediate()
                row = self._conn.execute(
                    "SELECT schema_policy, created_at FROM ledgers WHERE ledger_id = ?",
                    (lid,),
                ).fetchone()
                if row is not None:
                    existing_policy = _policy_from_bytes(row["schema_policy"])
                    if existing_policy != policy:
                        self._rollback()
                        raise LedgerError(ErrorCode.CREATION_CONFLICT)
                    self._rollback()
                    return Ledger(
                        ledger_id=lid,
                        schema_policy=existing_policy,
                        created_at=row["created_at"],
                    )
                self._conn.execute(
                    "INSERT INTO ledgers(ledger_id, schema_policy, created_at) VALUES (?,?,?)",
                    (lid, policy_blob, created_at),
                )
                self._commit()
                return Ledger(
                    ledger_id=lid, schema_policy=policy, created_at=created_at
                )
            except LedgerError:
                self._rollback()
                raise
            except sqlite3.Error as exc:
                self._rollback()
                raise LedgerError(ErrorCode.INTERNAL, detail=str(exc)) from exc

    def get_ledger(self, ledger_id: Identifier) -> Ledger | None:
        lid = assert_id(ledger_id)
        with self._lock:
            row = self._conn.execute(
                "SELECT schema_policy, created_at FROM ledgers WHERE ledger_id = ?",
                (lid,),
            ).fetchone()
            if row is None:
                return None
            return Ledger(
                ledger_id=lid,
                schema_policy=_policy_from_bytes(row["schema_policy"]),
                created_at=row["created_at"],
            )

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
        created_at = self._tick(clock)
        with self._lock:
            try:
                self._begin_immediate()
                led = self._conn.execute(
                    "SELECT 1 FROM ledgers WHERE ledger_id = ?", (lid,)
                ).fetchone()
                if led is None:
                    self._rollback()
                    raise LedgerError(ErrorCode.LEDGER_NOT_FOUND)
                row = self._conn.execute(
                    "SELECT subject_id, created_at FROM streams "
                    "WHERE ledger_id = ? AND stream_id = ?",
                    (lid, sid),
                ).fetchone()
                if row is not None:
                    if row["subject_id"] != sub:
                        self._rollback()
                        raise LedgerError(ErrorCode.CREATION_CONFLICT)
                    self._rollback()
                    return Stream(
                        ledger_id=lid,
                        stream_id=sid,
                        subject_id=row["subject_id"],
                        created_at=row["created_at"],
                    )
                self._conn.execute(
                    "INSERT INTO streams(ledger_id, stream_id, subject_id, created_at, next_seq) "
                    "VALUES (?,?,?,?,1)",
                    (lid, sid, sub, created_at),
                )
                self._commit()
                return Stream(
                    ledger_id=lid,
                    stream_id=sid,
                    subject_id=sub,
                    created_at=created_at,
                )
            except LedgerError:
                self._rollback()
                raise
            except sqlite3.Error as exc:
                self._rollback()
                raise LedgerError(ErrorCode.INTERNAL, detail=str(exc)) from exc

    def get_stream(
        self, ledger_id: Identifier, stream_id: Identifier
    ) -> Stream | None:
        lid = assert_id(ledger_id)
        sid = assert_id(stream_id)
        with self._lock:
            row = self._conn.execute(
                "SELECT subject_id, created_at FROM streams "
                "WHERE ledger_id = ? AND stream_id = ?",
                (lid, sid),
            ).fetchone()
            if row is None:
                return None
            return Stream(
                ledger_id=lid,
                stream_id=sid,
                subject_id=row["subject_id"],
                created_at=row["created_at"],
            )

    def _parent_status_txn(
        self, ledger_id: str, stream_id: str, parent_id: str
    ) -> str:
        row = self._conn.execute(
            "SELECT 1 FROM events WHERE ledger_id=? AND stream_id=? AND event_id=?",
            (ledger_id, stream_id, parent_id),
        ).fetchone()
        if row is not None:
            return "ok"
        elsewhere = self._conn.execute(
            "SELECT ledger_id, stream_id FROM events WHERE event_id=? LIMIT 1",
            (parent_id,),
        ).fetchone()
        if elsewhere is not None:
            return "invalid"
        return "missing"

    def append_candidate(
        self,
        candidate: CandidateEvent,
        *,
        clock: Clock | None = None,
    ) -> AppendResult:
        with self._lock:
            try:
                self._begin_immediate()
                led = self._conn.execute(
                    "SELECT schema_policy FROM ledgers WHERE ledger_id = ?",
                    (candidate.ledger_id,),
                ).fetchone()
                if led is None:
                    raise LedgerError(ErrorCode.LEDGER_NOT_FOUND)
                policy = _policy_from_bytes(led["schema_policy"])
                if candidate.envelope_schema not in policy:
                    raise LedgerError(ErrorCode.SCHEMA_UNSUPPORTED)

                stream = self._conn.execute(
                    "SELECT subject_id, next_seq FROM streams "
                    "WHERE ledger_id=? AND stream_id=?",
                    (candidate.ledger_id, candidate.stream_id),
                ).fetchone()
                if stream is None:
                    raise LedgerError(ErrorCode.STREAM_NOT_FOUND)
                if candidate.subject_id != stream["subject_id"]:
                    raise LedgerError(ErrorCode.SUBJECT_MISMATCH)

                seen: set[str] = set()
                for parent_id in candidate.parents:
                    if parent_id == candidate.event_id or parent_id in seen:
                        raise LedgerError(ErrorCode.PARENT_INVALID)
                    seen.add(parent_id)
                    status = self._parent_status_txn(
                        candidate.ledger_id, candidate.stream_id, parent_id
                    )
                    if status == "missing":
                        raise LedgerError(ErrorCode.PARENT_MISSING)
                    if status == "invalid":
                        raise LedgerError(ErrorCode.PARENT_INVALID)

                existing = self._conn.execute(
                    "SELECT envelope_blob, sequence_token, sequence_int, accepted_at, "
                    "event_digest, acceptance_digest FROM events "
                    "WHERE ledger_id=? AND stream_id=? AND event_id=?",
                    (candidate.ledger_id, candidate.stream_id, candidate.event_id),
                ).fetchone()
                if existing is not None:
                    if existing["event_digest"] == candidate.event_digest:
                        event = decode_accepted_event(
                            existing["envelope_blob"],
                            ledger_id=candidate.ledger_id,
                            stream_id=candidate.stream_id,
                            event_id=candidate.event_id,
                            sequence_int=existing["sequence_int"],
                            sequence_token=existing["sequence_token"],
                            accepted_at=existing["accepted_at"],
                            event_digest=existing["event_digest"],
                            acceptance_digest=existing["acceptance_digest"],
                        )
                        self._commit()
                        return AppendResult(status="duplicate", event=event)
                    raise LedgerError(ErrorCode.IDENTITY_CONFLICT)

                seq_int = int(stream["next_seq"])
                sequence_token = str(seq_int)
                self._conn.execute(
                    "UPDATE streams SET next_seq = ? WHERE ledger_id=? AND stream_id=?",
                    (seq_int + 1, candidate.ledger_id, candidate.stream_id),
                )
                self._fault("seq_inc")

                accepted_at = self._tick(clock)
                acceptance_digest = compute_acceptance_digest(
                    accepted_at, candidate.event_digest, sequence_token
                )
                stored = _accepted_from_candidate(
                    candidate,
                    sequence_token=sequence_token,
                    accepted_at=accepted_at,
                    acceptance_digest=acceptance_digest,
                )
                blob = encode_accepted_event(stored)
                self._conn.execute(
                    "INSERT INTO events("
                    "ledger_id, stream_id, event_id, sequence_token, sequence_int, "
                    "accepted_at, event_digest, acceptance_digest, envelope_blob"
                    ") VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        candidate.ledger_id,
                        candidate.stream_id,
                        candidate.event_id,
                        sequence_token,
                        seq_int,
                        accepted_at,
                        candidate.event_digest,
                        acceptance_digest,
                        blob,
                    ),
                )
                self._fault("event_insert")

                for parent_id in candidate.parents:
                    self._conn.execute(
                        "INSERT INTO event_parents(ledger_id, stream_id, child_id, parent_id) "
                        "VALUES (?,?,?,?)",
                        (
                            candidate.ledger_id,
                            candidate.stream_id,
                            candidate.event_id,
                            parent_id,
                        ),
                    )
                self._fault("parent_insert")
                self._commit()
                return AppendResult(status="accepted", event=_safe_event(stored))
            except LedgerError:
                self._rollback()
                raise
            except sqlite3.Error as exc:
                self._rollback()
                raise LedgerError(ErrorCode.INTERNAL, detail=str(exc)) from exc

    def _require_stream(self, ledger_id: str, stream_id: str) -> None:
        if (
            self._conn.execute(
                "SELECT 1 FROM ledgers WHERE ledger_id=?", (ledger_id,)
            ).fetchone()
            is None
        ):
            raise LedgerError(ErrorCode.LEDGER_NOT_FOUND)
        if (
            self._conn.execute(
                "SELECT 1 FROM streams WHERE ledger_id=? AND stream_id=?",
                (ledger_id, stream_id),
            ).fetchone()
            is None
        ):
            raise LedgerError(ErrorCode.STREAM_NOT_FOUND)

    def _row_to_event(self, row: sqlite3.Row) -> AcceptedEvent:
        return decode_accepted_event(
            row["envelope_blob"],
            ledger_id=row["ledger_id"],
            stream_id=row["stream_id"],
            event_id=row["event_id"],
            sequence_int=row["sequence_int"],
            sequence_token=row["sequence_token"],
            accepted_at=row["accepted_at"],
            event_digest=row["event_digest"],
            acceptance_digest=row["acceptance_digest"],
        )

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
            self._require_stream(lid, sid)
            row = self._conn.execute(
                "SELECT * FROM events WHERE ledger_id=? AND stream_id=? AND event_id=?",
                (lid, sid, eid),
            ).fetchone()
            if row is None:
                return None
            return self._row_to_event(row)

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
            self._require_stream(lid, sid)
            rows = self._conn.execute(
                "SELECT child_id FROM event_parents "
                "WHERE ledger_id=? AND stream_id=? AND parent_id=? "
                "ORDER BY child_id ASC",
                (lid, sid, eid),
            ).fetchall()
            return tuple(r["child_id"] for r in rows)

    def tips(
        self, ledger_id: Identifier, stream_id: Identifier
    ) -> tuple[Identifier, ...]:
        lid = assert_id(ledger_id)
        sid = assert_id(stream_id)
        with self._lock:
            self._require_stream(lid, sid)
            rows = self._conn.execute(
                "SELECT e.event_id FROM events e "
                "WHERE e.ledger_id=? AND e.stream_id=? "
                "AND NOT EXISTS ("
                "  SELECT 1 FROM event_parents p "
                "  WHERE p.ledger_id=e.ledger_id AND p.stream_id=e.stream_id "
                "  AND p.parent_id=e.event_id"
                ") ORDER BY e.event_id ASC",
                (lid, sid),
            ).fetchall()
            return tuple(r["event_id"] for r in rows)

    def snapshot_events(
        self, ledger_id: Identifier, stream_id: Identifier
    ) -> tuple[AcceptedEvent, ...]:
        lid = assert_id(ledger_id)
        sid = assert_id(stream_id)
        with self._lock:
            self._require_stream(lid, sid)
            rows = self._conn.execute(
                "SELECT * FROM events WHERE ledger_id=? AND stream_id=? "
                "ORDER BY sequence_int ASC",
                (lid, sid),
            ).fetchall()
            return tuple(self._row_to_event(r) for r in rows)
