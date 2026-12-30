"""Neutral compiler templates for controlled countered-creature death delayed return.

Matches the exact wording:
  ``Whenever a creature you control with a +1/+1 counter on it dies, return that
    card to the battlefield under your control at the beginning of the next end step.``

Matches the live ``FixedCounterTriggerBinding`` shape produced by the compiler:
- ``event.value == "creature.dies"``
- ``public_active_zone == "battlefield"``
- ``variant == "qualified_public_zone_query"``
- ``public_condition == controlled_plus_one_counter_death_condition()``
- ``public_state_condition is None``
- ``public_capabilities == ("trigger.event.qualified_zone_change", "trigger.event.counter_qualified_zone_change")``

No card names, sets, collector numbers, or Oracle IDs appear in this module.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..replacement.immutable import thaw_value
from ..rules.countered_creature_dies_delayed_return import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    EVENT,
    FIELD,
    REUSED_DEPENDENCIES,
    TEMPLATE,
    VARIANT,
    controlled_plus_one_counter_death_condition,
    countered_death_return_effect,
    countered_death_return_node_capabilities,
)
from . import regex_working_set as re
from .dependency_gate import DependencyGate, explicit_capabilities_gate


CompiledEffectTemplate = tuple[
    str,
    tuple[dict[str, Any], ...],
    dict[str, Any] | None,
    tuple[str, ...],
]

_EXPECTED_PUBLIC_CAPABILITIES: tuple[str, ...] = (
    "trigger.event.qualified_zone_change",
    "trigger.event.counter_qualified_zone_change",
)

_BODY_PATTERN = re.compile(
    r"return that card to the battlefield under your control "
    r"at the beginning of the next end step\.?",
    re.IGNORECASE,
)

_FULL_PATTERN = re.compile(
    r"Whenever a creature you control with a \+1/\+1 counter on it dies, "
    r"return that card to the battlefield under your control "
    r"at the beginning of the next end step\.?",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().split())


def countered_death_return_body(body: str) -> CompiledEffectTemplate | None:
    """Compile the trigger body for controlled countered-creature death delayed return."""
    if type(body) is not str or _BODY_PATTERN.fullmatch(_normalize(body)) is None:
        return None
    return (
        TEMPLATE,
        (countered_death_return_effect(),),
        None,
        CORE_MECHANICS,
    )


def countered_death_return_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the full controlled countered-creature death delayed return sentence."""
    if type(text) is not str or source_is_permanent is False:
        return None
    if _FULL_PATTERN.fullmatch(_normalize(text)) is None:
        return None
    return (
        TEMPLATE,
        (countered_death_return_effect(),),
        None,
        CORE_MECHANICS,
    )


def _binding_matches(binding: Any, body: str) -> bool:
    if binding is None or type(body) is not str:
        return False
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", event)
    active_zone = getattr(binding, "public_active_zone", None)
    if active_zone is None:
        active_zone = getattr(binding, "active_zone", None)
    if (
        (event_value, active_zone, getattr(binding, "variant", None))
        != (EVENT, ACTIVE_ZONE, VARIANT)
        or getattr(binding, "public_state_condition", None) is not None
        or getattr(binding, "body", None) != body
    ):
        return False
    pub_caps = getattr(binding, "public_capabilities", None)
    if pub_caps is not None and tuple(pub_caps) != _EXPECTED_PUBLIC_CAPABILITIES:
        return False
    event_condition = getattr(binding, "public_condition", None)
    if event_condition is None:
        event_condition = getattr(binding, "event_condition", None)
    if not isinstance(event_condition, Mapping):
        return False
    try:
        return thaw_value(event_condition) == controlled_plus_one_counter_death_condition()
    except (TypeError, ValueError):
        return False


def countered_death_return_result(
    binding: Any,
    body: str,
) -> CompiledEffectTemplate | None:
    """Match a pre-parsed ``FixedCounterTriggerBinding`` plus body for hub dispatch."""
    if not _binding_matches(binding, body):
        return None
    return countered_death_return_body(body)


def countered_death_return_gate(**scope: Any) -> DependencyGate | None:
    """Return an explicit capability gate for the closed delayed-return effect."""
    effects = scope.get("effects") or ()
    if not any(isinstance(e, Mapping) and FIELD in e for e in effects):
        return None
    caps = countered_death_return_node_capabilities(
        effects=effects,
        target_schema=scope.get("target_schema"),
        mechanic_ids=scope.get("mechanic_ids", ()),
    )
    if not caps:
        return DependencyGate(blockers=tuple(f"capability:{c}" for c in REUSED_DEPENDENCIES))
    return explicit_capabilities_gate(
        caps,
        capability_registry=scope["capability_registry"],
        capability_profile=scope["capability_profile"],
    )
