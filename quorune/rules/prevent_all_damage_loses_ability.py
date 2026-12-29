"""Neutral owner for static self-prevention removable until EOT by any player.

CR 602.2, 602.2a, 611.2a, 613.1f, 615.1:
- "Prevent all damage that would be dealt to this creature."
- "{N}: Until end of turn, this creature loses \"Prevent all damage that would
  be dealt to this creature.\" Any player may activate this ability."

Reuses the existing trusted ``damage.prevention.static_fixed`` and
``continuous.resolution.fixed_characteristics_until_end_of_turn`` capabilities
with Layer 6 ``remove_ability_fragment`` targeting a ``StaticComponentSpec``.
Declares zero new capabilities.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..ability_fragments import StaticComponentSpec, ability_fragment_to_dict
from ..continuous_effect_model import (
    ContinuousEffectDuration,
    ContinuousOperation,
    Layer,
)
from ..continuous_effect_state import (
    ContinuousEffectStateError,
    create_resolution_continuous_effect,
    resolution_effect_source,
)
from ..damage_modifier_state import DamagePreventionScope
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value


PREVENTION_CAPABILITY = "damage.prevention.static_fixed"
CONTINUOUS_CAPABILITY = "continuous.resolution.fixed_characteristics_until_end_of_turn"
CAPABILITY = PREVENTION_CAPABILITY
MECHANIC = "prevent-all-damage-loses-ability"
TEMPLATE_STATIC = "static-prevent-all-damage-to-self-v1"
TEMPLATE_ACTIVATED = "activated-any-player-loses-self-prevention-eot-v1"
TEMPLATE = "prevent-all-damage-loses-ability-v1"
HANDLER_STATIC = "prevention.damage.static-self-all.v1"
OPERATION = "remove_ability_fragment"
REMOVED_ABILITY_KEY = "prevent_all_damage_to_self"
SOURCE_REF = "$source"
DURATION = "until_end_of_turn"
ACTIVATED_BY_ANY_PLAYER = True

CORE_MECHANICS: tuple[str, ...] = (
    "cr-615-prevention-effects",
    MECHANIC,
)

DEPENDENCIES: tuple[str, ...] = (
    PREVENTION_CAPABILITY,
    CONTINUOUS_CAPABILITY,
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", "card", "fragment"})


def static_self_prevention_component_spec() -> StaticComponentSpec:
    """Return the canonical Layer 6 static component spec for self-prevention."""
    return StaticComponentSpec(semantic_key=REMOVED_ABILITY_KEY)


def static_self_prevention_fragment_dict() -> dict[str, Any]:
    """Return the serialized Layer 6 ability fragment dict for self-prevention."""
    return ability_fragment_to_dict(static_self_prevention_component_spec())


def static_self_prevention_descriptor() -> dict[str, Any]:
    """Return the closed damage-prevention handler descriptor for self-prevention."""
    return {
        "handler_id": HANDLER_STATIC,
        "schema_version": 1,
        "event": "damage",
        "condition": {
            "scopes": [
                {
                    "damage_kind": "any",
                    "source_controller_turn_only": False,
                    "scope": DamagePreventionScope(
                        target_ref=SOURCE_REF,
                        target_kinds=("permanent",),
                    ).to_dict(),
                }
            ]
        },
        "modification": {"amount": "all"},
    }


def remove_self_prevention_effect(
    card_ref: str = SOURCE_REF,
) -> dict[str, Any]:
    """Return the canonical effect descriptor removing self-prevention until EOT."""
    if type(card_ref) is not str or not card_ref:
        raise ValueError("card_ref must be a non-empty string")
    return {
        "op": OPERATION,
        "card": card_ref,
        "fragment": static_self_prevention_fragment_dict(),
    }


def is_remove_self_prevention_effect(
    effect: Any,
    *,
    allow_bound_card: bool = False,
) -> bool:
    """Return True iff ``effect`` is the exact self-prevention removal descriptor."""
    if not isinstance(effect, Mapping):
        return False
    raw = thaw_value(effect)
    if not isinstance(raw, Mapping) or set(raw) != _ALLOWED_EFFECT_KEYS:
        return False
    card_val = raw.get("card")
    if allow_bound_card:
        card_ok = type(card_val) is str and bool(card_val)
    else:
        card_ok = card_val == SOURCE_REF
    return (
        card_ok
        and raw.get("op") == OPERATION
        and raw.get("fragment") == static_self_prevention_fragment_dict()
    )


def prevent_all_damage_loses_ability_dependencies(
    effects: Any,
    *,
    activated_by_any_player: bool = True,
) -> tuple[str, ...]:
    """Return the existing trusted capability dependencies (zero new caps)."""
    if activated_by_any_player is not True:
        raise ValueError(
            "This slice requires any-player activation permission"
        )
    if not isinstance(effects, (list, tuple)) or len(effects) != 1:
        raise ValueError(
            "Self-prevention ability removal requires exactly one effect"
        )
    if not is_remove_self_prevention_effect(effects[0]):
        raise ValueError(
            "Self-prevention ability removal effect shape is invalid"
        )
    return DEPENDENCIES


def is_prevent_all_damage_loses_ability_program(program: Any) -> bool:
    """Return True iff ``program`` is a closed program matching this slice."""
    if program is None:
        return False
    effects = getattr(program, "effects", None)
    if not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return False
    if not is_remove_self_prevention_effect(effects[0]):
        return False
    if getattr(program, "active_zone", None) != "battlefield":
        return False
    if getattr(program, "target_schema", None) is not None:
        return False
    cost_schema = getattr(program, "cost_schema", None)
    has_public = bool(getattr(program, "any_player_may_activate", False)) or (
        isinstance(cost_schema, Mapping) and bool(cost_schema.get("public_activation"))
    )
    if not has_public:
        return False
    deps = tuple(getattr(program, "capability_dependencies", ()) or ())
    if not all(dep in deps for dep in DEPENDENCIES):
        return False
    return True


def can_activate_remove_self_prevention(
    host: Any,
    actor: str,
    source_card: Any,
) -> bool:
    """Return True iff ``actor`` (any active player) may activate the removal ability."""
    if type(actor) is not str or not actor:
        return False
    if actor not in getattr(host, "active_seats", ()):
        return False
    if source_card is None or getattr(source_card, "zone", None) != "battlefield":
        return False
    if bool(getattr(source_card, "phased_out", False)):
        return False
    return True


def has_active_self_prevention(
    host: Any,
    card: Any,
    data: Mapping[str, Any] | None = None,
) -> bool:
    """Return True iff ``card`` currently retains its active static self-prevention."""
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    effective = (
        data
        if data is not None
        else host._effective_card_data(card, ignore_face_down=False)
    )
    fragments = tuple(effective.get("ability_fragments") or ())
    target = static_self_prevention_component_spec()
    return target in fragments


def prevent_damage_amount_to_self(
    host: Any,
    card: Any,
    amount: int,
    data: Mapping[str, Any] | None = None,
) -> int:
    """Return 0 when static self-prevention is active, otherwise ``amount``."""
    if type(amount) is not int or amount < 0:
        raise ValueError("Damage amount must be a non-negative integer")
    if amount == 0:
        return 0
    return 0 if has_active_self_prevention(host, card, data=data) else amount


def apply_remove_self_prevention_until_end_of_turn(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str = OPERATION,
    reason: str = "prevent_all_damage_loses_ability",
) -> str:
    """Remove static self-prevention until EOT (restored automatically next turn).

    Any active player seat may activate this ability (CR 602.2 / 602.2a).
    """
    if operation != OPERATION:
        raise GameRuleError(
            f"Unsupported operation for self-prevention removal: {operation!r}"
        )
    if not is_remove_self_prevention_effect(effect, allow_bound_card=True):
        raise GameRuleError("Self-prevention removal effect is malformed")
    if type(actor) is not str or actor not in getattr(host, "active_seats", ()):
        raise GameRuleError("Only an active player may activate this ability")
    card_ref = str(effect["card"])
    card = host._resolve_object(actor, card_ref, zones={"battlefield"})
    if not can_activate_remove_self_prevention(host, actor, card):
        raise GameRuleError(
            "Source permanent must be phased in on the battlefield"
        )
    if host.state.continuous_effects is not None:
        ops = []
        semantics = getattr(host, "semantics", None)
        if semantics is not None and hasattr(semantics, "runtime_handler_programs_for_oracle"):
            from ..entry_copy import copiable_oracle_id
            for prog in semantics.runtime_handler_programs_for_oracle(
                copiable_oracle_id(card), active_zone="battlefield", event="damage",
            ):
                if any(
                    h.get("handler_id") == "prevention.damage.all.v1"
                    and isinstance(h.get("modification"), Mapping)
                    and h["modification"].get("amount") == "all"
                    for h in (getattr(prog, "handlers", None) or ())
                ):
                    ops.append(ContinuousOperation(OPERATION, ability_fragment_to_dict(StaticComponentSpec(prog.key))))
        if not ops:
            ops.append(ContinuousOperation(OPERATION, static_self_prevention_fragment_dict()))
        try:
            created = create_resolution_continuous_effect(
                host,
                source=resolution_effect_source(
                    host, effect, fallback_card=card
                ),
                targets=(card,),
                layer=Layer.ABILITY,
                sublayer="6",
                operations=tuple(ops),
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            )
            if created is None:
                raise ContinuousEffectStateError(
                    "Resolution continuous-effect commit returned no effect"
                )
        except ContinuousEffectStateError as exc:
            raise GameRuleError(str(exc)) from exc
    if hasattr(host, "_log"):
        host._log(
            actor,
            "ability.remove_self_prevention",
            f"{card_ref} loses self damage prevention until end of turn",
            details={
                "card_ref": card_ref,
                "reason": reason,
                "duration": DURATION,
                "activated_by": actor,
            },
            changed_objects=(card_ref,),
        )
    return card_ref


__all__ = [
    "ACTIVATED_BY_ANY_PLAYER",
    "CAPABILITY",
    "CONTINUOUS_CAPABILITY",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "DURATION",
    "HANDLER_STATIC",
    "MECHANIC",
    "OPERATION",
    "PREVENTION_CAPABILITY",
    "REMOVED_ABILITY_KEY",
    "SOURCE_REF",
    "TEMPLATE",
    "TEMPLATE_ACTIVATED",
    "TEMPLATE_STATIC",
    "apply_remove_self_prevention_until_end_of_turn",
    "can_activate_remove_self_prevention",
    "has_active_self_prevention",
    "is_prevent_all_damage_loses_ability_program",
    "is_remove_self_prevention_effect",
    "prevent_all_damage_loses_ability_dependencies",
    "prevent_damage_amount_to_self",
    "remove_self_prevention_effect",
    "static_self_prevention_component_spec",
    "static_self_prevention_descriptor",
    "static_self_prevention_fragment_dict",
]
