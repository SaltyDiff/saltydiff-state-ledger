"""Golden-vector conformance for canonicalization and strict JSON loading."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from state_ledger import ErrorCode, LedgerError, canonicalize, loads_strict

VECTOR_DIR = (
    Path(__file__).resolve().parents[2] / "conformance" / "vectors" / "canonical"
)
MANIFEST = VECTOR_DIR / "manifest.json"


def _load_manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def _json_text(case: dict) -> str:
    if "json_text" in case:
        return case["json_text"]
    path = VECTOR_DIR / case["json_text_file"]
    return path.read_text(encoding="utf-8").strip()


def _expect_bytes(case: dict) -> bytes:
    if "expect_canonical_utf8" in case:
        return case["expect_canonical_utf8"].encode("utf-8")
    path = VECTOR_DIR / case["expect_canonical_file"]
    # Files may include a trailing newline for VCS; canonical form has none.
    return path.read_text(encoding="utf-8").strip().encode("utf-8")


@pytest.mark.parametrize(
    "case",
    _load_manifest()["cases"],
    ids=lambda c: c["id"],
)
def test_canonical_vector(case: dict) -> None:
    action = case["action"]
    if "expect_error" in case:
        code = ErrorCode(case["expect_error"])
        with pytest.raises(LedgerError) as ei:
            if action == "loads_strict":
                loads_strict(_json_text(case))
            elif action in {"canonicalize_json", "roundtrip"}:
                value = loads_strict(_json_text(case))
                canonicalize(value, max_bytes=case.get("max_bytes"))
            else:
                raise AssertionError(f"unknown action {action}")
        assert ei.value.code == code
        return

    # Accept paths
    text = _json_text(case)
    value = loads_strict(text)
    actual = canonicalize(value, max_bytes=case.get("max_bytes"))
    expected = _expect_bytes(case)
    assert actual == expected
    # Idempotent re-canonicalization of reparsed output
    assert canonicalize(loads_strict(actual)) == expected
