"""Damage reflection and unblocked-attacker redirection shield committers (Eye for an Eye, Mirror Strike)."""

from __future__ import annotations

from ..replacement_shield_model import (
    EYE_FOR_AN_EYE_CAPABILITY,
    EYE_FOR_AN_EYE_KIND,
    MIRROR_STRIKE_CAPABILITY,
    MIRROR_STRIKE_KIND,
    ResolvedNextSourceDamageReflect,
    ResolvedUnblockedAttackerRedirect,
)


def commit_eye_for_an_eye_shield(
    host,
    *,
    source_ref: str,
    protected_player: str,
    chosen_source_id: str,
    chosen_source_logical_id: str,
    capability_registry=None,
) -> ResolvedNextSourceDamageReflect:
    """Commit an Eye for an Eye shield (fail-closed if capability unregistered)."""
    from ..continuous_effect_state import commit_continuous_effect
    from ..errors import GameRuleError
    from .capabilities import load_default_capability_registry

    registry = load_default_capability_registry() if capability_registry is None else capability_registry
    if registry.capability(EYE_FOR_AN_EYE_CAPABILITY) is None:
        raise GameRuleError(f"Unsupported capability: {EYE_FOR_AN_EYE_CAPABILITY}")
    if protected_player not in host.active_seats:
        raise GameRuleError("Eye for an Eye requires an active protected player")
    shield = ResolvedNextSourceDamageReflect(
        effect_id=host._next_ref("EFA"),
        source_id=source_ref,
        protected_player=protected_player,
        chosen_source_id=chosen_source_id,
        chosen_source_logical_id=chosen_source_logical_id,
        timestamp=host._next_zone_timestamp(),
    )
    commit_continuous_effect(host.state, shield)
    return shield


def commit_mirror_strike_shield(
    host,
    *,
    source_ref: str,
    protected_player: str,
    attacker_object_id: str,
    attacker_logical_object_id: str,
    capability_registry=None,
) -> ResolvedUnblockedAttackerRedirect:
    """Commit a Mirror Strike shield (fail-closed if capability unregistered)."""
    from ..continuous_effect_state import commit_continuous_effect
    from ..errors import GameRuleError
    from .capabilities import load_default_capability_registry

    registry = load_default_capability_registry() if capability_registry is None else capability_registry
    if registry.capability(MIRROR_STRIKE_CAPABILITY) is None:
        raise GameRuleError(f"Unsupported capability: {MIRROR_STRIKE_CAPABILITY}")
    if protected_player not in host.active_seats:
        raise GameRuleError("Mirror Strike requires an active protected player")
    shield = ResolvedUnblockedAttackerRedirect(
        effect_id=host._next_ref("MST"),
        source_id=source_ref,
        protected_player=protected_player,
        attacker_object_id=attacker_object_id,
        attacker_logical_object_id=attacker_logical_object_id,
        timestamp=host._next_zone_timestamp(),
    )
    commit_continuous_effect(host.state, shield)
    return shield
