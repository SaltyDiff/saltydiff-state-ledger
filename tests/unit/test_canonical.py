"""Unit tests for owned canonicalization (Python-domain edge cases)."""

from __future__ import annotations

import math

import pytest

from state_ledger import ErrorCode, LedgerError, canonicalize, loads_strict, value_depth


def test_bool_before_int() -> None:
    assert canonicalize(True) == b"true"
    assert canonicalize(False) == b"false"
    # bool must not encode as 1/0
    assert canonicalize(True) != b"1"


def test_key_order_not_json_dumps_default() -> None:
    # Insertion order would keep b before a; canonical must sort.
    value = {"b": 1, "a": 2}
    assert canonicalize(value) == b'{"a":2,"b":1}'


def test_key_order_unicode_codepoint() -> None:
    # 'e' (U+0065) before 'é' (U+00E9)
    assert canonicalize({"é": 1, "e": 2}) == '{"e":2,"é":1}'.encode("utf-8")


def test_array_order_preserved() -> None:
    assert canonicalize([3, 1, 2]) == b"[3,1,2]"


def test_reject_python_float_categories() -> None:
    for value in (0.0, 1.0, -2.5, 1e2, math.nan, math.inf, -math.inf):
        with pytest.raises(LedgerError) as ei:
            canonicalize(value)
        assert ei.value.code == ErrorCode.UNSUPPORTED_VALUE


def test_reject_bytes() -> None:
    with pytest.raises(LedgerError) as ei:
        canonicalize(b"abc")
    assert ei.value.code == ErrorCode.UNSUPPORTED_VALUE


def test_reject_unsupported_object() -> None:
    with pytest.raises(LedgerError) as ei:
        canonicalize(object())
    assert ei.value.code == ErrorCode.UNSUPPORTED_VALUE


def test_reject_lone_surrogate() -> None:
    with pytest.raises(LedgerError) as ei:
        canonicalize("\ud800")
    assert ei.value.code == ErrorCode.UNSUPPORTED_VALUE


def test_depth_boundaries() -> None:
    assert value_depth(None) == 0
    assert value_depth([]) == 1
    assert value_depth([[]]) == 2

    d32: object = None
    for _ in range(32):
        d32 = [d32]
    assert value_depth(d32) == 32
    assert canonicalize(d32)  # accepted

    d33: object = None
    for _ in range(33):
        d33 = [d33]
    assert value_depth(d33) == 33
    with pytest.raises(LedgerError) as ei:
        canonicalize(d33)
    assert ei.value.code == ErrorCode.LIMIT_EXCEEDED


def test_loads_strict_rejects_duplicate_keys() -> None:
    with pytest.raises(LedgerError) as ei:
        loads_strict('{"a":1,"a":2}')
    assert ei.value.code == ErrorCode.MALFORMED


def test_no_insignificant_whitespace() -> None:
    assert canonicalize({"a": [1, 2]}) == b'{"a":[1,2]}'
