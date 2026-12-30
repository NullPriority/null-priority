"""Neutral compiler templates for self-mutation library exile-until-permanent triggers.

Matches strictly on normalized binding shape and printed body text:
1. ``exile cards from the top of your library until you exile a nonland permanent
   card. Put that card onto the battlefield or into your hand.``
2. ``exile cards from the top of your library until you exile X permanent cards,
   where X is the number of times this creature has mutated. Put those permanent
   cards onto the battlefield.``

Zero card-name, set, collector-number, or Oracle-ID dispatch.
"""

from __future__ import annotations

from typing import Any

from ..rules.mutate_exile_until_permanent import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    EVENT,
    NONLAND_PUT_OR_HAND_DEPS,
    NONLAND_PUT_OR_HAND_OP,
    NONLAND_PUT_OR_HAND_TEMPLATE,
    OPS,
    X_PERMANENTS_BATTLEFIELD_DEPS,
    X_PERMANENTS_BATTLEFIELD_OP,
    X_PERMANENTS_BATTLEFIELD_TEMPLATE,
    mutate_exile_until_permanent_node_capabilities,
    nonland_put_or_hand_effect,
    x_permanents_battlefield_effect,
)
from . import regex_working_set as re
from .dependency_gate import DependencyGate, explicit_capabilities_gate
from .effect_template_result import CompiledEffectTemplate
from .oracle_source_text import without_parenthetical_reminder


_NONLAND_PUT_OR_HAND_RE = re.compile(
    r"exile cards from the top of your library until you exile a nonland permanent card\. "
    r"put that card onto the battlefield or into your hand\.?",
    re.IGNORECASE,
)

_X_PERMANENTS_BATTLEFIELD_RE = re.compile(
    r"exile cards from the top of your library until you exile X permanent cards, "
    r"where X is the number of times this creature has mutated\. "
    r"put those permanent cards onto the battlefield\.?",
    re.IGNORECASE,
)


def _normalize_body(text: str) -> str:
    cleaned = without_parenthetical_reminder(text).replace("\u2019", "'")
    return " ".join(cleaned.strip().split())


def mutate_exile_until_permanent_body(body: str) -> CompiledEffectTemplate | None:
    """Match either printed self-mutation exile-until-permanent trigger body."""
    if type(body) is not str:
        return None
    normalized = _normalize_body(body)
    if not normalized:
        return None
    if _NONLAND_PUT_OR_HAND_RE.fullmatch(normalized) is not None:
        return (
            NONLAND_PUT_OR_HAND_TEMPLATE,
            (nonland_put_or_hand_effect(),),
            None,
            CORE_MECHANICS,
        )
    if _X_PERMANENTS_BATTLEFIELD_RE.fullmatch(normalized) is not None:
        return (
            X_PERMANENTS_BATTLEFIELD_TEMPLATE,
            (x_permanents_battlefield_effect(),),
            None,
            CORE_MECHANICS,
        )
    return None


def mutate_exile_until_permanent_trigger_template(
    binding: object,
    body: str,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Match a trigger binding and body for ``trigger_result_templates._binding_early_event_result``."""
    event = getattr(getattr(binding, "event", None), "value", None)
    active_zone = getattr(binding, "active_zone", None)
    if event != EVENT or active_zone != ACTIVE_ZONE:
        return None
    if getattr(binding, "event_condition", None) is not None:
        return None
    if getattr(binding, "public_state_condition", None) is not None:
        return None
    tpl = mutate_exile_until_permanent_body(body)
    if tpl is None:
        return None
    return tpl, False


def mutate_exile_until_permanent_gate(**scope: Any):
    """Return the trusted-capability gate for matching self-mutation exile effects."""
    effects = tuple(scope.get("effects") or ())
    if not any(isinstance(e, dict) and e.get("op") in OPS for e in effects):
        return None
    required = mutate_exile_until_permanent_node_capabilities(
        effects=effects,
        target_schema=scope.get("target_schema"),
        mechanic_ids=scope.get("mechanics") or (),
        active_zone=scope.get("active_zone"),
        event=scope.get("event"),
        event_condition=scope.get("event_condition"),
        cost_schema=scope.get("cost_schema"),
    )
    if not required:
        op = effects[0].get("op") if effects and isinstance(effects[0], dict) else None
        fallback = (
            X_PERMANENTS_BATTLEFIELD_DEPS
            if op == X_PERMANENTS_BATTLEFIELD_OP
            else NONLAND_PUT_OR_HAND_DEPS
        )
        return DependencyGate(blockers=tuple(f"capability:{cap}" for cap in fallback))
    return explicit_capabilities_gate(
        required,
        capability_registry=scope["capability_registry"],
        capability_profile=scope["capability_profile"],
    )


__all__ = (
    "mutate_exile_until_permanent_body",
    "mutate_exile_until_permanent_gate",
    "mutate_exile_until_permanent_trigger_template",
)
