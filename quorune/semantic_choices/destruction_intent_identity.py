from __future__ import annotations

"""Typed Python intent identities consumed through native codec adapters."""

from typing import Any, Mapping

from ..native_rules import native
from ..semantic_runtime.intents import DestroyPermanentIntent, DestroyPermanentSetIntent, DestroyPermanentTargetsIntent


DESTRUCTION_INTENT_TYPES = (DestroyPermanentIntent, DestroyPermanentSetIntent, DestroyPermanentTargetsIntent)
_rules = native.DestructionIntents


def destruction_intent_identity(intent: Any) -> tuple[str, dict[str, Any]]:
    from ..affected_permanents import BoundCreatureSet, replacement_set_identity

    kind, fields = _rules.identity(intent)
    if isinstance(intent, DestroyPermanentSetIntent) and isinstance(intent.spec, BoundCreatureSet):
        fields = {**fields, "spec": replacement_set_identity(intent.spec)}
    return kind, fields


def validate_destruction_intent_identity(kind: str, value: Mapping[str, Any]) -> dict[str, Any]:
    if kind == "destroy_permanent_set" and isinstance(value, Mapping):
        from ..affected_permanents import AffectedPermanentSetError, split_replacement_set_identity
        from .model import SemanticChoiceError

        try:
            ordinary, membership = split_replacement_set_identity(value.get("spec"))
        except AffectedPermanentSetError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if membership:
            checked = _rules.validate_identity(kind, {**value, "spec": ordinary})
            if (not checked.get("source_ref") or checked.get("regeneration_prohibited")
                    or checked.get("followup") or checked.get("ordered_exclusion")
                    or checked.get("excluded_created_tokens")):
                raise SemanticChoiceError("Changed sector destruction")
            return {**checked, "spec": {**checked["spec"], **membership}}
    return _rules.validate_identity(kind, value)
