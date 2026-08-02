"""Deterministic ledger error vocabulary."""

from __future__ import annotations

from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    """Closed error codes from the sealed v0.1 contract.

    Slice 1 exercises a subset. Additional sealed codes are listed so later
    slices can adopt them without redesigning the error surface.
    """

    SCHEMA_UNSUPPORTED = "SCHEMA_UNSUPPORTED"
    MALFORMED = "MALFORMED"
    UNSUPPORTED_VALUE = "UNSUPPORTED_VALUE"
    LIMIT_EXCEEDED = "LIMIT_EXCEEDED"
    DIGEST_MISMATCH = "DIGEST_MISMATCH"
    IDENTITY_MISMATCH = "IDENTITY_MISMATCH"
    IDENTITY_CONFLICT = "IDENTITY_CONFLICT"
    PARENT_MISSING = "PARENT_MISSING"
    PARENT_INVALID = "PARENT_INVALID"
    SUBJECT_MISMATCH = "SUBJECT_MISMATCH"
    STREAM_NOT_FOUND = "STREAM_NOT_FOUND"
    LEDGER_NOT_FOUND = "LEDGER_NOT_FOUND"
    MUTATION_FORBIDDEN = "MUTATION_FORBIDDEN"
    UNAUTHORIZED = "UNAUTHORIZED"
    INTERNAL = "INTERNAL"
    CREATION_CONFLICT = "CREATION_CONFLICT"
    REPLAY_MODE_UNSUPPORTED = "REPLAY_MODE_UNSUPPORTED"
    EVENT_NOT_FOUND = "EVENT_NOT_FOUND"


# Stable messages keyed by code (do not include variable detail).
_STABLE_MESSAGES: dict[ErrorCode, str] = {
    ErrorCode.SCHEMA_UNSUPPORTED: "unsupported envelope schema",
    ErrorCode.MALFORMED: "malformed value",
    ErrorCode.UNSUPPORTED_VALUE: "unsupported value",
    ErrorCode.LIMIT_EXCEEDED: "resource limit exceeded",
    ErrorCode.DIGEST_MISMATCH: "digest mismatch",
    ErrorCode.IDENTITY_MISMATCH: "event identity mismatch",
    ErrorCode.IDENTITY_CONFLICT: "event identity conflict",
    ErrorCode.PARENT_MISSING: "parent event missing",
    ErrorCode.PARENT_INVALID: "parent reference invalid",
    ErrorCode.SUBJECT_MISMATCH: "subject mismatch",
    ErrorCode.STREAM_NOT_FOUND: "stream not found",
    ErrorCode.LEDGER_NOT_FOUND: "ledger not found",
    ErrorCode.MUTATION_FORBIDDEN: "mutation forbidden",
    ErrorCode.UNAUTHORIZED: "unauthorized",
    ErrorCode.INTERNAL: "internal error",
    ErrorCode.CREATION_CONFLICT: "creation conflict",
    ErrorCode.REPLAY_MODE_UNSUPPORTED: "replay mode unsupported",
    ErrorCode.EVENT_NOT_FOUND: "event not found",
}


class LedgerError(Exception):
    """Fail-closed ledger error with a stable code and message.

    ``detail`` is optional and non-authoritative; it must not be treated as
    part of the stable public message.
    """

    def __init__(
        self,
        code: ErrorCode | str,
        *,
        detail: Any | None = None,
        message: str | None = None,
    ) -> None:
        self.code = ErrorCode(code)
        self.message = message if message is not None else _STABLE_MESSAGES[self.code]
        self.detail = detail
        super().__init__(self.message)

    def __repr__(self) -> str:
        return f"LedgerError(code={self.code!r}, message={self.message!r})"
