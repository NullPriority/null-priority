"""Shared pure helpers for semantic-choice row projection and option fingerprinting."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import hashlib
from typing import Any

from ..replacement.immutable import thaw_value
from ..util import stable_json


def options_fingerprint(options: Sequence[Mapping[str, Any]]) -> str:
    return hashlib.sha256(
        stable_json([thaw_value(option) for option in options]).encode()
    ).hexdigest()


def card_ref_name_rows(rows: Iterable[Any]) -> list[dict[str, str]]:
    return [{"id": row.ref, "name": row.printed_name} for row in rows]


def is_creature_choice_row(row: Any) -> bool:
    return "creature" in {str(t).casefold() for t in row.types}
