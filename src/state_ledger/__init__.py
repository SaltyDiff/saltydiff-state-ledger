"""State Ledger — public surface (Slice 5)."""

from state_ledger.api import StateLedger
from state_ledger.canonical import assert_timestamp, canonicalize, loads_strict, value_depth
from state_ledger.digest import (
    compute_acceptance_digest,
    compute_event_digest,
    compute_event_id,
    compute_payload_digest,
    event_digest_material,
    event_id_material,
)
from state_ledger.errors import ErrorCode, LedgerError
from state_ledger.ids import assert_id
from state_ledger.replay import ReplayMode
from state_ledger.storage import default_utc_clock
from state_ledger.storage.memory import MemoryStorage
from state_ledger.storage.sqlite import SqliteStorage
from state_ledger.types import (
    ENVELOPE_SCHEMA_V1,
    AcceptanceDigestInput,
    AcceptedEvent,
    AppendResult,
    CandidateEvent,
    Identifier,
    JSONValue,
    Ledger,
    Stream,
    ValidatedCandidate,
)
from state_ledger.validate import (
    candidate_from_json,
    validate_candidate,
    validate_candidate_shape,
    verify_candidate_digests,
)

__all__ = [
    "ENVELOPE_SCHEMA_V1",
    "AcceptanceDigestInput",
    "AcceptedEvent",
    "AppendResult",
    "CandidateEvent",
    "ErrorCode",
    "Identifier",
    "JSONValue",
    "Ledger",
    "LedgerError",
    "MemoryStorage",
    "ReplayMode",
    "SqliteStorage",
    "StateLedger",
    "Stream",
    "ValidatedCandidate",
    "assert_id",
    "assert_timestamp",
    "candidate_from_json",
    "canonicalize",
    "compute_acceptance_digest",
    "compute_event_digest",
    "compute_event_id",
    "compute_payload_digest",
    "default_utc_clock",
    "event_digest_material",
    "event_id_material",
    "loads_strict",
    "validate_candidate",
    "validate_candidate_shape",
    "verify_candidate_digests",
    "value_depth",
]

__version__ = "0.1.0a1"
