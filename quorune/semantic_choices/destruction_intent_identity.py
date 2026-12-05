from __future__ import annotations

"""Typed Python intent identities consumed through native codec adapters."""

from typing import Any, Mapping

from ..native_rules import native
from ..semantic_runtime.intents import DestroyPermanentIntent, DestroyPermanentSetIntent, DestroyPermanentTargetsIntent


DESTRUCTION_INTENT_TYPES = (DestroyPermanentIntent, DestroyPermanentSetIntent, DestroyPermanentTargetsIntent)
_rules = native.DestructionIntents


def destruction_intent_identity(intent: Any) -> tuple[str, dict[str, Any]]:
    return _rules.identity(intent)


def validate_destruction_intent_identity(kind: str, value: Mapping[str, Any]) -> dict[str, Any]:
    return _rules.validate_identity(kind, value)
