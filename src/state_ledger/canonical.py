"""Owned deterministic canonical JSON (sealed State Ledger v0.1).

Depth-counting rule
-------------------
Depth measures **container nesting only**:

* Scalars (``null``, ``bool``, ``int``, ``str``) have depth ``0``.
* An array or object has depth ``1 + max(child depths)``, or ``1`` when empty.

Therefore a chain of ``N`` nested arrays has depth ``N``. Depth ``32`` is
accepted; depth ``33`` raises ``LIMIT_EXCEEDED``.

Object-key ordering rule
------------------------
Object keys are ordered by **Unicode code-point lexicographic order** of the
key strings (equivalent to sorting UTF-8–decoded Unicode scalars). This matches
the sealed contract wording "UTF-8 codepoint order". Ordering is applied by
``sorted(keys)`` on Python ``str`` values after keys are verified to be
``str``; it is not delegated to ``json.dumps(..., sort_keys=True)`` for the
normative encoder path.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any

from state_ledger.errors import ErrorCode, LedgerError
from state_ledger.types import JSONValue

DEFAULT_MAX_DEPTH = 32

# Sealed integer range: [-(2^53)+1, (2^53)-1]
_INT_MIN = -(2**53) + 1
_INT_MAX = (2**53) - 1

_TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")


def is_timestamp_string(value: str) -> bool:
    """Return True if ``value`` matches the sealed timestamp shape."""
    return _TIMESTAMP_RE.fullmatch(value) is not None


def assert_timestamp(value: object) -> str:
    """Validate sealed timestamp syntax and real UTC calendar components.

    Returns the exact input string unchanged when valid.
    """
    if not isinstance(value, str) or not is_timestamp_string(value):
        raise LedgerError(ErrorCode.MALFORMED, detail="timestamp syntax")
    from datetime import datetime, timezone

    try:
        dt = datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ").replace(
            tzinfo=timezone.utc
        )
    except ValueError as exc:
        raise LedgerError(ErrorCode.MALFORMED, detail="timestamp calendar") from exc
    millis = dt.microsecond // 1000
    normalized = (
        f"{dt.year:04d}-{dt.month:02d}-{dt.day:02d}"
        f"T{dt.hour:02d}:{dt.minute:02d}:{dt.second:02d}.{millis:03d}Z"
    )
    if normalized != value:
        raise LedgerError(ErrorCode.MALFORMED, detail="timestamp normalization")
    return value


def value_depth(value: Any) -> int:
    """Return nesting depth per the module depth-counting rule."""
    if isinstance(value, dict):
        if not value:
            return 1
        return 1 + max(value_depth(v) for v in value.values())
    if isinstance(value, list):
        if not value:
            return 1
        return 1 + max(value_depth(v) for v in value)
    return 0


def _encode_string(s: str) -> str:
    """JSON string content with JCS-stable escaping (quotes, backslash, controls)."""
    parts: list[str] = ['"']
    for ch in s:
        o = ord(ch)
        if ch == '"':
            parts.append('\\"')
        elif ch == "\\":
            parts.append("\\\\")
        elif o < 0x20:
            parts.append(f"\\u{o:04x}")
        elif 0xD800 <= o <= 0xDFFF:
            # Lone UTF-16 surrogate code points are forbidden.
            raise LedgerError(
                ErrorCode.UNSUPPORTED_VALUE,
                detail="lone UTF-16 surrogate in string",
            )
        else:
            parts.append(ch)
    parts.append('"')
    return "".join(parts)


def _emit(value: Any, *, depth_limit: int) -> str:
    # bool before int — bool subclasses int in Python.
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        if value < _INT_MIN or value > _INT_MAX:
            raise LedgerError(
                ErrorCode.LIMIT_EXCEEDED,
                detail="integer outside sealed range",
            )
        return str(value)
    if isinstance(value, float):
        raise LedgerError(
            ErrorCode.UNSUPPORTED_VALUE,
            detail="float values are rejected",
        )
    if isinstance(value, str):
        return _encode_string(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        raise LedgerError(
            ErrorCode.UNSUPPORTED_VALUE,
            detail="bytes-like values are rejected",
        )
    if isinstance(value, dict):
        if value_depth(value) > depth_limit:
            raise LedgerError(
                ErrorCode.LIMIT_EXCEEDED,
                detail=f"depth exceeds {depth_limit}",
            )
        keys = list(value.keys())
        for k in keys:
            if not isinstance(k, str):
                raise LedgerError(
                    ErrorCode.UNSUPPORTED_VALUE,
                    detail="object keys must be strings",
                )
        # Unicode code-point lexicographic order (sealed contract).
        ordered = sorted(keys)
        chunks: list[str] = []
        for k in ordered:
            chunks.append(_encode_string(k) + ":" + _emit(value[k], depth_limit=depth_limit))
        return "{" + ",".join(chunks) + "}"
    if isinstance(value, list):
        if value_depth(value) > depth_limit:
            raise LedgerError(
                ErrorCode.LIMIT_EXCEEDED,
                detail=f"depth exceeds {depth_limit}",
            )
        return "[" + ",".join(_emit(v, depth_limit=depth_limit) for v in value) + "]"
    raise LedgerError(
        ErrorCode.UNSUPPORTED_VALUE,
        detail=f"unsupported Python type: {type(value).__name__}",
    )


def canonicalize(
    value: Any,
    *,
    max_depth: int = DEFAULT_MAX_DEPTH,
    max_bytes: int | None = None,
) -> bytes:
    """Return canonical UTF-8 JSON bytes for an accepted value domain.

    Rejects floats (including integral floats), NaN/Infinity, bytes, unsupported
    objects, out-of-range integers, lone surrogates, depth beyond ``max_depth``,
    and output larger than ``max_bytes`` when that limit is provided.
    """
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        raise LedgerError(
            ErrorCode.UNSUPPORTED_VALUE,
            detail="NaN and Infinity are rejected",
        )
    if value_depth(value) > max_depth:
        raise LedgerError(
            ErrorCode.LIMIT_EXCEEDED,
            detail=f"depth exceeds {max_depth}",
        )
    text = _emit(value, depth_limit=max_depth)
    out = text.encode("utf-8")
    if max_bytes is not None and len(out) > max_bytes:
        raise LedgerError(
            ErrorCode.LIMIT_EXCEEDED,
            detail="canonical byte length exceeds max_bytes",
        )
    return out


def _reject_float(value: Any) -> Any:
    raise LedgerError(
        ErrorCode.UNSUPPORTED_VALUE,
        detail="JSON numbers with fraction or exponent are rejected",
    )


def _reject_constant(name: str) -> Any:
    raise LedgerError(
        ErrorCode.UNSUPPORTED_VALUE,
        detail=f"JSON constant {name!r} is rejected",
    )


def _object_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, val in pairs:
        if key in out:
            raise LedgerError(
                ErrorCode.MALFORMED,
                detail="duplicate object key",
            )
        out[key] = val
    return out


def loads_strict(text: str | bytes) -> JSONValue:
    """Parse JSON text into the accepted value domain.

    Rejects duplicate keys, floats, NaN, Infinity, and malformed JSON.
    """
    if isinstance(text, bytes):
        try:
            text = text.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise LedgerError(ErrorCode.MALFORMED, detail="invalid UTF-8") from exc
    if not isinstance(text, str):
        raise LedgerError(ErrorCode.MALFORMED, detail="JSON text must be str or bytes")
    try:
        value = json.loads(
            text,
            parse_float=_reject_float,
            parse_constant=_reject_constant,
            object_pairs_hook=_object_pairs,
        )
    except LedgerError:
        raise
    except json.JSONDecodeError as exc:
        raise LedgerError(ErrorCode.MALFORMED, detail="malformed JSON") from exc
    # json.loads may still produce int/bool/None/str/list/dict only with our hooks.
    return value  # type: ignore[no-any-return]
