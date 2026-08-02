"""Unit tests for identifier validation."""

from __future__ import annotations

import pytest

from state_ledger import ErrorCode, LedgerError, assert_id


@pytest.mark.parametrize(
    "value",
    [
        "led:main",
        "str:a",
        "evt:" + "a" * 128,
        "act:user_1",
        "op:task.start",
        "att:try-1",
        "sub:subject.~_-",
    ],
)
def test_assert_id_accepts(value: str) -> None:
    assert assert_id(value) is value or assert_id(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "",
        "NoColon",
        ":missingns",
        "Led:badns",
        "led:",
        "led:" + "a" * 129,
        "led:bad char",
        "led:bad/char",
        123,
        None,
        b"led:main",
    ],
)
def test_assert_id_rejects(value: object) -> None:
    with pytest.raises(LedgerError) as ei:
        assert_id(value)  # type: ignore[arg-type]
    assert ei.value.code == ErrorCode.MALFORMED
