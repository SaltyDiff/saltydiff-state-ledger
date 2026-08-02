"""Append orchestration (storage-independent validation + adapter atomic section).

Implementation split vs sealed append order
-------------------------------------------
Sealed contract lists schema_policy among early append checks. Slice 2
``validate_candidate`` is storage-independent and runs first (shape + digests).

After digests verify, ``Storage.append_candidate`` atomically:

5. ledger exists
6. envelope_schema ∈ ledger.schema_policy
7. stream ``(ledger_id, stream_id)`` exists
8. subject_id match
9. parent re-check (same stream / elsewhere / missing)
10. duplicate vs IDENTITY_CONFLICT
11–14. sequence_token, accepted_at, acceptance_digest, persist
15. return accepted | duplicate

Errors use the existing ``LedgerError`` vocabulary (no parallel error system).
"""

from __future__ import annotations

from typing import Any, Mapping

from state_ledger.storage import Clock, Storage
from state_ledger.types import AppendResult, CandidateEvent
from state_ledger.validate import validate_candidate


def append(
    storage: Storage,
    candidate: Mapping[str, Any] | CandidateEvent,
    *,
    clock: Clock | None = None,
) -> AppendResult:
    """Validate candidate then append atomically via ``storage``."""
    validated = validate_candidate(candidate)
    return storage.append_candidate(validated.candidate, clock=clock)
