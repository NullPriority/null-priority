"""Acceptance checks for counter-bearing trigger results."""

from __future__ import annotations


def bound_attack_reflexive_result_is_closed(binding, effects, target_schema, mechanics):
    if binding.variant != 'controller_attack_batch':
        return False
    from ..rules.reflexive_payment_shapes import (
        BOUND_DISCARD_ATTACK_CAPABILITY, BOUND_ENERGY_ATTACK_ANGEL_CAPABILITY, reflexive_payment_node_capabilities,
    )

    return bool({BOUND_DISCARD_ATTACK_CAPABILITY, BOUND_ENERGY_ATTACK_ANGEL_CAPABILITY}.intersection(
        reflexive_payment_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics),
    ))


def accepts_counter_bearing_event_result(
    binding, template, effects, target_schema, mechanics, *, grouped_departure,
):
    from .public_event_closure_variants import fixed_public_event_allows_counter_placement
    if (binding.variant == "source_enters_or_attacks" and binding.event.value == "permanent.enter"
            and binding.active_zone == "battlefield" and template == "public-query-controller-energy-amount-v1"
            and target_schema is None and len(effects) == 1):
        from .public_query_effect_amounts import public_query_amount_shape_context

        context = public_query_amount_shape_context(effects, set(mechanics))
        return context is not None and fixed_public_event_allows_counter_placement(
            binding, context[0], target_schema, grouped_departure=grouped_departure,
        )
    from ..rules.upkeep_player_loss_counter import (
        TEMPLATE as UPKEEP_LOSS, upkeep_player_loss_node_capabilities,
    )

    if binding.active_zone == "battlefield" and binding.event.value == "creature.attacks":
        scope = dict(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
        if binding.variant == "controller_attack_batch" and [e.get("op") for e in effects] == ["place_counters", "untap"]:
            from ..rules.bound_effect_program_shapes import bound_effect_program_node_capabilities

            return bool(bound_effect_program_node_capabilities(**scope))
        if binding.variant == "one_or_more_qualified_attack" and target_schema and target_schema.get("combat_state") == "attacking":
            from ..rules.counter_target_set_shapes import quantified_counter_target_capabilities

            return bool(quantified_counter_target_capabilities(**scope))
    if template == "combat-damaged-creature-counter-v1":
        from ..damage_recipient_model import DAMAGE_PERMANENT_VARIANT
        from ..rules.damage_permanent_recipients import (
            damaged_creature_counter_dependencies, is_source_combat_damage_to_creature,
        )

        return (binding.active_zone == "battlefield" and binding.event.value == "damage.dealt"
                and binding.variant == DAMAGE_PERMANENT_VARIANT
                and is_source_combat_damage_to_creature(binding.event_condition)
                and bool(damaged_creature_counter_dependencies(effects, target_schema, mechanics)))
    if (binding.variant == "source_enters_or_attacks" and binding.active_zone == "battlefield"
            and len(effects) == 1 and effects[0].get("op") == "offer_optional_mana_payment"
            and (effects[0].get("payment") or {}).get("kind") == "sacrifice"):
        from ..rules.reflexive_payment_shapes import reflexive_payment_node_capabilities

        return bool(reflexive_payment_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        ))
    if template == UPKEEP_LOSS and binding.variant == "each_opponent_upkeep":
        return bool(upkeep_player_loss_node_capabilities(effects, target_schema, mechanics))
    if (binding.event.value == "spell.cast" and binding.active_zone == "battlefield"
            and binding.variant in {"noncreature", "source_controller:any_spell:and:spell_number_2"}
            and template == "fixed-source-counter-characteristics-sequence-v1"):
        from ..rules.node_capability_shapes import fixed_source_effect_sequence_node_capabilities

        return bool(fixed_source_effect_sequence_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        ))

    return (
        fixed_public_event_allows_counter_placement(
            binding, effects, target_schema, grouped_departure=grouped_departure,
        )
        or bound_attack_reflexive_result_is_closed(binding, effects, target_schema, mechanics)
        or accepts_closed_typed_counter_result(binding, template, effects)
    )


def accepts_closed_typed_counter_result(binding, template, effects):
    from ..rules import opponent_death_exile_counters

    if template == opponent_death_exile_counters.TEMPLATE:
        return bool(opponent_death_exile_counters.node_capabilities(effects, None))
    from ..rules.exile_origin_creature_counters import is_exile_origin_counter_result
    from ..rules.equipped_death_counters import TEMPLATE, VARIANT, equipped_death_counter_node_dependencies
    from ..unblocked_attacker_model import UNBLOCKED_ATTACKER_EVENT, unblocked_defender_poison_effect
    from ..rad_counter_model import is_defending_player_rad_effect
    from .public_event_closure_variants import ATTACHED_CREATURE_ATTACK_VARIANTS

    return (
        (binding.event.value == UNBLOCKED_ATTACKER_EVENT and tuple(effects) == (unblocked_defender_poison_effect(),))
        or (binding.event.value == "creature.attacks" and binding.variant in ATTACHED_CREATURE_ATTACK_VARIANTS
            and len(effects) == 1 and is_defending_player_rad_effect(effects[0]))
        or is_exile_origin_counter_result(template, effects)
        or (binding.variant == VARIANT and template == TEMPLATE and equipped_death_counter_node_dependencies(effects, None))
        or (len(effects) == 1 and effects[0].get("op") == "look_top_shared_type_reveal")
    )


def accepts_counter_binding_result(
    binding, body_mechanics, *, effects, target_schema, noncounter_variants, public_action_variants,
):
    from ..discard_effect_origin import DISCARD_BATCH_EVENT
    from ..rules.event_subscriptions import NONDEATH_EXPERIENCE_CAPABILITY
    from ..rules.experience_attack_death import CAPABILITY as SUBTYPE_ATTACK_DEATH_EXPERIENCE, is_single_experience_reward
    from ..rules.source_counter_attacking_tokens import source_counter_attacking_tokens_node_capabilities
    from .room_bindings import OWN_DOOR_VARIANT

    if binding.event.value == "creature.attacks":
        from ..rules.paid_attack_counter_results import matches_binding, payment_owner, REQUIRED

        result = payment_owner(effects, target_schema, body_mechanics)
        if result is not None:
            return any(owner in result and matches_binding(binding, owner) for owner in REQUIRED)
    if {NONDEATH_EXPERIENCE_CAPABILITY, SUBTYPE_ATTACK_DEATH_EXPERIENCE}.intersection(binding.public_capabilities):
        return is_single_experience_reward(effects, target_schema)
    if binding.variant == "source_attacks" and len(effects) == 2 and effects[0].get("op") == "place_player_counters":
        from ..rules.paid_attacking_extra_combat import energy_attack_binding, energy_combat_dependencies

        if energy_attack_binding(binding) and energy_combat_dependencies(effects, target_schema, body_mechanics):
            return True
    from ..rules.rottenmouth_viper import uses_blight_punisher
    if binding.variant == "source_enters_or_attacks" and len(effects) == 2 and uses_blight_punisher(effects[1]):
        return True
    if binding.event.value == DISCARD_BATCH_EVENT:
        from ..rules.discarded_card_exile import discard_batch_counter_capabilities, discard_batch_damage_capabilities

        return bool(discard_batch_counter_capabilities(effects, target_schema, body_mechanics)
                    or discard_batch_damage_capabilities(effects, target_schema, body_mechanics))
    if binding.variant == "one_or_more_qualified_attack":
        if (tokens := source_counter_attacking_tokens_node_capabilities(effects, target_schema)) is not None:
            return bool(tokens)
    from .room_bindings import EERIE_VARIANT

    if binding.variant == EERIE_VARIANT and len(effects) == 2:
        from ..rules.target_set_result_sequences import target_set_result_sequence_capabilities

        tap, placement = effects
        if (tap.get("op") == "tap_targets" and placement.get("op") == "place_counters_on_targets"
                and placement.get("counter") == "stun" and placement.get("amount") == 1
                and (target_schema or {}).get("up_to") == 1
                and tuple(target_schema.get("types_any", ())) == ("creature",)):
            return bool(target_set_result_sequence_capabilities(
                effects=effects, target_schema=target_schema, mechanic_ids=body_mechanics,
            ))
    if binding.variant == OWN_DOOR_VARIANT:
        from ..rules.node_capability_shapes import fixed_counter_placement_target_set_node_capabilities

        if fixed_counter_placement_target_set_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=body_mechanics,
        ):
            return True
    from ..rules.aggregated_arrival_counters import MATCHED_ARRIVAL_MECHANIC

    if "attack_limit" in (target_schema or {}):
        from ..rules.any_number_target_shapes import any_number_target_node_capabilities
        from ..rules.opponents_attacked import CAPABILITY

        return (
            (binding.event.value, binding.variant, binding.active_zone)
            == ("creature.attacks", "controller_attack_batch", "battlefield")
            and len(effects) == 1 and effects[0].get("op") == "place_counters_on_targets"
            and CAPABILITY in any_number_target_node_capabilities(
                effects=effects, target_schema=target_schema, mechanic_ids=body_mechanics,
            )
        )

    counter_mechanics = {
        "fixed-entry-event-object-counter", "fixed-public-event-source-counter",
        "fixed-public-event-target-counter", "fixed-public-event-set-counter", MATCHED_ARRIVAL_MECHANIC,
    }
    return (
        bool(counter_mechanics.intersection(body_mechanics)) or binding.variant not in noncounter_variants
        or binding.event.value in {"permanent.sacrificed", "card.discarded"} and binding.variant in public_action_variants
    )
