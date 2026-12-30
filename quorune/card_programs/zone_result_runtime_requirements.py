"""Runtime requirements for zone movement, selected subjects, and bound results."""

from __future__ import annotations

from ..rules.hand_inspection_capability_shapes import selected_hand_reveal_discard_runtime_dependencies
from ..rules.invasion_of_gobakhan import trigger_dependencies as inspected_hand_and_attack_dependencies
from ..rules.opposing_hand_creature_exile import opposing_hand_exile_program_dependencies
from ..rules.paradigm import paradigm_runtime_dependencies
from ..rules.token_copy_recipients import target_copy_recipient_runtime_dependencies
from ..rules.spell_self_exile import (
    conditional_spell_return_runtime_dependencies,
    spell_self_bottom_runtime_dependencies, spell_self_exile_runtime_dependencies, spell_self_shuffle_runtime_dependencies,
)


def collect_additional_zone_runtime_requirements(program, required, blockers):
    from ..rules.creature_parity_exile import runtime_dependencies as parity_exile_dependencies

    try:
        required.update(parity_exile_dependencies(program))
    except (KeyError, TypeError, ValueError) as exc:
        blockers.add(f"runtime_creature_parity_exile:invalid:{exc}")

    from ..rules.casting.spell_context import cast_locked_program_dependencies
    from ..rules.snow_mana_search_life import runtime_dependencies as snow_search_life_dependencies
    from ..rules.one_revealed_card_placement import scry_revealed_land_or_draw_runtime_dependencies
    from ..rules.qualified_destruction import same_name_anchored_destruction_runtime_dependencies
    from ..rules.ring_capability_shapes import ring_color_search_runtime_dependencies

    try:
        required.update(cast_locked_program_dependencies(program))
        required.update(snow_search_life_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_cast_locked_amount:invalid:{exc}")
    try:
        required.update(scry_revealed_land_or_draw_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_scry_revealed_land_or_draw:invalid:{exc}")
    try:
        required.update(same_name_anchored_destruction_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_same_name_anchored_destruction:invalid:{exc}")
    try:
        required.update(ring_color_search_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_ring_legendary_color_search:invalid:{exc}")
    from ..ring_model import RING_TEMPTATION_CAPABILITY, RING_TEMPTATION_OPERATION

    if any(effect.get("op") == RING_TEMPTATION_OPERATION for effect in program.effects):
        required.add(RING_TEMPTATION_CAPABILITY)
    from ..compiler.legendary_sorcery_damage import (
        OPTIONAL_REANIMATE_DESTROY_EFFECTS,
        OPTIONAL_REANIMATE_DESTROY_SCHEMA,
    )
    from ..replacement.immutable import thaw_value

    if (
        len(program.effects) == 2
        and [thaw_value(row) for row in program.effects] == list(OPTIONAL_REANIMATE_DESTROY_EFFECTS)
        and thaw_value(program.target_schema) == OPTIONAL_REANIMATE_DESTROY_SCHEMA
    ):
        required.update((
            "zone.reanimate.fixed_target",
            "permanent.destroy.effect",
            "resolution.effect.fixed_homogeneous_target_set",
            "target.revalidate_resolution",
            "zone.change.destination_replacement",
            "zone.exile.resolving_spell",
        ))


def target_death_return_runtime_dependencies(program):
    from ..delayed_object_model import (
        is_target_death_battlefield_return, is_target_death_return_effect,
        target_death_return_node_capabilities, target_death_return_price_is_closed,
    )
    from ..replacement.immutable import FrozenMap
    from ..rules.effect_shape_walkers import nested_effects
    from ..semantic_runtime.activated_abilities import (
        ACTIVATED_ABILITY_CATALOG_HANDLER_ID, activated_abilities_from_descriptors,
    )

    if not any(is_target_death_return_effect(effect) for effect in nested_effects((program.effects, program.handlers))):
        return ()
    required = target_death_return_node_capabilities(
        effects=program.effects, target_schema=program.target_schema,
        mechanic_ids=set(program.coverage) - {"generated_oracle_ir", "activated_ability"},
    )
    price = program.cost_schema
    if (not required or (program.event, program.active_zone) != ("activate", "battlefield")
            or program.event_condition is not None
            or not target_death_return_price_is_closed(price, battlefield=is_target_death_battlefield_return(program.effects[0]))
            or len(program.handlers) != 1 or program.handlers[0].get("handler_id") != ACTIVATED_ABILITY_CATALOG_HANDLER_ID):
        raise ValueError("Death return requires its exact battlefield activation and target")
    ability, = activated_abilities_from_descriptors(program.handlers)
    catalog_price = {name: getattr(ability, name) for name in price if name != "text"}
    catalog_price["text"] = ability.cost_text
    if (ability.mana_ability or ability.sorcery_speed or ability.activation_conditions
            or ability.zones != ("battlefield",) or ability.target_schema != FrozenMap(program.target_schema)
            or FrozenMap(catalog_price) != FrozenMap(price)
            or any((ability.mana_cost_options, ability.waterbend, ability.boast, ability.reconfigure,
                    ability.forecast, ability.crew_threshold, ability.saddle_threshold, ability.power_up,
                    ability.random_discard_payment, ability.mill_library_cost, ability.activation_limit,
                    ability.granting_attachment_payment, ability.ability_local_mana_reduction,
                    ability.generic_reduction_per_legendary_creature, ability.source_counter_placement_cost,
                    ability.variable_colored_reveal_price, ability.announced_x_symbols))):
        raise ValueError("Death return target or mana price differs from its activation catalog")
    return required



def _fixed_modal_stack_spell_target_counter_dependencies(program) -> tuple[str, ...]:
    from collections.abc import Mapping

    from ..compiler.modal_templates import FIXED_CHOOSE_ONE_MODAL_CAPABILITY
    from ..replacement.immutable import thaw_value
    from ..rules.modal_node_capabilities import modal_schema_runtime_dependencies
    from ..stack_spell_targeting import (
        CURRENT_TARGET_COUNTER, CURRENT_TARGET_COUNTER_CAPABILITIES, StackSpellTargetPredicate,
        contains_stack_spell_target_predicate, stack_spell_target_predicate,
    )

    schema = program.target_schema
    if ((program.event, program.active_zone) != ("resolve", "stack")
            or program.effects or program.handlers or program.cost_schema is not None
            or program.event_condition is not None or not isinstance(schema, Mapping)
            or set(schema) != {"mode_count", "modes"}
            or FIXED_CHOOSE_ONE_MODAL_CAPABILITY not in modal_schema_runtime_dependencies(schema)):
        raise ValueError("A nested spell-target subject requires a closed Choose one spell")

    found_counter = False
    for mode in schema["modes"].values():
        if not contains_stack_spell_target_predicate(mode):
            continue
        target = {key: value for key, value in mode.items() if key not in {"effects", "mechanics"}}
        predicate = stack_spell_target_predicate(target)
        if (predicate in {None, StackSpellTargetPredicate.SOURCE}
                or thaw_value(mode["effects"]) != [CURRENT_TARGET_COUNTER]):
            raise ValueError("A modal spell-target subject requires one ordinary counter in its own mode")
        found_counter = True
    if not found_counter:
        raise ValueError("A modal spell-target subject requires its own counter mode")
    return CURRENT_TARGET_COUNTER_CAPABILITIES


def stack_spell_target_counter_runtime_dependencies(program) -> tuple[str, ...]:
    from ..replacement.immutable import thaw_value
    from ..stack_spell_targeting import (
        CURRENT_TARGET_COUNTER, CURRENT_TARGET_COUNTER_CAPABILITIES, StackSpellTargetPredicate,
        contains_stack_spell_target_predicate, stack_spell_target_predicate,
    )

    schema = program.target_schema
    if not contains_stack_spell_target_predicate(schema):
        return ()
    predicate = stack_spell_target_predicate(schema)
    if predicate is None:
        return _fixed_modal_stack_spell_target_counter_dependencies(program)
    event_zone = (program.event, program.active_zone)
    if event_zone not in {("resolve", "stack"), ("activate", "battlefield")}:
        raise ValueError("A spell-target subject requires a closed counter resolution or activation")
    if predicate is StackSpellTargetPredicate.SOURCE and program.event != "activate":
        raise ValueError("A current-source subject requires a battlefield activation")
    effects = tuple(thaw_value(effect) for effect in program.effects)
    if not effects or effects[0] != CURRENT_TARGET_COUNTER:
        raise ValueError("A spell-target subject requires the ordinary counter as its first result")
    if len(effects) == 1:
        return CURRENT_TARGET_COUNTER_CAPABILITIES
    if (program.event != "resolve" or len(effects) != 2
            or effects[1] != {"op": "draw", "player": "$controller", "count": 1, "private": True}
            or type(effects[1].get("count")) is not int or effects[1].get("private") is not True):
        raise ValueError("A counter with a spell-target subject permits only one private draw afterward")
    from ..compiler.program_composition import composed_spell_family_runtime_dependencies

    draw = composed_spell_family_runtime_dependencies(
        program, capability="zone.draw.library_to_hand", mechanic="cr-121-drawing-a-card",
    )
    if not draw:
        raise ValueError("The counter and private draw require exact printed composition")
    return (*CURRENT_TARGET_COUNTER_CAPABILITIES, *draw)



def _announced_zone_activation_checks():
    from ..rules.announced_artifact_sacrifice_return import announced_artifact_sacrifice_program_dependencies
    from ..rules.announced_graveyard_copy import announced_graveyard_copy_runtime_dependencies

    return (
        (announced_graveyard_copy_runtime_dependencies, "announced_graveyard_self_copy"),
        (announced_artifact_sacrifice_program_dependencies, "announced_artifact_sacrifice_return"),
    )



def _library_search_runtime_requirements(program, required, blockers):
    from ..rules.affected_library_search_batch import exile_land_search_runtime_dependencies
    from ..rules.search_random_discard import private_search_random_discard_runtime_dependencies
    from ..rules.all_player_basic_search import runtime_dependencies as collective_search_dependencies

    try:
        required.update(collective_search_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_all_player_basic_search:invalid:{exc}")

    from ..rules.targeted_search_round import target_player_search_runtime_dependencies

    try:
        required.update(target_player_search_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_target_player_private_top_search:invalid:{exc}")

    try:
        required.update(exile_land_search_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_exile_land_search:invalid:{exc}")

    try:
        required.update(private_search_random_discard_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_private_search_random_discard:invalid:{exc}")



def _source_position_and_graveyard_requirements(program):
    from ..rules.artifact_graveyard_departure import departure_artifact_return_runtime_dependencies
    from ..rules.artifact_graveyard_cast_activation import artifact_graveyard_cast_runtime_dependencies
    from ..rules.loot_transform_graveyard import loot_transform_runtime_dependencies
    from ..rules.loyalty_graveyard_cast import loyalty_graveyard_cast_runtime_dependencies
    from ..rules.source_sac_graveyard_cast import runtime_dependencies as source_sac_graveyard_cast_dependencies
    from ..rules.owner_library_position_shapes import owner_library_position_runtime_dependencies
    from ..rules.searched_library_pairs import searched_pair_runtime_dependencies

    return (*owner_library_position_runtime_dependencies(program), *loot_transform_runtime_dependencies(program),
            *loyalty_graveyard_cast_runtime_dependencies(program),
            *source_sac_graveyard_cast_dependencies(program),
            *artifact_graveyard_cast_runtime_dependencies(program),
            *departure_artifact_return_runtime_dependencies(program), *searched_pair_runtime_dependencies(program))



def _linked_zone_move_requirements(program, required, blockers):
    from ..rules.committed_nonland_mill import committed_mill_counter_program_dependencies
    from ..rules.linked_library_imprint import library_imprint_program_dependencies
    from ..rules.linked_color_cast_exile import linked_color_cast_exile_dependencies

    _library_search_runtime_requirements(program, required, blockers)
    from ..rules.linked_graveyard_combat import dependencies as station_graveyard_dependencies

    try:
        required.update(station_graveyard_dependencies(program))
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        blockers.add(f"runtime_linked_graveyard_station:invalid:{exc}")
    try:
        from ..rules.linked_hand_copy_cast import linked_hand_copy_requirements
        from ..rules.linked_hand_mana import linked_hand_mana_program_dependencies
        from ..rules.nonland_imprint_cost import nonland_imprint_cost_program_dependencies
        from ..rules.linked_graveyard_mana import linked_graveyard_mana_program_dependencies

        required.update(library_imprint_program_dependencies(program))
        from ..rules import artifact_model_activation as model
        required.update(model.requirements(program))
        from ..rules.imprint_tokens import requirements as imprint_requirements
        required.update(imprint_requirements(program))
        required.update(linked_hand_copy_requirements(program))
        required.update(linked_hand_mana_program_dependencies(program))
        required.update(nonland_imprint_cost_program_dependencies(program))
        required.update(linked_graveyard_mana_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_linked_library_imprint:invalid:{exc}")
    from ..rules.revealed_legendary_graveyard_treasure import revealed_legendary_treasure_program_dependencies

    try:
        required.update(revealed_legendary_treasure_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_revealed_legendary_treasure:invalid:{exc}")
    try:
        required.update(committed_mill_counter_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_committed_nonland_mill:invalid:{exc}")
    try:
        from ..rules.linked_exile_play import linked_exile_play_dependencies

        required.update(linked_exile_play_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_linked_exile_play:invalid:{exc}")
    try:
        required.update(linked_color_cast_exile_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_linked_color_cast_exile:invalid:{exc}")
    try:
        required.update(_source_position_and_graveyard_requirements(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_owner_library_position:invalid:{exc}")


def _source_bound_zone_move_resolvers():
    from ..rules.sacrifice_battlefield_return import paid_sacrifice_return_program_dependencies
    from ..rules.private_opponent_library_cast_shapes import private_opponent_library_cast_program_dependencies
    from ..rules.source_bound_delayed_return import source_bound_return_runtime_dependencies
    from ..rules.death_battlefield_return import death_battlefield_return_runtime_dependencies
    from ..rules.reanimation_toughness_life import returned_toughness_life_program_dependencies
    from ..rules.discarded_card_exile import discarded_card_exile_runtime_dependencies
    from ..rules.controller_public_counter_amount import controller_public_counter_count_program_dependencies
    from ..rules.hand_or_top_reveal import reveal_program_dependencies
    from ..rules.return_controlled_draw import return_controlled_draw_program_dependencies

    return (
        (return_controlled_draw_program_dependencies, "return_controlled_draw"),
        (controller_public_counter_count_program_dependencies, "controller_public_counter_count"),
        (discarded_card_exile_runtime_dependencies, "discarded_card_exile"),
        (reveal_program_dependencies, "hand_or_library_top_creature_reveal"),
        (private_opponent_library_cast_program_dependencies, 'private_opponent_library_cast'),
        (source_bound_return_runtime_dependencies, 'source_bound_delayed_return'),
        (paid_sacrifice_return_program_dependencies, 'paid_sacrifice_end_step_return'),
        (target_death_return_runtime_dependencies, 'target_death_return_to_hand'),
        (death_battlefield_return_runtime_dependencies, 'death_battlefield_return'),
        (returned_toughness_life_program_dependencies, 'returned_toughness_life'),
    )


def _hand_inspection_resolvers():
    return (
        (selected_hand_reveal_discard_runtime_dependencies, 'selected_hand_reveal_discard'),
        (inspected_hand_and_attack_dependencies, 'inspected_hand_and_attack'),
        (opposing_hand_exile_program_dependencies, 'opposing_hand_creature_exile'),
    )


def _zone_move_counter_and_return_resolvers():
    from ..rules.graveyard_return_subtype_draw import graveyard_return_subtype_draw_runtime_dependencies
    from ..stack_counter import (
        announced_x_counter_runtime_dependencies, controller_poisoned_counter_runtime_dependencies,
        creature_count_counter_runtime_dependencies, greatest_permanent_mv_counter_runtime_dependencies,
        no_mana_spent_counter_runtime_dependencies, other_controller_ability_counter_runtime_dependencies,
        other_controller_spell_counter_runtime_dependencies,
        shared_creature_color_counter_runtime_dependencies,
    )
    from ..rules.aggregated_arrival_counters import matching_arrival_counter_program_dependencies
    from ..counter_placement_sets import (
        source_and_controlled_subtype_program_dependencies, scalar_counter_set_program_dependencies,
    )
    from ..rules.controlled_counter_monstrosity import controlled_counter_monstrosity_runtime_dependencies
    from ..rules.suspect_shapes import harness_infinity_runtime_dependencies
    from ..rules.event_counter_threshold import event_counter_threshold_program_dependencies
    from ..rules.graveyard_card_targets import (
        graveyard_copy_cast_runtime_dependencies,
        opposing_graveyard_return_runtime_dependencies, public_graveyard_return_runtime_dependencies,
        targeted_graveyard_cast_runtime_dependencies,
    )
    from ..rules.controlled_return import controlled_return_runtime_dependencies
    from ..rules.bounce_power_counters import bounce_power_counters_runtime_dependencies
    from ..rules.exile_donate_source import exile_donate_source_runtime_dependencies
    from ..rules.subtype_gy_return_power_life import subtype_gy_return_power_life_runtime_dependencies
    from ..rules.backup_attack_triggers import (
        attack_copy_modified_runtime_dependencies,
        attack_look_top_power_runtime_dependencies,
        attack_reanimate_nonland_runtime_dependencies,
    )
    from ..rules.active_opponent_graveyard_entry import active_opponent_graveyard_entry_runtime_dependencies
    from ..rules.bounty_counter_death_reward import counter_bound_death_reward_runtime_dependencies
    from ..rules.colored_hand_reveal_shrink import colored_hand_reveal_shrink_runtime_dependencies
    from ..rules.copy_single_target_all_others import runtime_dependencies as copy_single_target_runtime_dependencies
    from ..rules.cycling_gy_batch_return import cycling_gy_batch_return_runtime_dependencies
    from ..rules.dual_opponent_offering import dual_opponent_program_dependencies
    from ..rules.dynamic_punisher_sacrifice import dynamic_punisher_sacrifice_runtime_dependencies
    from ..rules.each_player_reveal_mv_loss import each_player_reveal_mv_loss_runtime_dependencies
    from ..rules.extra_turn_player_protection import extra_turn_player_protection_runtime_dependencies
    from ..rules.gy_free_spell_cast_exile import gy_free_spell_cast_exile_runtime_dependencies
    from ..rules.hand_zone_cycling_grant import hand_zone_cycling_grant_runtime_dependencies
    from ..rules.keyword_filtered_gy_return import keyword_filtered_gy_return_runtime_dependencies
    from ..rules.land_search_recipient import land_search_recipient_runtime_dependencies
    from ..rules.life_gained_pay_token import life_gained_pay_token_runtime_dependencies
    from ..rules.opponent_gy_library_reanimate import runtime_dependencies as opponent_gy_library_reanimate_runtime_dependencies
    from ..rules.optional_pay_x_search import optional_pay_x_search_runtime_dependencies
    from ..rules.prowl_paid_etb import alt_cost_paid_etb_program_dependencies
    from ..rules.sac_power_loss_or_penalty import sac_power_loss_or_penalty_runtime_dependencies
    from ..rules.sacrifice_power_emblem import runtime_dependencies as sacrifice_power_emblem_runtime_dependencies
    from ..rules.subtype_sacrifice_reflexive import subtype_sacrifice_reflexive_runtime_dependencies
    from ..rules.turn_died_gy_batch_return import turn_died_gy_batch_return_runtime_dependencies
    from ..rules.variable_mv_gy_exile_token import variable_mv_gy_exile_token_runtime_dependencies
    from ..rules.landfall_plains_return import landfall_return_runtime_dependencies
    from ..rules.sacrifice_battlefield_return import program_dependencies as sacrifice_return_dependencies
    from ..rules.commander_return_choice import commander_return_runtime_dependencies
    from ..rules.void_counter_play import runtime_dependencies as void_play_dependencies
    from ..rules.silver_exile_loyalty import silver_loyalty_runtime_dependencies
    from ..rules.entry_return_capability_shapes import checked_entry_return_runtime_dependencies
    from ..rules.public_zone_move_capability_shapes import (
        artifact_haste_return_program_dependencies, chosen_color_permanent_return_runtime_dependencies,
        chosen_type_tap_state_runtime_dependencies,
        exiled_flashback_hand_runtime_dependencies,
        selected_graveyards_draw_runtime_dependencies,
        targeted_same_turn_graveyard_return_runtime_dependencies,
        target_player_commander_return_program_dependencies,
        triggered_source_exile_runtime_dependencies,
    )
    from ..rules.reanimation_capability_shapes import source_power_reanimation_runtime_dependencies

    return (
        *_source_bound_zone_move_resolvers(),
        (source_and_controlled_subtype_program_dependencies, 'source_and_controlled_subtype_counter'),
        (scalar_counter_set_program_dependencies, 'source_power_combat_counter_set'),
        (controlled_counter_monstrosity_runtime_dependencies, 'controlled_counter_monstrosity'),
        (harness_infinity_runtime_dependencies, "harness_infinity"),
        (event_counter_threshold_program_dependencies, 'event_counter_threshold'),
        (matching_arrival_counter_program_dependencies, 'matching_arrival_counter'),
        (other_controller_ability_counter_runtime_dependencies, 'other_controller_ability_counter'),
        (other_controller_spell_counter_runtime_dependencies, 'other_controller_spell_counter'),
        (no_mana_spent_counter_runtime_dependencies, 'no_mana_spent_counter'),
        (announced_x_counter_runtime_dependencies, 'announced_x_counter'),
        (creature_count_counter_runtime_dependencies, 'creature_count_counter'),
        (controller_poisoned_counter_runtime_dependencies, 'controller_poisoned_counter'),
        (greatest_permanent_mv_counter_runtime_dependencies, 'greatest_permanent_mv_counter'),
        (shared_creature_color_counter_runtime_dependencies, 'shared_creature_color_counter'),
        (stack_spell_target_counter_runtime_dependencies, 'stack_spell_target_counter'),
        (paradigm_runtime_dependencies, 'paradigm'),
        (target_copy_recipient_runtime_dependencies, 'target_copy_recipient'),
        (spell_self_exile_runtime_dependencies, 'spell_self_exile'),
        (spell_self_shuffle_runtime_dependencies, 'spell_self_shuffle'),
        (spell_self_bottom_runtime_dependencies, 'spell_self_bottom'),
        (conditional_spell_return_runtime_dependencies, 'conditional_spell_return'),
        *_hand_inspection_resolvers(),
        (triggered_source_exile_runtime_dependencies, 'triggered_source_exile'),
        (chosen_color_permanent_return_runtime_dependencies, 'chosen_color_permanent_return'),
        (artifact_haste_return_program_dependencies, 'artifact_haste_return'),
        (chosen_type_tap_state_runtime_dependencies, 'chosen_type_tap_state'),
        (exiled_flashback_hand_runtime_dependencies, 'exiled_flashback_hand'),
        (selected_graveyards_draw_runtime_dependencies, 'selected_graveyards_draw'),
        (targeted_same_turn_graveyard_return_runtime_dependencies, 'targeted_same_turn_graveyard_return'),
        (target_player_commander_return_program_dependencies, 'target_player_commander_return'),
        (public_graveyard_return_runtime_dependencies, 'public_graveyard_return'),
        (graveyard_return_subtype_draw_runtime_dependencies, 'graveyard_return_subtype_draw'),
        (opposing_graveyard_return_runtime_dependencies, 'opposing_graveyard_return'),
        (targeted_graveyard_cast_runtime_dependencies, 'targeted_graveyard_cast'),
        (graveyard_copy_cast_runtime_dependencies, 'graveyard_copy_cast'),
        (source_power_reanimation_runtime_dependencies, 'source_power_reanimation'),
        (checked_entry_return_runtime_dependencies, 'checked_entry_return'),
        (controlled_return_runtime_dependencies, 'controlled_return'),
        (bounce_power_counters_runtime_dependencies, 'bounce_power_counters'),
        (exile_donate_source_runtime_dependencies, 'exile_donate_source'),
        (subtype_gy_return_power_life_runtime_dependencies, 'subtype_gy_return_power_life'),
        (attack_reanimate_nonland_runtime_dependencies, 'attack_reanimate_nonland'),
        (attack_copy_modified_runtime_dependencies, 'attack_copy_modified'),
        (attack_look_top_power_runtime_dependencies, 'attack_look_top_power'),
        (active_opponent_graveyard_entry_runtime_dependencies, 'active_opponent_graveyard_entry'),
        (keyword_filtered_gy_return_runtime_dependencies, 'keyword_filtered_gy_return'),
        (each_player_reveal_mv_loss_runtime_dependencies, 'each_player_reveal_mv_loss'),
        (opponent_gy_library_reanimate_runtime_dependencies, 'opponent_gy_library_reanimate'),
        (life_gained_pay_token_runtime_dependencies, 'life_gained_pay_token'),
        (sac_power_loss_or_penalty_runtime_dependencies, 'sac_power_loss_or_penalty'),
        (sacrifice_power_emblem_runtime_dependencies, 'sacrifice_power_emblem'),
        (alt_cost_paid_etb_program_dependencies, 'prowl_paid_etb'),
        (variable_mv_gy_exile_token_runtime_dependencies, 'variable_mv_gy_exile_token'),
        (optional_pay_x_search_runtime_dependencies, 'optional_pay_x_search'),
        (hand_zone_cycling_grant_runtime_dependencies, 'hand_zone_cycling_grant'),
        (dynamic_punisher_sacrifice_runtime_dependencies, 'dynamic_punisher_sacrifice'),
        (turn_died_gy_batch_return_runtime_dependencies, 'turn_died_gy_batch_return'),
        (counter_bound_death_reward_runtime_dependencies, 'bounty_counter_death_reward'),
        (extra_turn_player_protection_runtime_dependencies, 'extra_turn_player_protection'),
        (cycling_gy_batch_return_runtime_dependencies, 'cycling_gy_batch_return'),
        (land_search_recipient_runtime_dependencies, 'land_search_recipient'),
        (colored_hand_reveal_shrink_runtime_dependencies, 'colored_hand_reveal_shrink'),
        (subtype_sacrifice_reflexive_runtime_dependencies, 'subtype_sacrifice_reflexive'),
        (gy_free_spell_cast_exile_runtime_dependencies, 'gy_free_spell_cast_exile'),
        (copy_single_target_runtime_dependencies, 'copy_single_target_all_others'),
        (dual_opponent_program_dependencies, 'dual_opponent_offering'),
        *_entry_and_departure_result_resolvers(),
        (landfall_return_runtime_dependencies, 'landfall_plains_graveyard_return'),
        (sacrifice_return_dependencies, 'sacrifice_battlefield_return'),
        (commander_return_runtime_dependencies, 'commander_return'),
        (void_play_dependencies, 'void_counter_play'),
        (silver_loyalty_runtime_dependencies, 'silver_exile_loyalty'),
    )


def _zone_move_copy_and_control_resolvers():
    from ..public_zone_moves import stack_spell_exile_runtime_dependencies
    from ..rules.opponent_spell_or_permanent_return import opponent_spell_or_permanent_return_runtime_dependencies
    from ..rules.mill_capability_shapes import committed_mill_followup_program_dependencies
    from ..rules.impulse_access_capability_shapes import goblin_death_cast_dependencies
    from ..rules.impulse_spawn_settlement import upkeep_exile_type_tokens_program_dependencies
    from ..rules.milled_permanent_recovery import milled_permanent_recovery_runtime_dependencies
    from ..rules.destruction_regeneration_capability_shapes import kicked_entry_destruction_runtime_dependencies
    from ..rules.opponent_greatest_power_destruction import greatest_power_destruction_runtime_dependencies
    from ..rules.opponent_greatest_power_exile import greatest_power_exile_runtime_dependencies
    from ..rules.greatest_power_target_shapes import greatest_power_target_runtime_dependencies
    from ..rules.chosen_color_target_shapes import chosen_color_target_runtime_dependencies
    from ..rules.chosen_type_target_shapes import chosen_creature_type_target_runtime_dependencies
    from ..rules.temporary_self_copy import temporary_creature_copy_set_runtime_dependencies, temporary_self_copy_runtime_dependencies
    from ..rules.temporary_copy_subject import temporary_copy_subject_runtime_dependencies
    from ..rules.persistent_public_copy import controlled_artifact_copy_runtime_dependencies, persistent_public_copy_runtime_dependencies
    from ..rules.linked_exile_copy import linked_exile_copy_runtime_dependencies
    from ..rules.announced_artifact_copy import announced_artifact_copy_runtime_dependencies
    from ..rules.graveyard_exile_copy import graveyard_exile_copy_runtime_dependencies
    from ..rules.land_self_copy import land_self_copy_runtime_dependencies
    from ..rules.temporary_occurrence_copy import temporary_occurrence_copy_runtime_dependencies
    from ..rules.token_creation_capability_shapes import graveyard_target_token_copy_runtime_dependencies
    from ..rules.control_capability_shapes import (
        permanent_control_exchange_runtime_dependencies, two_controller_creature_transfer_runtime_dependencies,
    )
    from ..rules.library_bottom_results import library_bottom_result_runtime_dependencies
    from ..rules.reveal_until_reflexive import reveal_until_reflexive_runtime_dependencies
    from ..rules.recipient_control_shapes import recipient_control_runtime_dependencies
    from ..rules.owner_departure_tokens import owner_departure_token_runtime_dependencies
    from ..rules.owner_control_shapes import owner_control_runtime_dependencies
    from ..rules.reanimation_capability_shapes import event_battlefield_return_runtime_dependencies
    from ..rules.enchanted_departure_events import enchanted_departure_return_runtime_dependencies
    from ..rules.targeted_exile_token_results import non_salamander_exile_token_runtime_dependencies
    from ..rules.attached_death_reattachment import attached_death_runtime_dependencies

    return (
        (stack_spell_exile_runtime_dependencies, 'stack_spell_exile'),
        (opponent_spell_or_permanent_return_runtime_dependencies, 'opponent_spell_or_permanent_return'),
        (committed_mill_followup_program_dependencies, 'milled_creature_tokens'),
        (goblin_death_cast_dependencies, 'goblin_death_cast'),
        (upkeep_exile_type_tokens_program_dependencies, 'upkeep_exile_type_tokens'),
        (milled_permanent_recovery_runtime_dependencies, 'milled_permanent_recovery'),
        (kicked_entry_destruction_runtime_dependencies, 'kicked_entry_destruction'),
        (greatest_power_destruction_runtime_dependencies, 'opponent_greatest_power_destruction'),
        (greatest_power_exile_runtime_dependencies, 'opponent_greatest_power_exile'),
        (greatest_power_target_runtime_dependencies, 'greatest_power_creature_target'),
        (chosen_creature_type_target_runtime_dependencies, 'source_chosen_creature_type_target'),
        (chosen_color_target_runtime_dependencies, 'source_chosen_color_target'),
        (temporary_self_copy_runtime_dependencies, 'temporary_self_copy'),
        (linked_exile_copy_runtime_dependencies, 'linked_exile_self_copy'),
        (announced_artifact_copy_runtime_dependencies, 'announced_artifact_self_copy'),
        *_announced_zone_activation_checks(),
        (graveyard_exile_copy_runtime_dependencies, 'graveyard_exile_self_copy'),
        (land_self_copy_runtime_dependencies, 'land_self_copy'),
        (temporary_creature_copy_set_runtime_dependencies, 'temporary_creature_copy_set'),
        (temporary_copy_subject_runtime_dependencies, 'temporary_copy_subject'),
        (persistent_public_copy_runtime_dependencies, 'persistent_public_copy'),
        (controlled_artifact_copy_runtime_dependencies, 'controlled_artifact_copy'),
        (temporary_occurrence_copy_runtime_dependencies, 'temporary_occurrence_copy'),
        (graveyard_target_token_copy_runtime_dependencies, 'graveyard_target_token_copy'),
        (recipient_control_runtime_dependencies, 'recipient_control'),
        (owner_departure_token_runtime_dependencies, 'owner_departure_token'),
        (permanent_control_exchange_runtime_dependencies, 'permanent_control_exchange'),
        (two_controller_creature_transfer_runtime_dependencies, 'two_controller_creature_transfer'),
        (library_bottom_result_runtime_dependencies, 'library_bottom_creature_result'),
        (reveal_until_reflexive_runtime_dependencies, 'reveal_until_reflexive'),
        (owner_control_runtime_dependencies, 'owner_control'),
        (event_battlefield_return_runtime_dependencies, 'attached_event_battlefield_return'),
        (enchanted_departure_return_runtime_dependencies, 'enchanted_departure_return'),
        (non_salamander_exile_token_runtime_dependencies, 'non_salamander_exile_token'),
        (attached_death_runtime_dependencies, 'attached_death_reattachment'),
    )


def _zone_move_runtime_requirements(program, required, blockers):

    _linked_zone_move_requirements(program, required, blockers)

    for resolver, label in (
        *_zone_move_counter_and_return_resolvers(),
        *_zone_move_copy_and_control_resolvers(),
    ):
        try:
            required.update(resolver(program))
        except (ValueError, TypeError) as exc:
            blockers.add(f'runtime_{label}:invalid:{exc}')
    from ..rules.currency_converter_linked import linked_discard_exile_runtime_dependencies
    try:
        required.update(linked_discard_exile_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f'runtime_linked_discard_exile_token:invalid:{exc}')
    from ..rules.ascent_of_the_worthy import ascent_runtime_dependencies
    try:
        required.update(ascent_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f'runtime_ascent_of_the_worthy:invalid:{exc}')
    from ..rules.rottenmouth_viper import blight_punisher_runtime_dependencies
    try:
        required.update(blight_punisher_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f'runtime_rottenmouth_viper:invalid:{exc}')
    from ..rules.scheduled_upkeep_counter_toggle_reflexive import (
        upkeep_counter_toggle_program_dependencies,
    )
    from ..rules.scheduled_end_step_life_loss_draw import (
        end_step_life_loss_draw_program_dependencies,
    )
    from ..rules.flying_attack_dragon_transform import (
        flying_attack_dragon_runtime_dependencies,
    )
    from ..rules.countered_creature_dies_delayed_return import (
        countered_death_return_runtime_dependencies,
    )
    from ..rules.monarch_combat_hand_tax import (
        monarch_combat_hand_tax_runtime_dependencies,
    )
    from ..rules.will_of_the_council_etb import (
        will_of_the_council_etb_runtime_dependencies,
    )
    from ..rules.cast_coin_bounce_or_copy import (
        cast_coin_bounce_or_copy_program_dependencies,
    )
    from ..rules.cast_from_hand_attacked_rebound import (
        grant_spell_rebound_program_dependencies,
    )
    from ..rules.mutate_exile_until_permanent import (
        mutate_exile_until_permanent_runtime_dependencies,
    )
    from ..rules.dynamic_scavenge import (
        dynamic_scavenge_runtime_dependencies,
    )
    for resolver, label in (
        (upkeep_counter_toggle_program_dependencies, 'scheduled_upkeep_counter_toggle'),
        (end_step_life_loss_draw_program_dependencies, 'scheduled_end_step_life_loss_draw'),
        (flying_attack_dragon_runtime_dependencies, 'flying_attack_dragon_transform'),
        (countered_death_return_runtime_dependencies, 'countered_creature_dies_delayed_return'),
        (monarch_combat_hand_tax_runtime_dependencies, 'monarch_combat_hand_tax'),
        (will_of_the_council_etb_runtime_dependencies, 'will_of_the_council_etb'),
        (cast_coin_bounce_or_copy_program_dependencies, 'cast_coin_bounce_or_copy'),
        (grant_spell_rebound_program_dependencies, 'grant_spell_rebound'),
        (mutate_exile_until_permanent_runtime_dependencies, 'mutate_exile_until_permanent'),
        (dynamic_scavenge_runtime_dependencies, 'dynamic_scavenge'),
    ):
        try:
            required.update(resolver(program))
        except (ValueError, TypeError) as exc:
            blockers.add(f'runtime_{label}:invalid:{exc}')


def is_closed_target_death_return_program(program) -> bool:
    from ..delayed_object_model import TARGET_DEATH_BATTLEFIELD_CAPABILITY, TARGET_DEATH_RETURN_CAPABILITY

    if not {TARGET_DEATH_BATTLEFIELD_CAPABILITY, TARGET_DEATH_RETURN_CAPABILITY}.intersection(program.capability_dependencies):
        return False
    try:
        required = target_death_return_runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def _entry_and_departure_result_resolvers():
    """Resolve permanent entry, combat and subsequent zone transitions in declaration order."""
    from ..rules.enchanted_death_lesser_mv_hand import enchanted_death_lesser_mv_runtime_dependencies
    from ..rules.opponent_attack_treasure_trigger import opponent_attack_treasure_program_dependencies
    from ..rules.unplayed_opponent_land_entry import unplayed_opponent_land_entry_program_dependencies
    from ..rules.planeswalker_entry_loyalty_counter import planeswalker_entry_loyalty_program_dependencies
    from ..rules.graveyard_upkeep_die_roll import graveyard_upkeep_die_roll_runtime_dependencies
    from ..rules.alone_combat_death_exile import alone_combat_death_exile_program_dependencies
    from ..rules.nontoken_subtype_death_or_damage import nontoken_subtype_death_or_damage_program_dependencies
    from ..rules.etb_hand_exile_until_ltb import (
        etb_hand_exile_runtime_dependencies,
        ltb_hand_return_runtime_dependencies,
    )
    from ..rules.etb_opponent_sacrifice_unless_pay import (
        etb_opponent_sacrifice_unless_pay_runtime_dependencies,
    )
    from ..rules.etb_each_kind_counter_adjust import etb_each_kind_counter_adjust_runtime_dependencies
    from ..rules.etb_sacrifice_unless_random_discard import etb_sacrifice_unless_random_discard_runtime_dependencies
    from ..rules.reveal_hand_draw_per_match import reveal_hand_draw_per_match_runtime_dependencies
    from ..rules.each_player_draw_up_to_or_gain_life import each_player_draw_up_to_or_gain_life_runtime_dependencies
    from ..rules.tap_any_number_creatures_gain_life import tap_any_number_creatures_gain_life_runtime_dependencies
    from ..rules.exile_self_and_nonflying_attacker import exile_self_and_nonflying_attacker_program_dependencies
    from ..rules.end_step_damaged_opponent_counter import register_end_step_damaged_opponent_counter_capabilities
    from ..rules.end_step_combat_name_life_loss import register_end_step_combat_name_life_loss_capabilities
    from ..rules.etb_each_may_discard_search_basic import etb_each_may_discard_search_basic_runtime_dependencies
    from ..rules.dies_distribute_source_counters import register_dies_distribute_source_counters_capabilities
    from ..rules.dies_create_token_triggers import dies_create_token_runtime_dependencies
    from ..rules.etb_if_madness_paid_return_gy import etb_if_madness_paid_return_gy_runtime_dependencies
    from ..rules.variable_kicker_effects import variable_kicker_runtime_dependencies
    from ..rules.etb_grouped_target_counters import etb_grouped_target_counters_runtime_dependencies
    from ..rules.etb_divided_damage_per_controller_power import etb_divided_damage_runtime_dependencies
    from ..rules.adjust_time_counter_choice import adjust_time_counter_choice_runtime_dependencies
    from ..rules.adjust_time_counters import adjust_time_counters_runtime_dependencies
    from ..rules.return_nonland_or_suspended import return_nonland_or_suspended_runtime_dependencies
    from ..rules.hand_historic_cycling_grant import hand_historic_cycling_grant_runtime_dependencies
    from ..rules.cycling_alt_cost import cycling_alt_cost_runtime_dependencies
    from ..rules.combat_damage_remove_time_counters import combat_damage_remove_time_counters_runtime_dependencies
    from ..rules.vehicle_crew_attack_tokens import vehicle_attack_crew_treasure_program_dependencies
    from ..rules.opponent_turn_spell_suspend import opponent_turn_spell_suspend_runtime_dependencies
    from ..rules.suspend_cost_hand_cast import suspend_cost_hand_cast_runtime_dependencies
    from ..rules.partner_reference_triggers import (
        partner_cast_draw_program_dependencies,
        saga_reveal_partner_program_dependencies,
    )
    from ..rules.external_suspend_grant import external_suspend_grant_program_dependencies
    from ..rules.opponent_choose_lone_blocker import opponent_choose_lone_blocker_program_dependencies
    from ..rules.search_opp_lib_onto_bf import search_opp_lib_onto_bf_runtime_dependencies
    from ..rules.search_lib_any_number_exile import search_lib_any_number_exile_runtime_dependencies

    return (
        (enchanted_death_lesser_mv_runtime_dependencies, 'enchanted_death_lesser_mv_hand'),
        (opponent_attack_treasure_program_dependencies, 'opponent_attack_treasure_trigger'),
        (unplayed_opponent_land_entry_program_dependencies, 'unplayed_opponent_land_entry'),
        (planeswalker_entry_loyalty_program_dependencies, 'planeswalker_entry_loyalty_counter'),
        (graveyard_upkeep_die_roll_runtime_dependencies, 'graveyard_upkeep_die_roll'),
        (alone_combat_death_exile_program_dependencies, 'alone_combat_death_exile'),
        (nontoken_subtype_death_or_damage_program_dependencies, 'nontoken_subtype_death_or_damage'),
        (etb_opponent_sacrifice_unless_pay_runtime_dependencies, 'etb_opponent_sacrifice_unless_pay'),
        (etb_hand_exile_runtime_dependencies, 'etb_hand_exile_until_ltb'),
        (ltb_hand_return_runtime_dependencies, 'ltb_hand_return_linked'),
        (etb_each_kind_counter_adjust_runtime_dependencies, 'etb_each_kind_counter_adjust'),
        (etb_sacrifice_unless_random_discard_runtime_dependencies, 'etb_sacrifice_unless_random_discard'),
        (reveal_hand_draw_per_match_runtime_dependencies, 'reveal_hand_draw_per_match'),
        (each_player_draw_up_to_or_gain_life_runtime_dependencies, 'each_player_draw_up_to_or_gain_life'),
        (tap_any_number_creatures_gain_life_runtime_dependencies, 'tap_any_number_creatures_gain_life'),
        (exile_self_and_nonflying_attacker_program_dependencies, 'exile_self_and_nonflying_attacker'),
        (register_end_step_damaged_opponent_counter_capabilities, 'end_step_damaged_opponent_counter'),
        (register_end_step_combat_name_life_loss_capabilities, 'end_step_combat_name_life_loss'),
        (etb_each_may_discard_search_basic_runtime_dependencies, 'etb_each_may_discard_search_basic'),
        (register_dies_distribute_source_counters_capabilities, 'dies_distribute_source_counters'),
        (dies_create_token_runtime_dependencies, 'dies_create_token_triggers'),
        (etb_if_madness_paid_return_gy_runtime_dependencies, 'etb_if_madness_paid_return_gy'),
        (variable_kicker_runtime_dependencies, 'variable_kicker_effects'),
        (etb_grouped_target_counters_runtime_dependencies, 'etb_grouped_target_counters'),
        (etb_divided_damage_runtime_dependencies, 'etb_divided_damage_per_controller_power'),
        (adjust_time_counter_choice_runtime_dependencies, 'adjust_time_counter_choice'),
        (adjust_time_counters_runtime_dependencies, 'adjust_time_counters'),
        (return_nonland_or_suspended_runtime_dependencies, 'return_nonland_or_suspended'),
        (hand_historic_cycling_grant_runtime_dependencies, 'hand_historic_cycling_grant'),
        (cycling_alt_cost_runtime_dependencies, 'cycling_alt_cost'),
        (combat_damage_remove_time_counters_runtime_dependencies, 'combat_damage_remove_time_counters'),
        (vehicle_attack_crew_treasure_program_dependencies, 'vehicle_attack_crew_treasure'),
        (partner_cast_draw_program_dependencies, 'partner_reference_cast_draw'),
        (saga_reveal_partner_program_dependencies, 'saga_reveal_until_partner'),
        (external_suspend_grant_program_dependencies, 'external_suspend_grant'),
        (opponent_turn_spell_suspend_runtime_dependencies, 'opponent_turn_spell_suspend'),
        (suspend_cost_hand_cast_runtime_dependencies, 'cast_hand_spell_for_suspend_cost'),
        (opponent_choose_lone_blocker_program_dependencies, 'opponent_choose_lone_blocker'),
        (search_opp_lib_onto_bf_runtime_dependencies, 'search_opp_lib_onto_bf'),
        (search_lib_any_number_exile_runtime_dependencies, 'search_lib_any_number_exile'),
    )
