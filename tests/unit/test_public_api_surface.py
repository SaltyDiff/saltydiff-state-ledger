"""Public API surface checks for sealed non-goals (no mutation API)."""

from __future__ import annotations

import pytest

from state_ledger import StateLedger


@pytest.mark.parametrize(
    "name",
    [
        "update",
        "delete",
        "remove",
        "mutate",
        "set_event",
        "overwrite",
        "patch",
    ],
)
def test_state_ledger_has_no_mutation_methods(name: str) -> None:
    assert not hasattr(StateLedger, name)
