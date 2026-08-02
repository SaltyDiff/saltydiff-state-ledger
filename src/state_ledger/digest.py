"""Identity and digest computation (sealed State Ledger v0.1 §§7–8)."""

from __future__ import annotations

import hashlib
import re
from typing import Any, Mapping, Sequence

from state_ledger.canonical import assert_timestamp, canonicalize
from state_ledger.errors import ErrorCode, LedgerError
from state_ledger.ids import assert_id
from state_ledger.types import (
    ENVELOPE_SCHEMA_V1,
    CandidateEvent,
    Identifier,
    JSONValue,
)

MAX_PAYLOAD_BYTES = 262_144
MAX_EVENT_DIGEST_MATERIAL_BYTES = 327_680
MAX_METADATA_BYTES = 16_384

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_SEQ_TOKEN_RE = re.compile(r"^(0|[1-9][0-9]*)$")

_CLASSIFICATIONS = frozenset({"observed", "command", "inferred"})
_RECORDING_MODES = frozenset({"native", "imported"})


def sha256_hex(data: bytes) -> str:
    """Return 64-char lowercase SHA-256 hex of ``data``."""
    return hashlib.sha256(data).hexdigest()


def assert_sha256_hex(value: object, *, detail: str) -> str:
    if not isinstance(value, str) or _HEX64_RE.fullmatch(value) is None:
        raise LedgerError(ErrorCode.MALFORMED, detail=detail)
    return value


def sorted_parents(parents: Sequence[str]) -> list[str]:
    """Return a new list of unique parents sorted by Unicode code-point order.

    Does not mutate ``parents``. Raises on duplicates or invalid ids.
    """
    if not isinstance(parents, (list, tuple)):
        raise LedgerError(ErrorCode.MALFORMED, detail="parents must be a sequence")
    out: list[str] = []
    seen: set[str] = set()
    for item in parents:
        pid = assert_id(item)
        if pid in seen:
            raise LedgerError(
                ErrorCode.PARENT_INVALID,
                detail="duplicate parent",
            )
        seen.add(pid)
        out.append(pid)
    out.sort()  # Unicode code-point order (Slice 1 string ordering)
    return out


def compute_payload_digest(payload: Mapping[str, JSONValue] | dict[str, Any]) -> str:
    """SHA-256(canonicalize(payload)) with sealed payload size limit."""
    if not isinstance(payload, dict):
        raise LedgerError(ErrorCode.MALFORMED, detail="payload must be an object")
    for key in payload:
        if not isinstance(key, str):
            raise LedgerError(
                ErrorCode.UNSUPPORTED_VALUE,
                detail="payload keys must be strings",
            )
    digest = sha256_hex(canonicalize(dict(payload), max_bytes=MAX_PAYLOAD_BYTES))
    return digest


def event_id_material(
    *,
    attempt_id: str,
    classification: str,
    envelope_schema: str,
    ledger_id: str,
    lineage_gap: bool,
    operation: str,
    parents: Sequence[str],
    payload_digest: str,
    recording_mode: str,
    stream_id: str,
) -> dict[str, Any]:
    """Exact sealed §7.2 material (parents uniquely sorted; caller list not mutated)."""
    if envelope_schema != ENVELOPE_SCHEMA_V1:
        raise LedgerError(ErrorCode.SCHEMA_UNSUPPORTED, detail="envelope_schema")
    if classification not in _CLASSIFICATIONS:
        raise LedgerError(ErrorCode.MALFORMED, detail="classification")
    if recording_mode not in _RECORDING_MODES:
        raise LedgerError(ErrorCode.MALFORMED, detail="recording_mode")
    if type(lineage_gap) is not bool:
        raise LedgerError(ErrorCode.MALFORMED, detail="lineage_gap must be bool")
    sorted_p = sorted_parents(parents)
    return {
        "attempt_id": assert_id(attempt_id),
        "classification": classification,
        "envelope_schema": envelope_schema,
        "ledger_id": assert_id(ledger_id),
        "lineage_gap": lineage_gap,
        "operation": operation,
        "parents": sorted_p,
        "payload_digest": assert_sha256_hex(
            payload_digest, detail="payload_digest must be 64 lowercase hex"
        ),
        "recording_mode": recording_mode,
        "stream_id": assert_id(stream_id),
    }


def compute_event_id(
    *,
    attempt_id: str,
    classification: str,
    envelope_schema: str = ENVELOPE_SCHEMA_V1,
    ledger_id: str,
    lineage_gap: bool,
    operation: str,
    parents: Sequence[str],
    payload_digest: str,
    recording_mode: str,
    stream_id: str,
) -> Identifier:
    """Return ``evt:`` + SHA-256(canonicalize(event_id_material))."""
    material = event_id_material(
        attempt_id=attempt_id,
        classification=classification,
        envelope_schema=envelope_schema,
        ledger_id=ledger_id,
        lineage_gap=lineage_gap,
        operation=operation,
        parents=parents,
        payload_digest=payload_digest,
        recording_mode=recording_mode,
        stream_id=stream_id,
    )
    digest = sha256_hex(canonicalize(material))
    return f"evt:{digest}"


def _correlation_material(
    correlation: Mapping[str, str] | None,
) -> dict[str, str] | None:
    if correlation is None:
        return None
    if not isinstance(correlation, dict):
        raise LedgerError(ErrorCode.MALFORMED, detail="correlation must be object or null")
    if set(correlation.keys()) != {"system", "ref"}:
        raise LedgerError(
            ErrorCode.MALFORMED,
            detail="correlation must have exactly keys system and ref",
        )
    system = correlation["system"]
    ref = correlation["ref"]
    if not isinstance(system, str) or not isinstance(ref, str):
        raise LedgerError(
            ErrorCode.MALFORMED,
            detail="correlation.system and correlation.ref must be strings",
        )
    # Canonical key order applied by canonicalize(); include both keys.
    return {"ref": ref, "system": system}


def event_digest_material(
    *,
    actor_id: str,
    attempt_id: str,
    classification: str,
    correlation: Mapping[str, str] | None,
    envelope_schema: str,
    event_id: str,
    ledger_id: str,
    lineage_gap: bool,
    metadata: Mapping[str, JSONValue] | dict[str, Any],
    occurred_at: str,
    operation: str,
    parents: Sequence[str],
    payload: Mapping[str, JSONValue] | dict[str, Any],
    payload_digest: str,
    recording_mode: str,
    stream_id: str,
    subject_id: str,
) -> dict[str, Any]:
    """Exact sealed §8.2 material."""
    if envelope_schema != ENVELOPE_SCHEMA_V1:
        raise LedgerError(ErrorCode.SCHEMA_UNSUPPORTED, detail="envelope_schema")
    if type(lineage_gap) is not bool:
        raise LedgerError(ErrorCode.MALFORMED, detail="lineage_gap must be bool")
    if not isinstance(payload, dict):
        raise LedgerError(ErrorCode.MALFORMED, detail="payload must be an object")
    if not isinstance(metadata, dict):
        raise LedgerError(ErrorCode.MALFORMED, detail="metadata must be an object")
    # Enforce metadata size independently.
    canonicalize(dict(metadata), max_bytes=MAX_METADATA_BYTES)
    sorted_p = sorted_parents(parents)
    material = {
        "actor_id": assert_id(actor_id),
        "attempt_id": assert_id(attempt_id),
        "classification": classification,
        "correlation": _correlation_material(correlation),
        "envelope_schema": envelope_schema,
        "event_id": assert_id(event_id),
        "ledger_id": assert_id(ledger_id),
        "lineage_gap": lineage_gap,
        "metadata": dict(metadata),
        "occurred_at": occurred_at,
        "operation": operation,
        "parents": sorted_p,
        "payload": dict(payload),
        "payload_digest": assert_sha256_hex(
            payload_digest, detail="payload_digest must be 64 lowercase hex"
        ),
        "recording_mode": recording_mode,
        "stream_id": assert_id(stream_id),
        "subject_id": assert_id(subject_id),
    }
    # Enforce full material size.
    canonicalize(material, max_bytes=MAX_EVENT_DIGEST_MATERIAL_BYTES)
    return material


def compute_event_digest(
    *,
    actor_id: str,
    attempt_id: str,
    classification: str,
    correlation: Mapping[str, str] | None,
    envelope_schema: str = ENVELOPE_SCHEMA_V1,
    event_id: str,
    ledger_id: str,
    lineage_gap: bool,
    metadata: Mapping[str, JSONValue] | dict[str, Any],
    occurred_at: str,
    operation: str,
    parents: Sequence[str],
    payload: Mapping[str, JSONValue] | dict[str, Any],
    payload_digest: str,
    recording_mode: str,
    stream_id: str,
    subject_id: str,
) -> str:
    """SHA-256(canonicalize(event_digest_material))."""
    material = event_digest_material(
        actor_id=actor_id,
        attempt_id=attempt_id,
        classification=classification,
        correlation=correlation,
        envelope_schema=envelope_schema,
        event_id=event_id,
        ledger_id=ledger_id,
        lineage_gap=lineage_gap,
        metadata=metadata,
        occurred_at=occurred_at,
        operation=operation,
        parents=parents,
        payload=payload,
        payload_digest=payload_digest,
        recording_mode=recording_mode,
        stream_id=stream_id,
        subject_id=subject_id,
    )
    return sha256_hex(
        canonicalize(material, max_bytes=MAX_EVENT_DIGEST_MATERIAL_BYTES)
    )


def assert_sequence_token(value: object) -> str:
    """Validate unsigned base-10 sequence_token string (no sign, no leading zeros)."""
    if not isinstance(value, str) or _SEQ_TOKEN_RE.fullmatch(value) is None:
        raise LedgerError(
            ErrorCode.MALFORMED,
            detail="sequence_token must be unsigned base-10 without leading zeros",
        )
    return value


def assert_accepted_at(value: object) -> str:
    return assert_timestamp(value)


def acceptance_digest_material(
    *,
    accepted_at: str,
    event_digest: str,
    sequence_token: str,
) -> dict[str, str]:
    """Exact sealed §8.3 material."""
    return {
        "accepted_at": assert_accepted_at(accepted_at),
        "event_digest": assert_sha256_hex(
            event_digest, detail="event_digest must be 64 lowercase hex"
        ),
        "sequence_token": assert_sequence_token(sequence_token),
    }


def compute_acceptance_digest(
    accepted_at: str,
    event_digest: str,
    sequence_token: str,
) -> str:
    """Pure acceptance digest; does not allocate tokens or read a clock."""
    material = acceptance_digest_material(
        accepted_at=accepted_at,
        event_digest=event_digest,
        sequence_token=sequence_token,
    )
    return sha256_hex(canonicalize(material))


def digests_for_candidate_fields(
    candidate: CandidateEvent,
) -> tuple[str, Identifier, str]:
    """Compute (payload_digest, event_id, event_digest) from candidate fields."""
    pd = compute_payload_digest(dict(candidate.payload))
    eid = compute_event_id(
        attempt_id=candidate.attempt_id,
        classification=candidate.classification,
        envelope_schema=candidate.envelope_schema,
        ledger_id=candidate.ledger_id,
        lineage_gap=candidate.lineage_gap,
        operation=candidate.operation,
        parents=candidate.parents,
        payload_digest=pd,
        recording_mode=candidate.recording_mode,
        stream_id=candidate.stream_id,
    )
    ed = compute_event_digest(
        actor_id=candidate.actor_id,
        attempt_id=candidate.attempt_id,
        classification=candidate.classification,
        correlation=None if candidate.correlation is None else dict(candidate.correlation),
        envelope_schema=candidate.envelope_schema,
        event_id=eid,
        ledger_id=candidate.ledger_id,
        lineage_gap=candidate.lineage_gap,
        metadata=dict(candidate.metadata),
        occurred_at=candidate.occurred_at,
        operation=candidate.operation,
        parents=candidate.parents,
        payload=dict(candidate.payload),
        payload_digest=pd,
        recording_mode=candidate.recording_mode,
        stream_id=candidate.stream_id,
        subject_id=candidate.subject_id,
    )
    return pd, eid, ed
