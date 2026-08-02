"""Identifier syntax validation (sealed v0.1)."""

from __future__ import annotations

import re

from state_ledger.errors import ErrorCode, LedgerError

# Sealed pattern: namespace + colon + 1..128 body chars.
_ID_RE = re.compile(r"^[a-z][a-z0-9_]*:[a-zA-Z0-9._~-]{1,128}$")


def assert_id(value: object) -> str:
    """Return ``value`` if it is a valid identifier string.

    Accepts only ``str``. Invalid type or syntax raises ``LedgerError`` with
    ``MALFORMED``. Does not compute or hash event identities.
    """
    if not isinstance(value, str):
        raise LedgerError(ErrorCode.MALFORMED, detail="identifier must be str")
    if _ID_RE.fullmatch(value) is None:
        raise LedgerError(ErrorCode.MALFORMED, detail="identifier syntax invalid")
    return value
