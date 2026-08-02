"""Public types for State Ledger v0.1 (through Slice 2)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Mapping, Sequence, TypeAlias

# Canonical JSON value domain accepted by canonicalize().
JSONScalar: TypeAlias = None | bool | int | str
JSONValue: TypeAlias = JSONScalar | list["JSONValue"] | dict[str, "JSONValue"]

# Identifier string matching the sealed id syntax (validated via assert_id).
Identifier: TypeAlias = str

Classification: TypeAlias = Literal["observed", "command", "inferred"]
RecordingMode: TypeAlias = Literal["native", "imported"]

ENVELOPE_SCHEMA_V1 = "state-ledger-envelope-v1"

CANDIDATE_FIELD_NAMES: frozenset[str] = frozenset(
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
    }
)


@dataclass(frozen=True, slots=True)
class CandidateEvent:
    """Caller-supplied event fields (sealed §6.1). No acceptance fields."""

    envelope_schema: str
    ledger_id: Identifier
    stream_id: Identifier
    event_id: Identifier
    event_digest: str
    parents: tuple[Identifier, ...]
    classification: Classification
    recording_mode: RecordingMode
    lineage_gap: bool
    operation: str
    attempt_id: Identifier
    actor_id: Identifier
    subject_id: Identifier
    occurred_at: str
    correlation: Mapping[str, str] | None
    payload: Mapping[str, JSONValue]
    payload_digest: str
    metadata: Mapping[str, JSONValue]


@dataclass(frozen=True, slots=True)
class AcceptanceDigestInput:
    """Pure inputs for acceptance_digest (ledger-assigned; not on CandidateEvent)."""

    accepted_at: str
    event_digest: str
    sequence_token: str


@dataclass(frozen=True, slots=True)
class ValidatedCandidate:
    """Candidate that passed structural validation and digest verification."""

    candidate: CandidateEvent
    # Parents as sorted for identity/digest materials (caller order preserved on candidate).
    sorted_parents: tuple[Identifier, ...]
