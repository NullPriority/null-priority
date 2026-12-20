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

EYE_FOR_AN_EYE_CHOICE_OP = "choose_eye_for_an_eye_source"
EYE_FOR_AN_EYE_TEMPLATE = "spell-next-chosen-source-damage-reflect-v1"
EYE_FOR_AN_EYE_DEPENDENCIES = (EYE_FOR_AN_EYE_CAPABILITY, "damage.replacement.order")

MIRROR_STRIKE_TEMPLATE = "spell-unblocked-attacker-damage-redirect-v1"
MIRROR_STRIKE_DEPENDENCIES = (MIRROR_STRIKE_CAPABILITY, "damage.replacement.order")


def eye_for_an_eye_choice_effect() -> dict[str, object]:
    """Resolution-time prompt effect to choose a damage source for Eye for an Eye."""
    return {"op": EYE_FOR_AN_EYE_CHOICE_OP, "schema_version": 1}


def eye_for_an_eye_commit_effect(row) -> dict[str, object]:
    """Build the closed shield-commit effect pinning the chosen source incarnation."""
    from ..effect_runtime.replacement_shields import REPLACEMENT_SHIELD_OP_FIELD

    return {
        "op": "move_if_in_zone",
        REPLACEMENT_SHIELD_OP_FIELD: {
            "kind": "next_chosen_source_damage_reflect",
            "schema_version": 1,
            "chosen_source": row.ref,
            "chosen_source_object_id": row.object_id,
            "chosen_source_logical_object_id": row.logical_object_id,
        },
        "source": "$source",
    }


def mirror_strike_target_schema() -> dict[str, object]:
    """Target schema matching a single unblocked attacking creature on the battlefield."""
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["creature"],
        "combat_state": "unblocked_attacking",
        "count": 1,
    }


def mirror_strike_effect() -> dict[str, object]:
    """Build the closed Mirror Strike shield-commit effect for the targeted attacker."""
    from ..effect_runtime.replacement_shields import REPLACEMENT_SHIELD_OP_FIELD

    return {
        "op": "move_if_in_zone",
        REPLACEMENT_SHIELD_OP_FIELD: {
            "kind": "unblocked_attacker_damage_redirect",
            "schema_version": 1,
        },
        "target": "$target.0",
        "source": "$source",
    }


def uses_eye_for_an_eye(effect: object) -> bool:
    return hasattr(effect, "get") and effect.get("op") == EYE_FOR_AN_EYE_CHOICE_OP


def uses_mirror_strike(effect: object) -> bool:
    from ..effect_runtime.replacement_shields import REPLACEMENT_SHIELD_OP_FIELD

    if not hasattr(effect, "get") or effect.get("op") != "move_if_in_zone":
        return False
    spec = effect.get(REPLACEMENT_SHIELD_OP_FIELD)
    return hasattr(spec, "get") and spec.get("kind") == "unblocked_attacker_damage_redirect"


from .rdup_3_common import validate_single_effect_branch


def eye_mirror_runtime_dependencies(program) -> tuple[str, ...]:
    """Validate and return closed runtime capability dependencies for Eye for an Eye / Mirror Strike."""
    has_eye = any(uses_eye_for_an_eye(e) for e in program.effects)
    has_mirror = any(uses_mirror_strike(e) for e in program.effects)
    if not has_eye and not has_mirror:
        return ()
    if has_eye and has_mirror:
        raise ValueError("Eye for an Eye and Mirror Strike must be separate abilities")
    if has_eye:
        return validate_single_effect_branch(
            program,
            events={"resolve"},
            active_zone="stack",
            expected_effect=eye_for_an_eye_choice_effect(),
            dependencies=EYE_FOR_AN_EYE_DEPENDENCIES,
            error_message="Eye for an Eye requires a closed resolving source-choice spell ability",
        )
    return validate_single_effect_branch(
        program,
        events={"resolve"},
        active_zone="stack",
        expected_effect=mirror_strike_effect(),
        expected_target=mirror_strike_target_schema(),
        dependencies=MIRROR_STRIKE_DEPENDENCIES,
        error_message="Mirror Strike requires a closed resolving unblocked-attacker spell ability",
    )


def _commit_shield(
    host,
    *,
    capability: str,
    label: str,
    prefix: str,
    source_ref: str,
    protected_player: str,
    capability_registry,
    build_shield,
):
    from ..continuous_effect_state import commit_continuous_effect
    from ..errors import GameRuleError
    from .capabilities import load_default_capability_registry

    registry = load_default_capability_registry() if capability_registry is None else capability_registry
    if registry.capability(capability) is None:
        raise GameRuleError(f"Unsupported capability: {capability}")
    if protected_player not in host.active_seats:
        raise GameRuleError(f"{label} requires an active protected player")
    shield = build_shield(
        effect_id=host._next_ref(prefix),
        source_id=source_ref,
        protected_player=protected_player,
        timestamp=host._next_zone_timestamp(),
    )
    commit_continuous_effect(host.state, shield)
    return shield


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
    return _commit_shield(
        host,
        capability=EYE_FOR_AN_EYE_CAPABILITY,
        label="Eye for an Eye",
        prefix="EFA",
        source_ref=source_ref,
        protected_player=protected_player,
        capability_registry=capability_registry,
        build_shield=lambda **common: ResolvedNextSourceDamageReflect(
            chosen_source_id=chosen_source_id,
            chosen_source_logical_id=chosen_source_logical_id,
            **common,
        ),
    )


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
    return _commit_shield(
        host,
        capability=MIRROR_STRIKE_CAPABILITY,
        label="Mirror Strike",
        prefix="MST",
        source_ref=source_ref,
        protected_player=protected_player,
        capability_registry=capability_registry,
        build_shield=lambda **common: ResolvedUnblockedAttackerRedirect(
            attacker_object_id=attacker_object_id,
            attacker_logical_object_id=attacker_logical_object_id,
            **common,
        ),
    )
