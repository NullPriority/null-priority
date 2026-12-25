"""Shared binder factory for op-guarded P2 source-field effect wrappers."""

from __future__ import annotations

from collections.abc import Callable, Container, Mapping
from typing import Any


def make_p2_effect_binder(
    ops: Container[Any],
    bind_fields: Callable[[Any, Mapping[str, Any], Any], tuple[Any, ...]],
) -> Callable[[Any, Any, Mapping[str, Any]], dict[str, Any] | None]:
    """Return a binder that checks ``op in ops`` and returns bound source fields."""

    def _bind_effect(
        host: Any,
        item: Any,
        raw_effect: Mapping[str, Any],
    ) -> dict[str, Any] | None:
        op = raw_effect.get("op")
        if op not in ops:
            return None
        *_, bound = bind_fields(item, raw_effect, op)
        return bound

    return _bind_effect
