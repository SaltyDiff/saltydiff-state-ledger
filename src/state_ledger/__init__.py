"""State Ledger — Slice 1 public surface."""

from state_ledger.canonical import canonicalize, loads_strict, value_depth
from state_ledger.errors import ErrorCode, LedgerError
from state_ledger.ids import assert_id
from state_ledger.types import Identifier, JSONValue

__all__ = [
    "ErrorCode",
    "Identifier",
    "JSONValue",
    "LedgerError",
    "assert_id",
    "canonicalize",
    "loads_strict",
    "value_depth",
]

__version__ = "0.1.0a1"
