"""Public type aliases for Slice 1."""

from __future__ import annotations

from typing import TypeAlias

# Canonical JSON value domain accepted by canonicalize().
JSONScalar: TypeAlias = None | bool | int | str
JSONValue: TypeAlias = JSONScalar | list["JSONValue"] | dict[str, "JSONValue"]

# Identifier string matching the sealed id syntax (validated via assert_id).
Identifier: TypeAlias = str
