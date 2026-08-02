"""Golden vectors for identity and digest computation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from state_ledger import (
    ErrorCode,
    LedgerError,
    candidate_from_json,
    compute_acceptance_digest,
    compute_event_digest,
    compute_event_id,
    compute_payload_digest,
)

VECTOR_DIR = (
    Path(__file__).resolve().parents[2]
    / "conformance"
    / "vectors"
    / "identity_digest"
)
MANIFEST = VECTOR_DIR / "manifest.json"


def _cases() -> list[dict]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("case", _cases(), ids=lambda c: c["id"])
def test_identity_digest_vector(case: dict) -> None:
    action = case["action"]
    if action == "payload_digest":
        assert compute_payload_digest(case["payload"]) == case["expect_digest"]
        return
    if action == "event_id":
        material = case["material"]
        eid = compute_event_id(**material)
        assert eid == case["expect_event_id"]
        alt = dict(material)
        alt["parents"] = case["parents_alternate_order"]
        assert compute_event_id(**alt) == case["expect_event_id"]
        return
    if action == "event_digest":
        assert compute_event_digest(**case["fields"]) == case["expect_digest"]
        return
    if action == "acceptance_digest":
        assert (
            compute_acceptance_digest(
                case["accepted_at"],
                case["event_digest"],
                case["sequence_token"],
            )
            == case["expect_digest"]
        )
        return
    if action == "event_id_pair":
        assert compute_event_id(**case["gap"]) == case["expect_gap_event_id"]
        assert compute_event_id(**case["root"]) == case["expect_root_event_id"]
        assert case["expect_gap_event_id"] != case["expect_root_event_id"]
        return
    if action == "validate_candidate_file":
        text = (VECTOR_DIR / case["path"]).read_text(encoding="utf-8")
        candidate_from_json(text)
        return
    if action == "validate_candidate_file_error":
        text = (VECTOR_DIR / case["path"]).read_text(encoding="utf-8")
        with pytest.raises(LedgerError) as ei:
            candidate_from_json(text)
        assert ei.value.code == ErrorCode(case["expect_error"])
        assert ei.value.message == case["expect_message"]
        return
    raise AssertionError(f"unknown action {action}")
