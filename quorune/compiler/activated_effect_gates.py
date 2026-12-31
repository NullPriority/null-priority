from __future__ import annotations

"""Closed shape and dependency gates for compiled activated abilities."""

from typing import Any, Mapping, Sequence

from ..activation_usage import ActivationLimit
from ..alternative_discard_model import ALTERNATIVE_DISCARD_MECHANIC
from ..creature_power_damage_model import (
    CREATURE_POWER_DAMAGE_MECHANIC,
    CREATURE_POWER_DAMAGE_OPERATION,
)
from ..rules.capabilities import CapabilityRegistry
from ..target_cardinality import SELECTED_PLAYER_RESULT_MECHANIC
from .dependency_gate import (
    DependencyGate,
    explicit_capabilities_gate,
)


def _required_gate(
    required: Sequence[str] | tuple[str, ...] | None,
    blocker: str,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
) -> DependencyGate:
    if not required:
        return DependencyGate(blockers=(blocker,))
    return explicit_capabilities_gate(
        required,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


_PREVENTION_EFFECT_OPERATIONS = frozenset({
    "choose_damage_source", "create_damage_prevention_shield", "life",
})


def _selected_graveyard_mill_activation_capabilities(effects, cost_schema):
    if len(effects) != 1 or cost_schema.get("activation_limit") != ActivationLimit.EXHAUST_ONCE.value:
        return ()
    from ..selected_graveyard_mill_count import SELECTED_GRAVEYARD_MILL_KIND

    effect, = effects
    count = effect.get("count")
    if (effect.get("op") == "mill" and effect.get("players") == "$targets"
            and isinstance(count, Mapping) and count.get("kind") == SELECTED_GRAVEYARD_MILL_KIND):
        return ("activation.exhaust.once_per_object",)
    return ()


def _targeted_activation_result_gate(
    *, effects, target_schema, mechanics, active_zone, cost_schema, capability_registry, capability_profile,
):
    from ..fixed_top_exile import DISTINCT_LANDS_CAPABILITY, DISTINCT_LANDS_MECHANIC, DISTINCT_LANDS_PREFIX
    from ..rules.discover_capability_shapes import distinct_land_activation_dependencies

    if DISTINCT_LANDS_MECHANIC in mechanics or any(e.get("scope") == DISTINCT_LANDS_PREFIX for e in effects):
        return _required_gate(
            distinct_land_activation_dependencies(effects, target_schema, mechanics, active_zone, cost_schema),
            f"capability:{DISTINCT_LANDS_CAPABILITY}", capability_registry, capability_profile,
        )
    from ..rules.matching_discard_counter import (
        CAPABILITY as MATCHING_DISCARD_CAPABILITY, MECHANIC as MATCHING_DISCARD_MECHANIC, activation_dependencies,
    )

    if MATCHING_DISCARD_MECHANIC in mechanics:
        return _required_gate(
            activation_dependencies(effects, target_schema, active_zone, cost_schema),
            f"capability:{MATCHING_DISCARD_CAPABILITY}",
            capability_registry, capability_profile,
        )
    from ..rules.repeated_apnap_payment import (
        TARGETED_MIXED_CAPABILITY, TARGETED_MIXED_MECHANIC, targeted_mixed_payment_node_capabilities,
    )

    if TARGETED_MIXED_MECHANIC in mechanics:
        return _required_gate(
            targeted_mixed_payment_node_capabilities(effects, target_schema, active_zone, cost_schema),
            f"capability:{TARGETED_MIXED_CAPABILITY}",
            capability_registry, capability_profile,
        )
    from ..rules.tyvar_elf_loyalty import CAPABILITY as ELF_PLUS_CAP, MECHANIC as ELF_PLUS_MECHANIC, dependencies as elf_plus_dependencies
    if ELF_PLUS_MECHANIC in mechanics:
        return _required_gate(
            elf_plus_dependencies(effects, target_schema, active_zone, cost_schema),
            f"capability:{ELF_PLUS_CAP}",
            capability_registry, capability_profile,
        )
    from ..rules.loyalty_attachment import (
        LOYALTY_ATTACHMENT_CAPABILITY, LOYALTY_ATTACHMENT_MECHANIC, loyalty_attachment_dependencies,
    )

    if LOYALTY_ATTACHMENT_MECHANIC in mechanics:
        return _required_gate(
            loyalty_attachment_dependencies(
                effects=effects, target_schema=target_schema, active_zone=active_zone, cost_schema=cost_schema,
            ),
            f"capability:{LOYALTY_ATTACHMENT_CAPABILITY}",
            capability_registry, capability_profile,
        )
    from ..rules.linked_death_exile_life import (
        DEATH_EXILE_RETURN_CAPABILITY, DEATH_EXILE_RETURN_MECHANIC, death_exile_return_node_capabilities,
    )

    if DEATH_EXILE_RETURN_MECHANIC in mechanics:
        required = death_exile_return_node_capabilities(effects, target_schema, cost_schema)
        return _required_gate(
            required if active_zone == "battlefield" else None,
            f"capability:{DEATH_EXILE_RETURN_CAPABILITY}",
            capability_registry, capability_profile,
        )
    from ..rules.source_directed_redirect_shapes import source_directed_redirect_node_capabilities
    from ..rules.source_directed_redirect_model import SOURCE_DIRECTED_REDIRECT_CAPABILITY, is_source_directed_redirect


    from ..linked_exile_return_model import LINKED_FADING_EXILE_CAPABILITY
    from ..rules.linked_exile_return_shapes import linked_fading_activation_capabilities, uses_linked_fading_exile
    from ..temporary_graveyard_escape import TEMPORARY_ESCAPE_CAPABILITY, TEMPORARY_ESCAPE_OPERATION, targeted_escape_requirements
    from ..resolution_characteristic_model import NEXT_TURN_TARGET_LAND_ANIMATION_CAPABILITY
    from ..rules.resolution_characteristic_shapes import (
        is_next_turn_target_land_animation, next_turn_land_animation_activation_capabilities,
    )

    from ..rules.loyalty_land_animation import (
        CAPABILITY as LOYALTY_LAND_ANIMATION, loyalty_land_animation_capabilities, uses_loyalty_land_animation,
    )

    from ..rules.loyalty_creature_overwrite import (
        CAPABILITY as LOYALTY_CREATURE_OVERWRITE, loyalty_creature_overwrite_capabilities, uses_loyalty_creature_overwrite,
    )

    if any(uses_loyalty_creature_overwrite(effect) for effect in effects):
        return _required_gate(
            loyalty_creature_overwrite_capabilities(effects, target_schema, active_zone, cost_schema),
            f"capability:{LOYALTY_CREATURE_OVERWRITE}",
            capability_registry, capability_profile,
        )
    if any(uses_loyalty_land_animation(effect) for effect in effects):
        return _required_gate(
            loyalty_land_animation_capabilities(effects, target_schema, active_zone, cost_schema),
            f"capability:{LOYALTY_LAND_ANIMATION}",
            capability_registry, capability_profile,
        )
    if any(is_next_turn_target_land_animation(effect) for effect in effects):
        return _required_gate(
            next_turn_land_animation_activation_capabilities(
                effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
                active_zone=active_zone, cost_schema=cost_schema,
            ),
            f"capability:{NEXT_TURN_TARGET_LAND_ANIMATION_CAPABILITY}",
            capability_registry, capability_profile,
        )
    if effects and effects[0].get("op") == TEMPORARY_ESCAPE_OPERATION:
        required = targeted_escape_requirements(effects, target_schema, mechanics)
        return _required_gate(
            required if active_zone == "battlefield" else None,
            f"capability:{TEMPORARY_ESCAPE_CAPABILITY}",
            capability_registry, capability_profile,
        )
    from ..rules.linked_creature_settlement import CAPABILITY as LINKED_CREATURE_CAPABILITY, FIELD, activation_capabilities

    if any(FIELD in effect for effect in effects):
        return _required_gate(
            activation_capabilities(effects=effects, target_schema=target_schema,
                                    active_zone=active_zone, cost_schema=cost_schema),
            f"capability:{LINKED_CREATURE_CAPABILITY}",
            capability_registry, capability_profile,
        )
    from ..linked_exile_return_model import OWNER_NEXT_END_STEP_CAPABILITY
    from ..rules.linked_exile_return_shapes import (
        linked_exile_return_node_capabilities, owner_next_end_step_activation_ok, uses_owner_next_end_step_return,
    )

    if any(uses_owner_next_end_step_return(effect) for effect in effects):
        if not owner_next_end_step_activation_ok(active_zone, cost_schema):
            return DependencyGate(blockers=(f"capability:{OWNER_NEXT_END_STEP_CAPABILITY}",))
        required = linked_exile_return_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
        return _required_gate(
            (*required, "activation.loyalty.positive_counter_cost") if required else None,
            f"capability:{OWNER_NEXT_END_STEP_CAPABILITY}",
            capability_registry, capability_profile,
        )
    if any(uses_linked_fading_exile(effect) for effect in effects):
        return _required_gate(
            linked_fading_activation_capabilities(
                effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
                active_zone=active_zone, cost_schema=cost_schema,
            ),
            f"capability:{LINKED_FADING_EXILE_CAPABILITY}",
            capability_registry, capability_profile,
        )

    if any(is_source_directed_redirect(effect) for effect in effects):
        required = source_directed_redirect_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
        return _required_gate(
            required if active_zone == "battlefield" and not effects[0]["optional"] else None,
            f"capability:{SOURCE_DIRECTED_REDIRECT_CAPABILITY}",
            capability_registry, capability_profile,
        )
    return None


def _battlefield_activation_result_gate(effects, active_zone):
    """Reject these closed result families outside battlefield activations."""
    from ..control_exchange_model import PERMANENT_CONTROL_EXCHANGE_OPERATION
    from ..library_bottom_result_model import LIBRARY_BOTTOM_RESULT_OPERATION
    if active_zone != "battlefield":
        if any(effect.get("op") == PERMANENT_CONTROL_EXCHANGE_OPERATION for effect in effects):
            return DependencyGate(blockers=("permanent control exchange requires a battlefield source",))
        if any(effect.get("op") == LIBRARY_BOTTOM_RESULT_OPERATION for effect in effects):
            return DependencyGate(blockers=("library-bottom result requires a battlefield source",))

    from ..rules.characteristic_life_exchange import CHARACTERISTIC_LIFE_EXCHANGE_OPERATION
    from ..rules.temporary_self_copy import is_versioned_self_copy
    if active_zone != "battlefield" and any(effect.get("op") == CHARACTERISTIC_LIFE_EXCHANGE_OPERATION for effect in effects):
        return DependencyGate(blockers=("characteristic exchange requires a battlefield source",))
    if active_zone != "battlefield" and any(is_versioned_self_copy(effect) for effect in effects):
        return DependencyGate(blockers=("temporary self-copy requires a battlefield source",))
    return None


def _has_closed_activation_result_sequence(effects, mechanics) -> bool:
    """Recognize composition branches that require closed result evidence."""
    return (
        bool(
            {
                "fixed-target-effect-sequence",
                "fixed-source-effect-sequence",
                "fixed-controller-effect-sequence",
                "fixed-target-player-effect-sequence",
                "fixed-counter-controller-effect-sequence",
                "shared-target-set-result-sequence",
                SELECTED_PLAYER_RESULT_MECHANIC,
                "fixed-resolution-control",
                "fixed-token-mill-subtype-repeat",
                "fixed-effect-clause-sequence",
                "emblem-then-tapped-land-type-search",
                "fixed-draw-then-command-emblem",
                "fixed-extra-turn-after-current",
                "fixed-scheduled-turn-skip",
                "time-travel",
                "fixed-end-turn-exile-and-cleanup",
                "fixed-resolution-public-condition",
                "closed-effect-program", "fixed-target-hand-inspection", "temporary-target-interaction", "linked-exile-return",
                "temporary-source-keyword-choice",
                "temporary-source-protection-choice",
                "fixed-target-color-scope",
                "fixed-target-library-inspection",
                "shuffle-own-graveyard-targets",
                "opposing-graveyard-return-then-targeted-result",
                "self-graveyard-entry-followup",
                "damage-mixed-target-discard-sacrifice",
                ALTERNATIVE_DISCARD_MECHANIC,
            }.intersection(mechanics)
        )
        or (
            CREATURE_POWER_DAMAGE_MECHANIC in mechanics
            and 1 <= len(effects) <= 2
            and any(
                effect.get("op") == CREATURE_POWER_DAMAGE_OPERATION
                for effect in effects
            )
        )
        or (
            len(effects) >= 1
            and all(
                str(effect.get("op") or "")
                in {
                    "grant_keyword_until_end_of_turn",
                    "modify_stats_until_end_of_turn",
                }
                for effect in effects
            )
            and {
                "cr-115-targets",
                "cr-611-continuous-effects",
            }.issubset(mechanics)
        )
    )


def _harness_dependency_gate(mechanics, effects, target_schema, active_zone, cost_schema, registry, profile):
    from ..permanent_designations import HARNESS_CAPABILITY, HARNESS_MECHANIC
    from ..rules.suspect_shapes import harness_activation_capabilities

    if HARNESS_MECHANIC in mechanics:
        return _required_gate(
            harness_activation_capabilities(effects, target_schema, active_zone, cost_schema),
            f"capability:{HARNESS_CAPABILITY}",
            registry, profile,
        )
    return None


def _graveyard_activation_gate(effects, target_schema, cost_schema, active_zone, capability_registry, capability_profile):
    from ..activation_x import DESERT_COPY_COST

    if cost_schema.get("text") == DESERT_COPY_COST:
        from ..rules.graveyard_exile_tokens import DESERT_COPY_CAPABILITY, graveyard_exile_token_node_capabilities

        required = graveyard_exile_token_node_capabilities(effects=effects, target_schema=target_schema)
        if active_zone != "battlefield" or DESERT_COPY_CAPABILITY not in required:
            return DependencyGate(blockers=("The paid Desert activation requires its exact graveyard copy",))
        return explicit_capabilities_gate(required, capability_registry=capability_registry,
                                          capability_profile=capability_profile)
    from ..rules.linked_graveyard_mana import is_count_producer, linked_graveyard_count_capabilities

    if any(is_count_producer(effect) for effect in effects):
        owned = linked_graveyard_count_capabilities(effects, target_schema, cost_schema)
        if not owned or active_zone != "battlefield":
            return DependencyGate(blockers=("linked graveyard exile requires its exact tap activation",))
        return explicit_capabilities_gate(owned, capability_registry=capability_registry,
                                          capability_profile=capability_profile)
    from ..rules.announced_artifact_copy import (
        PAID_GRAVEYARD_COPY_DEPENDENCIES, PAID_GRAVEYARD_COPY_FIELD, paid_graveyard_copy_effect,
    )

    from ..rules import artifact_model_activation as model
    if any(model.FIELD in effect for effect in effects):
        return explicit_capabilities_gate(model.REQ, capability_registry=capability_registry,
                                          capability_profile=capability_profile)
    if any(PAID_GRAVEYARD_COPY_FIELD in effect for effect in effects):
        if active_zone != "battlefield" or target_schema is not None or effects != (paid_graveyard_copy_effect(),):
            return DependencyGate(blockers=("copy tokens require their exact battlefield activation",))
        return explicit_capabilities_gate(PAID_GRAVEYARD_COPY_DEPENDENCIES,
            capability_registry=capability_registry, capability_profile=capability_profile)


def _mechanic_and_copy_activation_gate(
    effects: tuple[Mapping[str, Any], ...],
    active_zone: str,
    capability_profile: str,
    capability_registry: CapabilityRegistry | None,
    cost_schema: Mapping[str, Any],
    mechanics: tuple[str, ...],
    target_schema: Mapping[str, Any] | None,
) -> DependencyGate | None:
    from ..rules.crew_capability_shapes import (
        SELF_VEHICLE_ANIMATION_MECHANIC, VEHICLE_ANIMATION_CAPABILITY, VEHICLE_ANIMATION_MECHANIC,
        self_vehicle_animation_node_capabilities, vehicle_animation_node_capabilities,
    )

    if SELF_VEHICLE_ANIMATION_MECHANIC in mechanics:
        return _required_gate(
            self_vehicle_animation_node_capabilities(
                effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
            ),
            "capability:continuous.resolution.fixed_characteristics_until_end_of_turn",
            capability_registry, capability_profile,
        )
    if VEHICLE_ANIMATION_MECHANIC in mechanics:
        return _required_gate(
            vehicle_animation_node_capabilities(
                effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
            ),
            f"capability:{VEHICLE_ANIMATION_CAPABILITY}",
            capability_registry, capability_profile,
        )

    from ..hideaway_model import HIDEAWAY_PLAY_CAPABILITY, HIDEAWAY_PLAY_MECHANIC, HIDEAWAY_ATTACK_MECHANIC
    from ..rules.hideaway_play import hideaway_play_activation_capabilities
    from ..rules.delayed_land_untap import CAPABILITY as DELAYED_LAND_UNTAP, MECHANIC as DELAYED_UNTAP_MECHANIC
    from ..rules.delayed_land_untap import delayed_land_untap_node_dependencies

    if DELAYED_UNTAP_MECHANIC in mechanics:
        return _required_gate(
            delayed_land_untap_node_dependencies(
                effects, target_schema=target_schema, cost_schema=cost_schema, active_zone=active_zone, mechanics=mechanics,
            ),
            f"capability:{DELAYED_LAND_UNTAP}",
            capability_registry, capability_profile,
        )

    from ..rules.named_card_copy import uses_named_copy, node_capabilities as named_copy_node_capabilities

    if any(uses_named_copy(effect) for effect in effects):
        try:
            required = named_copy_node_capabilities(
                effects=effects, target_schema=target_schema, active_zone=active_zone, cost_schema=cost_schema,
            )
        except (TypeError, ValueError) as exc:
            return DependencyGate(blockers=(str(exc),))
        return explicit_capabilities_gate(required, capability_registry=capability_registry,
                                          capability_profile=capability_profile)

    if (harness := _harness_dependency_gate(mechanics, effects, target_schema, active_zone, cost_schema, capability_registry, capability_profile)) is not None:
        return harness

    from ..hideaway_model import HIDEAWAY_DAMAGE_MECHANIC
    if {HIDEAWAY_PLAY_MECHANIC, HIDEAWAY_ATTACK_MECHANIC, HIDEAWAY_DAMAGE_MECHANIC}.intersection(mechanics):
        return _required_gate(
            hideaway_play_activation_capabilities(
                effects=effects, target_schema=target_schema, active_zone=active_zone, cost_schema=cost_schema,
            ),
            f"capability:{HIDEAWAY_PLAY_CAPABILITY}",
            capability_registry, capability_profile,
        )
    return None


def _result_shape_activation_gate(
    effects: tuple[Mapping[str, Any], ...],
    active_zone: str,
    capability_profile: str,
    capability_registry: CapabilityRegistry | None,
    cost_schema: Mapping[str, Any],
    mechanics: tuple[str, ...],
    target_schema: Mapping[str, Any] | None,
) -> DependencyGate | None:
    from ..rules.extra_turn_shapes import turn_reversal_dependencies
    from .extra_turn_templates import TURN_REVERSAL_CAPABILITY

    reversal = turn_reversal_dependencies(effects, target_schema, mechanics, cost_schema)
    if reversal is not None:
        return _required_gate(
            reversal if active_zone == "battlefield" else (),
            f"capability:{TURN_REVERSAL_CAPABILITY}", capability_registry, capability_profile,
        )
    from ..colored_hand_reveal_model import COLORED_REVEAL_MECHANIC, COLORED_REVEAL_OPERATION
    from ..rules.qualified_library_cast import OPERATION, qualified_library_cast_node_capabilities

    if any(effect.get("op") == OPERATION for effect in effects):
        required = qualified_library_cast_node_capabilities(effects, target_schema)
        return _required_gate(
            required if active_zone == "battlefield" else None,
            "qualified library cast requires one closed battlefield activation",
            capability_registry, capability_profile,
        )

    targeted = _targeted_activation_result_gate(
        effects=effects, target_schema=target_schema, mechanics=mechanics, active_zone=active_zone,
        cost_schema=cost_schema, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    if targeted is not None:
        return targeted

    if any(effect.get("op") == COLORED_REVEAL_OPERATION for effect in effects):
        from ..rules.colored_hand_reveals import colored_hand_reveal_activation_capabilities

        return _required_gate(
            colored_hand_reveal_activation_capabilities(
                effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
                active_zone=active_zone, cost_schema=cost_schema,
            ),
            f"mechanic:{COLORED_REVEAL_MECHANIC}",
            capability_registry, capability_profile,
        )

    battlefield_gate = _battlefield_activation_result_gate(effects, active_zone)
    if battlefield_gate is not None:
        return battlefield_gate

    from ..rules.one_revealed_card_placement import (
        SCRY_REVEALED_LAND_OR_DRAW_CAPABILITY, is_revealed_land_or_draw,
        scry_revealed_land_or_draw_capabilities,
    )

    if any(is_revealed_land_or_draw(effect) for effect in effects):
        return _required_gate(
            scry_revealed_land_or_draw_capabilities(
                effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
            ),
            f"capability:{SCRY_REVEALED_LAND_OR_DRAW_CAPABILITY}",
            capability_registry, capability_profile,
        )

    from ..phasing_model import ACTIVATED_BATTLEFIELD_PHASE_OUT_SUBJECT
    from ..rules.battlefield_phase_hold import (
        BATTLEFIELD_PHASE_HOLD_CAPABILITY, activated_battlefield_phase_hold_capabilities,
    )

    if (active_zone == "battlefield" and len(effects) == 2
            and effects[1].get("subject") == ACTIVATED_BATTLEFIELD_PHASE_OUT_SUBJECT):
        return _required_gate(
            activated_battlefield_phase_hold_capabilities(effects, target_schema, cost_schema=cost_schema),
            f"capability:{BATTLEFIELD_PHASE_HOLD_CAPABILITY}",
            capability_registry, capability_profile,
        )
    return None


def special_shape_activation_gate(
    effects: tuple[Mapping[str, Any], ...],
    active_zone: str,
    capability_profile: str,
    capability_registry: CapabilityRegistry | None,
    cost_schema: Mapping[str, Any],
    mechanics: tuple[str, ...],
    target_schema: Mapping[str, Any] | None,
) -> DependencyGate | None:
    """Handle closed special-shape activation gates before capability fallback."""
    from ..rules.opponents_graveyards_exile_cast import (
        TARGET_REQUIREMENTS, exile_pool_node_capabilities,
    )

    if active_zone == "battlefield" and exile_pool_node_capabilities(effects, target_schema, mechanics) == TARGET_REQUIREMENTS:
        return explicit_capabilities_gate(
            TARGET_REQUIREMENTS,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
    args = (effects, active_zone, capability_profile, capability_registry, cost_schema, mechanics, target_schema)
    return _mechanic_and_copy_activation_gate(*args) or _result_shape_activation_gate(*args)
