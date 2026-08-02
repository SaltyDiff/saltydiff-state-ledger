"""Gold-preparation: root contract authority, pointer path, and version."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import state_ledger
from state_ledger import (
    ENVELOPE_SCHEMA_V1,
    ErrorCode,
    LedgerError,
    MemoryStorage,
    ReplayMode,
    StateLedger,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_package_version_is_0_1_0() -> None:
    assert state_ledger.__version__ == "0.1.0"
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', pyproject, re.M)
    assert match is not None
    assert match.group(1) == "0.1.0"


def test_root_contract_is_sole_authority() -> None:
    contract = REPO_ROOT / "CONTRACT.md"
    assert contract.is_file()
    text = contract.read_text(encoding="utf-8")
    assert "sole normative authority" in text
    assert "Internal module paths are non-contractual" in text
    assert "v0.1.0-GOLD" in text
    assert "create_ledger" in text
    assert "create_stream" in text
    assert "MemoryStorage" in text
    assert "SqliteStorage" in text
    assert "CREATION_CONFLICT" in text
    assert "REPLAY_MODE_UNSUPPORTED" in text
    assert "EVENT_NOT_FOUND" in text
    assert "Package version:** `0.1.0`" in text or "package version for this sealed surface is `0.1.0`" in text


def test_legacy_contract_path_is_pointer_only() -> None:
    pointer = REPO_ROOT / "docs" / "CONTRACT_v0.1.md"
    text = pointer.read_text(encoding="utf-8")
    compact = " ".join(text.lower().split())
    assert "../CONTRACT.md" in text
    assert "historical link compatibility" in compact
    assert "must not be treated as an independent" in compact
    # Must not retain a second full normative copy.
    assert "event_id_material" not in text
    assert "Deterministic errors" not in text
    assert len(text) < 1200


def test_public_facade_methods_exist() -> None:
    for name in (
        "create_ledger",
        "create_stream",
        "append",
        "get_event",
        "list_children",
        "tips",
        "replay",
    ):
        assert callable(getattr(StateLedger, name))


def test_documented_creation_conflict_still_matches() -> None:
    sl = StateLedger(MemoryStorage())
    sl.create_ledger("led:a", [ENVELOPE_SCHEMA_V1])
    with pytest.raises(LedgerError) as ei:
        sl.create_ledger("led:a", ["state-ledger-envelope-v9"])
    assert ei.value.code == ErrorCode.CREATION_CONFLICT

    sl.create_stream("led:a", "str:a", "sub:a")
    with pytest.raises(LedgerError) as ei2:
        sl.create_stream("led:a", "str:a", "sub:other")
    assert ei2.value.code == ErrorCode.CREATION_CONFLICT


def test_documented_replay_errors_still_match() -> None:
    sl = StateLedger(MemoryStorage())
    sl.create_ledger("led:a", [ENVELOPE_SCHEMA_V1])
    sl.create_stream("led:a", "str:a", "sub:a")
    with pytest.raises(LedgerError) as ei:
        sl.replay("led:a", "str:a", "not-a-mode")
    assert ei.value.code == ErrorCode.REPLAY_MODE_UNSUPPORTED

    with pytest.raises(LedgerError) as ei2:
        sl.replay(
            "led:a",
            "str:a",
            ReplayMode.ANCESTORS,
            event_id="evt:" + "0" * 64,
        )
    assert ei2.value.code == ErrorCode.EVENT_NOT_FOUND
