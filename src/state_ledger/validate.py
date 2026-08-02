"""Storage-independent candidate validation (sealed append steps without ledger state)."""

from __future__ import annotations

import re
from typing import Any, Mapping

from state_ledger.canonical import assert_timestamp, loads_strict
from state_ledger.digest import (
    compute_event_digest,
    compute_event_id,
    compute_payload_digest,
    sorted_parents,
)
from state_ledger.errors import ErrorCode, LedgerError
from state_ledger.ids import assert_id
from state_ledger.types import (
    CANDIDATE_FIELD_NAMES,
    ENVELOPE_SCHEMA_V1,
    CandidateEvent,
    ValidatedCandidate,
)

_OPERATION_RE = re.compile(r"^[a-zA-Z0-9._:-]{1,128}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_CLASSIFICATIONS = frozenset({"observed", "command", "inferred"})
_RECORDING_MODES = frozenset({"native", "imported"})
MAX_PARENTS = 16


def _require_mapping(value: object, *, detail: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise LedgerError(ErrorCode.MALFORMED, detail=detail)
    return value


def validate_candidate_shape(raw: Mapping[str, Any] | CandidateEvent) -> CandidateEvent:
    """Validate sealed §6.1 structure without digest verification or storage lookups.

    Ordering (stable precedence):
    1. exact field set / required presence
    2. envelope_schema
    3. identifiers
    4. operation
    5. classification / recording_mode / lineage_gap matrix rules
    6. parents shape (max, uniqueness, self-parent)
    7. correlation / payload / metadata types
    8. occurred_at
    9. digest field syntax (hex / id) without recomputation
    """
    if isinstance(raw, CandidateEvent):
        data: dict[str, Any] = {
            "envelope_schema": raw.envelope_schema,
            "ledger_id": raw.ledger_id,
            "stream_id": raw.stream_id,
            "event_id": raw.event_id,
            "event_digest": raw.event_digest,
            "parents": list(raw.parents),
            "classification": raw.classification,
            "recording_mode": raw.recording_mode,
            "lineage_gap": raw.lineage_gap,
            "operation": raw.operation,
            "attempt_id": raw.attempt_id,
            "actor_id": raw.actor_id,
            "subject_id": raw.subject_id,
            "occurred_at": raw.occurred_at,
            "correlation": None
            if raw.correlation is None
            else dict(raw.correlation),
            "payload": dict(raw.payload),
            "payload_digest": raw.payload_digest,
            "metadata": dict(raw.metadata),
        }
    else:
        if not isinstance(raw, dict):
            raise LedgerError(ErrorCode.MALFORMED, detail="candidate must be an object")
        keys = set(raw.keys())
        unknown = keys - CANDIDATE_FIELD_NAMES
        if unknown:
            raise LedgerError(
                ErrorCode.MALFORMED,
                detail=f"unknown fields: {sorted(unknown)}",
            )
        missing = CANDIDATE_FIELD_NAMES - keys
        if missing:
            raise LedgerError(
                ErrorCode.MALFORMED,
                detail=f"missing fields: {sorted(missing)}",
            )
        data = dict(raw)

    schema = data["envelope_schema"]
    if not isinstance(schema, str):
        raise LedgerError(ErrorCode.MALFORMED, detail="envelope_schema type")
    if schema != ENVELOPE_SCHEMA_V1:
        raise LedgerError(ErrorCode.SCHEMA_UNSUPPORTED)

    ledger_id = assert_id(data["ledger_id"])
    stream_id = assert_id(data["stream_id"])
    event_id = assert_id(data["event_id"])
    attempt_id = assert_id(data["attempt_id"])
    actor_id = assert_id(data["actor_id"])
    subject_id = assert_id(data["subject_id"])

    operation = data["operation"]
    if not isinstance(operation, str) or _OPERATION_RE.fullmatch(operation) is None:
        raise LedgerError(ErrorCode.MALFORMED, detail="operation")

    classification = data["classification"]
    if classification not in _CLASSIFICATIONS:
        raise LedgerError(ErrorCode.MALFORMED, detail="classification")
    recording_mode = data["recording_mode"]
    if recording_mode not in _RECORDING_MODES:
        raise LedgerError(ErrorCode.MALFORMED, detail="recording_mode")
    lineage_gap = data["lineage_gap"]
    if type(lineage_gap) is not bool:
        raise LedgerError(ErrorCode.MALFORMED, detail="lineage_gap must be bool")

    if recording_mode == "native" and lineage_gap is True:
        raise LedgerError(
            ErrorCode.MALFORMED,
            detail="native events cannot declare lineage_gap",
        )

    parents_raw = data["parents"]
    if not isinstance(parents_raw, (list, tuple)):
        raise LedgerError(ErrorCode.MALFORMED, detail="parents must be a sequence")
    if len(parents_raw) > MAX_PARENTS:
        raise LedgerError(ErrorCode.LIMIT_EXCEEDED, detail="parents max 16")

    parents_list: list[str] = []
    seen: set[str] = set()
    for p in parents_raw:
        pid = assert_id(p)
        if pid in seen:
            raise LedgerError(ErrorCode.PARENT_INVALID, detail="duplicate parent")
        if pid == event_id:
            raise LedgerError(ErrorCode.PARENT_INVALID, detail="self-parent")
        seen.add(pid)
        parents_list.append(pid)

    if recording_mode == "imported" and parents_list and lineage_gap is True:
        raise LedgerError(
            ErrorCode.MALFORMED,
            detail="imported parents_present cannot set lineage_gap",
        )

    correlation = data["correlation"]
    corr_map: dict[str, str] | None
    if correlation is None:
        corr_map = None
    else:
        corr_obj = _require_mapping(correlation, detail="correlation")
        if set(corr_obj.keys()) != {"system", "ref"}:
            raise LedgerError(
                ErrorCode.MALFORMED,
                detail="correlation keys",
            )
        if not isinstance(corr_obj["system"], str) or not isinstance(corr_obj["ref"], str):
            raise LedgerError(ErrorCode.MALFORMED, detail="correlation value types")
        corr_map = {"system": corr_obj["system"], "ref": corr_obj["ref"]}

    payload = _require_mapping(data["payload"], detail="payload must be an object")
    for k in payload:
        if not isinstance(k, str):
            raise LedgerError(ErrorCode.UNSUPPORTED_VALUE, detail="payload key type")
    metadata = _require_mapping(data["metadata"], detail="metadata must be an object")
    for k in metadata:
        if not isinstance(k, str):
            raise LedgerError(ErrorCode.UNSUPPORTED_VALUE, detail="metadata key type")

    occurred_at = assert_timestamp(data["occurred_at"])

    payload_digest = data["payload_digest"]
    if not isinstance(payload_digest, str) or _HEX64_RE.fullmatch(payload_digest) is None:
        raise LedgerError(ErrorCode.MALFORMED, detail="payload_digest syntax")
    event_digest = data["event_digest"]
    if not isinstance(event_digest, str) or _HEX64_RE.fullmatch(event_digest) is None:
        raise LedgerError(ErrorCode.MALFORMED, detail="event_digest syntax")

    return CandidateEvent(
        envelope_schema=schema,
        ledger_id=ledger_id,
        stream_id=stream_id,
        event_id=event_id,
        event_digest=event_digest,
        parents=tuple(parents_list),
        classification=classification,  # type: ignore[arg-type]
        recording_mode=recording_mode,  # type: ignore[arg-type]
        lineage_gap=lineage_gap,
        operation=operation,
        attempt_id=attempt_id,
        actor_id=actor_id,
        subject_id=subject_id,
        occurred_at=occurred_at,
        correlation=corr_map,
        payload=dict(payload),
        payload_digest=payload_digest,
        metadata=dict(metadata),
    )


def verify_candidate_digests(candidate: CandidateEvent) -> ValidatedCandidate:
    """Verify payload_digest, event_id, and event_digest against sealed materials."""
    expected_payload = compute_payload_digest(dict(candidate.payload))
    if candidate.payload_digest != expected_payload:
        raise LedgerError(
            ErrorCode.DIGEST_MISMATCH,
            detail="payload_digest",
        )

    expected_event_id = compute_event_id(
        attempt_id=candidate.attempt_id,
        classification=candidate.classification,
        envelope_schema=candidate.envelope_schema,
        ledger_id=candidate.ledger_id,
        lineage_gap=candidate.lineage_gap,
        operation=candidate.operation,
        parents=candidate.parents,
        payload_digest=expected_payload,
        recording_mode=candidate.recording_mode,
        stream_id=candidate.stream_id,
    )
    if candidate.event_id != expected_event_id:
        raise LedgerError(ErrorCode.IDENTITY_MISMATCH)

    expected_event_digest = compute_event_digest(
        actor_id=candidate.actor_id,
        attempt_id=candidate.attempt_id,
        classification=candidate.classification,
        correlation=None
        if candidate.correlation is None
        else dict(candidate.correlation),
        envelope_schema=candidate.envelope_schema,
        event_id=expected_event_id,
        ledger_id=candidate.ledger_id,
        lineage_gap=candidate.lineage_gap,
        metadata=dict(candidate.metadata),
        occurred_at=candidate.occurred_at,
        operation=candidate.operation,
        parents=candidate.parents,
        payload=dict(candidate.payload),
        payload_digest=expected_payload,
        recording_mode=candidate.recording_mode,
        stream_id=candidate.stream_id,
        subject_id=candidate.subject_id,
    )
    if candidate.event_digest != expected_event_digest:
        raise LedgerError(
            ErrorCode.DIGEST_MISMATCH,
            detail="event_digest",
        )

    return ValidatedCandidate(
        candidate=candidate,
        sorted_parents=tuple(sorted_parents(candidate.parents)),
    )


def validate_candidate(raw: Mapping[str, Any] | CandidateEvent) -> ValidatedCandidate:
    """Shape validation then digest verification (documented order)."""
    shaped = validate_candidate_shape(raw)
    return verify_candidate_digests(shaped)


def candidate_from_json(text: str | bytes) -> ValidatedCandidate:
    """Strict JSON → CandidateEvent with full validation."""
    value = loads_strict(text)
    if not isinstance(value, dict):
        raise LedgerError(ErrorCode.MALFORMED, detail="candidate JSON must be object")
    return validate_candidate(value)
