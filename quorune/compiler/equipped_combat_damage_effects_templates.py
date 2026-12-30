"""Template compilers for equipped-creature combat-damage triggers.

1. ``Whenever equipped creature deals combat damage to a player, it connives X,
   where X is the amount of damage it dealt to that player.``
2. ``Whenever equipped creature deals combat damage to a player, you may cast a
   creature spell from that player's graveyard this turn, and you may spend mana
   as though it were mana of any color to cast that spell.``

No card names, sets, collector numbers, or Oracle IDs appear in this module.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..replacement.immutable import thaw_value
from ..rules.equipped_combat_damage_effects import (
    ACTIVE_ZONE,
    COMBAT_DAMAGE_EVENT,
    COMBAT_DAMAGE_VARIANT,
    CONNIVE_X_CORE_MECHANICS,
    CONNIVE_X_DEPENDENCIES,
    CONNIVE_X_FIELD,
    CONNIVE_X_TEMPLATE,
    GY_CAST_CORE_MECHANICS,
    GY_CAST_DEPENDENCIES,
    GY_CAST_FIELD,
    GY_CAST_TEMPLATE,
    equipped_connive_x_effect,
    equipped_connive_x_node_capabilities,
    equipped_gy_cast_effect,
    equipped_gy_cast_node_capabilities,
    equipped_player_combat_damage_condition,
)
from . import regex_working_set as re
from .dependency_gate import DependencyGate, explicit_capabilities_gate


CompiledEffectTemplate = tuple[str, tuple[dict[str, Any], ...], dict[str, Any] | None, tuple[str, ...]]

_CONNIVE_X_BODY = re.compile(
    r"it connives X, where X is the amount of damage it dealt to that player\.?",
    re.IGNORECASE,
)

_CONNIVE_X_FULL = re.compile(
    r"Whenever equipped creature deals combat damage to a player, "
    r"it connives X, where X is the amount of damage it dealt to that player\.?",
    re.IGNORECASE,
)

_GY_CAST_BODY = re.compile(
    r"you may cast a creature spell from that player's graveyard this turn, "
    r"and you may spend mana as though it were mana of any color to cast that spell\.?",
    re.IGNORECASE,
)

_GY_CAST_FULL = re.compile(
    r"Whenever equipped creature deals combat damage to a player, "
    r"you may cast a creature spell from that player's graveyard this turn, "
    r"and you may spend mana as though it were mana of any color to cast that spell\.?",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().split())


def _binding_matches_equipped_damage(binding: Any, body: str) -> bool:
    if binding is None or type(body) is not str:
        return False
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", None)
    if (
        (event_value, getattr(binding, "active_zone", None), getattr(binding, "variant", None))
        != (COMBAT_DAMAGE_EVENT, ACTIVE_ZONE, COMBAT_DAMAGE_VARIANT)
        or getattr(binding, "public_state_condition", None) is not None
        or getattr(binding, "body", None) != body
    ):
        return False
    event_condition = getattr(binding, "event_condition", None)
    if not isinstance(event_condition, Mapping):
        return False
    try:
        return thaw_value(event_condition) == equipped_player_combat_damage_condition()
    except (TypeError, ValueError):
        return False


# ---------------------------------------------------------------------------
# Owner 1: Equipped combat damage -> connive X
# ---------------------------------------------------------------------------


def equipped_combat_damage_connive_x_body(body: str) -> CompiledEffectTemplate | None:
    """Compile the trigger body for equipped-creature combat-damage connive X."""
    if type(body) is not str or _CONNIVE_X_BODY.fullmatch(_normalize(body)) is None:
        return None
    return (
        CONNIVE_X_TEMPLATE,
        (equipped_connive_x_effect(),),
        None,
        CONNIVE_X_CORE_MECHANICS,
    )


def equipped_combat_damage_connive_x_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the full equipped-creature combat-damage connive X sentence."""
    if type(text) is not str or source_is_permanent is False:
        return None
    if _CONNIVE_X_FULL.fullmatch(_normalize(text)) is None:
        return None
    return (
        CONNIVE_X_TEMPLATE,
        (equipped_connive_x_effect(),),
        None,
        CONNIVE_X_CORE_MECHANICS,
    )


def equipped_combat_damage_connive_x_result(
    binding: Any,
    body: str,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Adapter matching ``trigger_result_templates.py``'s ``(compiled, requires_current)`` contract."""
    if not _binding_matches_equipped_damage(binding, body):
        return None
    compiled = equipped_combat_damage_connive_x_body(body)
    if compiled is None:
        return None
    return compiled, False


def equipped_combat_damage_connive_x_gate(**scope: Any):
    """Return the existing-capability dependency gate for connive-X trigger effects."""
    effects = scope.get("effects") or ()
    if not any(isinstance(e, Mapping) and CONNIVE_X_FIELD in e for e in effects):
        return None
    required = equipped_connive_x_node_capabilities(
        effects=effects,
        target_schema=scope.get("target_schema"),
        mechanic_ids=scope.get("mechanic_ids", ()),
        cost_schema=scope.get("cost_schema"),
    )
    if not required:
        return DependencyGate(blockers=tuple(f"capability:{c}" for c in CONNIVE_X_DEPENDENCIES))
    return explicit_capabilities_gate(
        required,
        capability_registry=scope["capability_registry"],
        capability_profile=scope["capability_profile"],
    )


# ---------------------------------------------------------------------------
# Owner 2: Equipped combat damage -> cast creature from damaged player's graveyard
# ---------------------------------------------------------------------------


def equipped_combat_damage_gy_cast_body(body: str) -> CompiledEffectTemplate | None:
    """Compile the trigger body for damaged-player graveyard creature cast permission."""
    if type(body) is not str or _GY_CAST_BODY.fullmatch(_normalize(body)) is None:
        return None
    return (
        GY_CAST_TEMPLATE,
        (equipped_gy_cast_effect(),),
        None,
        GY_CAST_CORE_MECHANICS,
    )


def equipped_combat_damage_gy_cast_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the full damaged-player graveyard creature cast permission sentence."""
    if type(text) is not str or source_is_permanent is False:
        return None
    if _GY_CAST_FULL.fullmatch(_normalize(text)) is None:
        return None
    return (
        GY_CAST_TEMPLATE,
        (equipped_gy_cast_effect(),),
        None,
        GY_CAST_CORE_MECHANICS,
    )


def equipped_combat_damage_gy_cast_result(
    binding: Any,
    body: str,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Adapter matching ``trigger_result_templates.py``'s ``(compiled, requires_current)`` contract."""
    if not _binding_matches_equipped_damage(binding, body):
        return None
    compiled = equipped_combat_damage_gy_cast_body(body)
    if compiled is None:
        return None
    return compiled, True


def equipped_combat_damage_gy_cast_gate(**scope: Any):
    """Return the existing-capability dependency gate for graveyard-cast trigger effects."""
    effects = scope.get("effects") or ()
    if not any(isinstance(e, Mapping) and GY_CAST_FIELD in e for e in effects):
        return None
    required = equipped_gy_cast_node_capabilities(
        effects=effects,
        target_schema=scope.get("target_schema"),
        mechanic_ids=scope.get("mechanic_ids", ()),
        cost_schema=scope.get("cost_schema"),
    )
    if not required:
        return DependencyGate(blockers=tuple(f"capability:{c}" for c in GY_CAST_DEPENDENCIES))
    return explicit_capabilities_gate(
        required,
        capability_registry=scope["capability_registry"],
        capability_profile=scope["capability_profile"],
    )


__all__ = [
    "equipped_combat_damage_connive_x_body",
    "equipped_combat_damage_connive_x_gate",
    "equipped_combat_damage_connive_x_result",
    "equipped_combat_damage_connive_x_template",
    "equipped_combat_damage_gy_cast_body",
    "equipped_combat_damage_gy_cast_gate",
    "equipped_combat_damage_gy_cast_result",
    "equipped_combat_damage_gy_cast_template",
]
