from __future__ import annotations

"""Closed special effect shapes sharing generated-program promotion."""

from ..rules.opponent_total_free_cast import runtime_dependencies as opponent_total_free_cast_dependencies
from ..rules.self_return_capability_shapes import fixed_self_return_node_capabilities


def _is_closed_fixed_library_selection_program(program):
    from ..rules.library_selection_capability_shapes import fixed_library_selection_node_capabilities

    required = set(fixed_library_selection_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    ))
    return bool(required) and required.issubset(program.capability_dependencies)


def _is_closed_variable_library_selection_program(program):
    if len(program.effects) != 1 or program.effects[0].get("op") != "variable_library_selection":
        return False
    if "variable-library-selection" not in program.coverage:
        return False
    effect = program.effects[0]
    try:
        from ..variable_library_selection_model import variable_library_selection_payload_dependencies
        from ..card_programs.descriptor_requirements import typed_result_amount_runtime_dependencies

        required = set(variable_library_selection_payload_dependencies(effect))
        required.update(typed_result_amount_runtime_dependencies(
            effect.get("look_count"), mechanics=tuple(program.coverage),
        ))
    except (KeyError, TypeError, ValueError):
        return False
    return bool(required) and required.issubset(program.capability_dependencies)


def _is_closed_typed_combat_or_loyalty_result(program):
    from ..semantic_choices.sector_selection import sector_program_dependencies
    from ..rules.tribal_sacrifice import dependencies as tribal_dependencies
    from ..rules.sacrifice_return_monarch import dependencies as owner_return_dependencies
    from ..rules.master_warcraft import runtime_dependencies as combat_override_dependencies
    from ..rules.mythos_keep_types import runtime_dependencies as mythos_dependencies
    from ..rules.narset_discard_reflexive import runtime_dependencies as discard_dependencies
    from ..rules.nonland_discard_counters import runtime_dependencies as nonland_discard_dependencies
    from ..rules.narset_loyalty_mana import runtime_dependencies as loyalty_mana_dependencies
    from ..rules.opponent_block_control import runtime_dependencies as block_dependencies
    from ..rules.opponent_defensive_removal import runtime_dependencies as defensive_dependencies
    from ..rules.sacrificed_source_inheritance import runtime_dependencies as inheritance_dependencies
    from ..rules.floating_shield import runtime_dependencies as sacrificed_color_dependencies

    for resolver in (sector_program_dependencies, owner_return_dependencies, tribal_dependencies, combat_override_dependencies,
                     block_dependencies, loyalty_mana_dependencies, discard_dependencies, mythos_dependencies,
                     defensive_dependencies, inheritance_dependencies, sacrificed_color_dependencies,
                     nonland_discard_dependencies):
        try:
            required = resolver(program)
        except (TypeError, ValueError, KeyError):
            return False
        if required:
            return set(required) <= set(program.capability_dependencies)
    return False


def direct_effect_program_is_closed(program):
    """Recognize direct effect owners before composing instructions."""
    from ..activation_x import announced_artifact_tap_dependencies
    from ..rules.extra_turn_shapes import turn_reversal_runtime_dependencies
    from ..rules import sacrifice_power_emblem
    from ..rules.active_opponent_graveyard_entry import (
        is_active_opponent_graveyard_entry_effect, is_closed_active_opponent_entry,
    )

    if any(is_active_opponent_graveyard_entry_effect(effect) for effect in program.effects):
        return is_closed_active_opponent_entry(program)
    if any(sacrifice_power_emblem.uses_effect(effect) for effect in program.effects):
        from ..emblem_program_model import EMBLEM_PROGRAM_CAPABILITY

        return (
            EMBLEM_PROGRAM_CAPABILITY in program.capability_dependencies
            and sacrifice_power_emblem.is_closed(program)
        )
    try:
        if turn_reversal_runtime_dependencies(program):
            return True
        selected_tap = announced_artifact_tap_dependencies(program)
    except (ValueError, TypeError, KeyError):
        return False
    if selected_tap:
        return set(selected_tap) <= set(program.capability_dependencies)
    from ..opponent_library_exile_model import SELF_DAMAGE_PRIVATE_TOP_CAPABILITY
    from ..rules.event_subscriptions import EXILE_PLAY_PROTECTION_CAPABILITY
    if {SELF_DAMAGE_PRIVATE_TOP_CAPABILITY, EXILE_PLAY_PROTECTION_CAPABILITY}.intersection(program.capability_dependencies):
        from ..rules.event_subscriptions import physical_card_play_runtime_dependencies
        from ..rules.opponent_library_exile_triggers import library_exile_trigger_runtime_dependencies

        try:
            required = (physical_card_play_runtime_dependencies(program)
                        if EXILE_PLAY_PROTECTION_CAPABILITY in program.capability_dependencies
                        else library_exile_trigger_runtime_dependencies(program))
        except (KeyError, ValueError, TypeError):
            return False
        return bool(required) and set(required) <= set(program.capability_dependencies)
    from ..rules.same_turn_life_gain_loss import is_closed as is_closed_life_gain_loss

    from ..counter_placement_event_model import uses_placement_copy, placement_copy_dependencies
    if uses_placement_copy(program):
        try:
            return set(placement_copy_dependencies(program)) <= set(program.capability_dependencies)
        except (KeyError, TypeError, ValueError):
            return False
    from ..rules.source_time_reward import program_dependencies as time_reward_dependencies
    if time_reward_dependencies(program):
        return True
    from .conditional_activations import is_closed_conditional_activation
    if is_closed_conditional_activation(program):
        return True
    if is_closed_life_gain_loss(program):
        return True
    counter_result = _counter_and_permanent_result_closure(program)
    if counter_result is not None:
        return counter_result
    from ..rules.currency_converter_linked import (
        linked_discard_exile_runtime_dependencies,
        uses_linked_discard_exile,
        uses_spend_linked_exile,
    )

    if any(uses_linked_discard_exile(e) or uses_spend_linked_exile(e) for e in program.effects):
        try:
            required = linked_discard_exile_runtime_dependencies(program)
        except (TypeError, ValueError, KeyError):
            return False
        return bool(required) and set(required) <= set(program.capability_dependencies)
    from ..rules.ascent_of_the_worthy import (
        ascent_runtime_dependencies,
        uses_creature_redirection_next_turn,
        uses_flying_angel_warrior_reanimation,
    )

    if any(
        uses_creature_redirection_next_turn(e) or uses_flying_angel_warrior_reanimation(e)
        for e in program.effects
    ):
        try:
            required = ascent_runtime_dependencies(program)
        except (TypeError, ValueError, KeyError):
            return False
        return bool(required) and set(required) <= set(program.capability_dependencies)
    from ..rules.combat_damage_reflection import (
        eye_mirror_runtime_dependencies,
        uses_eye_for_an_eye,
        uses_mirror_strike,
    )

    if any(uses_eye_for_an_eye(e) or uses_mirror_strike(e) for e in program.effects):
        try:
            required = eye_mirror_runtime_dependencies(program)
        except (TypeError, ValueError, KeyError):
            return False
        return bool(required) and set(required) <= set(program.capability_dependencies)
    from ..rules.rottenmouth_viper import (
        blight_punisher_runtime_dependencies,
        uses_blight_punisher,
    )

    if any(uses_blight_punisher(e) for e in program.effects):
        try:
            required = blight_punisher_runtime_dependencies(program)
        except (TypeError, ValueError, KeyError):
            return False
        return bool(required) and set(required) <= set(program.capability_dependencies)
    from ..extra_combat_model import is_closed_main_combat_spell
    from ..rules.event_damage_sources import is_closed_combat_damage_other_opponents_program
    from ..rules.commander_entry_counter_riders import FIELD as COMMANDER_COUNTER_RIDERS, program_dependencies
    from ..rules.linked_loyalty_emblem import is_closed_linked_loyalty_emblem_program
    from ..rules.attacker_cadet import is_closed_cadet_activation

    if (_is_closed_typed_combat_or_loyalty_result(program) or is_closed_linked_loyalty_emblem_program(program)
            or is_closed_cadet_activation(program)):
        return True

    if any(COMMANDER_COUNTER_RIDERS in effect for effect in program.effects):
        try:
            required = program_dependencies(program)
        except (TypeError, ValueError, KeyError):
            return False
        return bool(required) and set(required) <= set(program.capability_dependencies)

    if any("combat_departure_v1" in e for e in program.effects):
        from ..rules.combat_departure import dependencies as combat_departure_dependencies

        try:
            required = combat_departure_dependencies(program)
        except (ValueError, TypeError, KeyError):
            return False
        return bool(required) and set(required) <= set(program.capability_dependencies)

    if is_closed_combat_damage_other_opponents_program(program):
        return True

    if is_closed_main_combat_spell(program):
        return True
    from ..extra_combat_model import protected_goad_combat_dependencies
    protected = protected_goad_combat_dependencies(program.effects, program.target_schema)
    if protected:
        return ((program.event, program.active_zone) == ("resolve", "stack")
                and program.ability_id.startswith("spell:") and not program.handlers
                and program.event_condition is None and program.cost_schema is None
                and set(protected) <= set(program.capability_dependencies))
    from ..rules.controller_color_damage_protection import is_closed_controller_color_damage_protection
    if is_closed_controller_color_damage_protection(program):
        return True
    return _direct_action_program_is_closed(program)


def _direct_action_program_is_closed(program):
    from ..rules.gift_card_spells import is_closed_gift_card_spell
    from ..rules.main_phase_creature_cohort import is_closed_creature_cohort_addendum_program
    from ..rules.gift_fish_spells import is_closed_gift_fish_spell
    from ..rules.all_player_turn_rules import is_closed_turn_land_mana_trigger_program
    from ..rules.amass_capability_shapes import is_closed_amass_then_hexproof_program
    from ..rules.apnap_library_reveals import is_closed_library_reveal_round_program
    if is_closed_library_reveal_round_program(program):
        return True
    from ..rules.announced_x_draw_replacement import is_closed_announced_x_draw_replacement
    if is_closed_announced_x_draw_replacement(program):
        return True
    from ..rules.announced_x_token_threshold import is_closed_announced_x_token_threshold
    if is_closed_announced_x_token_threshold(program):
        return True
    from ..rules.announced_x_control_copy import is_closed as control_copy_is_closed
    if control_copy_is_closed(program):
        return True
    from ..rules.gift_counter_spells import is_closed_gift_counter_spell
    from ..rules.gift_graveyard_spells import is_closed as is_closed_gift_graveyard_spell
    from ..rules.creature_parity_exile import closed as closed_parity_exile
    if closed_parity_exile(program):
        return True
    from ..rules.exile_count_reveal import closed as closed_exile_reveal
    if closed_exile_reveal(program):
        return True
    from ..rules.main_phase_combats import is_closed_main_phase_combat_program
    if is_closed_main_phase_combat_program(program):
        return True
    from ..rules.paid_entrant_artifact_copy import is_closed_paid_entrant_artifact_copy_program
    from ..rules.paid_sacrifice_copy import is_closed_paid_sacrifice_copy_program
    from ..rules.ordered_source_owner_hand_entry import is_closed_ordered_source_owner_hand_entry

    if is_closed_ordered_source_owner_hand_entry(program):
        return True
    from ..rules.directional_control import is_closed_directional_control_program

    if is_closed_directional_control_program(program):
        return True
    from ..rules.next_turn_attack_restrictions import is_closed_directional_attack_program

    if is_closed_directional_attack_program(program):
        return True
    if (is_closed_paid_sacrifice_copy_program(program)
            or is_closed_paid_entrant_artifact_copy_program(program)
            or is_closed_gift_card_spell(program)
            or is_closed_creature_cohort_addendum_program(program)
            or is_closed_gift_fish_spell(program)
            or is_closed_turn_land_mana_trigger_program(program)
            or is_closed_amass_then_hexproof_program(program)
            or is_closed_gift_counter_spell(program)
            or is_closed_gift_graveyard_spell(program)):
        return True
    from ..rules.fixed_opponent_land_search import opponent_land_search_program_dependencies
    from ..rules.created_token_fights import created_token_fight_program_dependencies
    from ..rules.repeated_apnap_payment import payment_round_program_dependencies
    from ..rules.all_player_basic_search import runtime_dependencies as collective_search_dependencies

    try:
        required = collective_search_dependencies(program)
        if required:
            return set(required) <= set(program.capability_dependencies)
        required = opponent_total_free_cast_dependencies(program)
        if required:
            return set(required) <= set(program.capability_dependencies)
        if (opponent_land_search_program_dependencies(program)
                or payment_round_program_dependencies(program)
                or created_token_fight_program_dependencies(program)):
            return True
    except (TypeError, ValueError, KeyError):
        pass
    from ..rules.cast_x_zone_searches import is_closed_x_zone_search_program
    from ..rules.named_searches import is_closed_named_zone_search_program
    from ..rules.owned_commander_battlefield_return import generated_commander_return_is_closed
    from ..rules.owned_commander_amount import is_closed_owned_commander_amount_program
    from ..rules.void_counter_play import is_closed_void_counter_play_program
    from ..rules.silver_exile_loyalty import is_closed_silver_loyalty_program
    from ..rules.target_graveyard_escape import is_closed_target_graveyard_escape_program
    from ..rules.target_graveyard_flashback import (
        is_closed_graveyard_flashback_set_program, is_closed_target_graveyard_flashback_program,
    )
    from ..rules.owned_graveyard_turn_play import is_closed_graveyard_turn_play_program
    from ..rules.resolved_graveyard_creature_cast import is_closed_graveyard_creature_grant_program
    from ..rules.linked_death_cast import closed as closed_linked_death_cast
    from ..rules.opponents_graveyards_exile_cast import is_closed_exile_pool_program
    from ..rules.paid_artifact_library_search import is_closed_paid_artifact_search_program
    from ..rules.borg_assimilation import is_closed as is_closed_borg_assimilation
    from ..rules.bounded_stack_copy import is_closed as is_closed_bounded_stack_copy
    from ..rules.announced_damage_draw import is_closed as is_closed_announced_damage_draw
    from ..rules.contract_aura_token import is_closed as is_closed_contract_aura
    from ..rules.damage_discard_sacrifice import is_closed as is_closed_damage_discard_sacrifice
    from ..rules.sorcerer_class_cast_damage import is_closed as is_closed_sorcerer_class_damage
    from ..rules.discarded_creature_zombie_copy import is_closed as is_closed_discarded_creature_copy
    from ..rules.mixed_owner_library_choice import is_closed as is_closed_mixed_owner_library
    from ..rules.text_box_exchange import is_closed as is_closed_text_box_exchange
    from ..rules.mixed_target_ordered_results import is_closed as is_closed_mixed_target_results
    from ..rules.postcombat_damage_life_draw import is_closed as is_closed_postcombat_damage_life_draw
    from ..rules.paired_damage_loss import is_closed as is_closed_paired_loss
    from ..rules.combat_damage_zones import is_closed as closed_combat_zones
    from ..rules.cast_random_damage import is_closed as is_closed_random_cast
    from ..rules.karazikar_attacks import is_closed as is_closed_karazikar_attack
    from ..rules.loyalty_attachment import is_closed_loyalty_attachment_program
    from ..rules.tyvar_elf_emblem import is_closed as is_closed_elf_emblem
    from ..rules.tyvar_elf_loyalty import is_closed as is_closed_elf_plus
    from ..rules.enchantment_loyalty_results import is_closed_enchantment_loyalty_program
    from ..rules.loyalty_stun import is_closed_announced_stun_program
    from ..rules.surveil_nonland_return import is_closed_recovery_surveil_program
    from ..rules.grouped_controller_tap_state import is_closed_grouped_loyalty_program
    from ..rules.paid_creature_library_search import is_closed_paid_creature_search_program
    from ..rules.qualified_library_cast import is_closed_qualified_library_cast_program
    if (is_closed_paid_artifact_search_program(program) or is_closed_paid_creature_search_program(program)
            or is_closed_x_zone_search_program(program) or is_closed_loyalty_attachment_program(program)
            or is_closed_borg_assimilation(program) or is_closed_bounded_stack_copy(program)
            or is_closed_announced_damage_draw(program) or is_closed_sorcerer_class_damage(program)
            or is_closed_discarded_creature_copy(program) or is_closed_mixed_owner_library(program)
            or is_closed_text_box_exchange(program)
            or is_closed_postcombat_damage_life_draw(program) or is_closed_karazikar_attack(program) or closed_combat_zones(program) or is_closed_random_cast(program) or is_closed_paired_loss(program)
            or is_closed_contract_aura(program) or is_closed_damage_discard_sacrifice(program)
            or is_closed_mixed_target_results(program)
            or is_closed_qualified_library_cast_program(program)
            or is_closed_elf_emblem(program) or is_closed_elf_plus(program)
            or is_closed_enchantment_loyalty_program(program)
            or is_closed_announced_stun_program(program) or is_closed_recovery_surveil_program(program)
            or is_closed_grouped_loyalty_program(program)):
        return True
    if (is_closed_named_zone_search_program(program) or generated_commander_return_is_closed(program)
            or is_closed_silver_loyalty_program(program)
            or is_closed_void_counter_play_program(program) or is_closed_target_graveyard_escape_program(program)
            or is_closed_graveyard_turn_play_program(program)
            or is_closed_graveyard_creature_grant_program(program)
            or closed_linked_death_cast(program)
            or is_closed_exile_pool_program(program)
            or is_closed_owned_commander_amount_program(program)
            or is_closed_target_graveyard_flashback_program(program)
            or is_closed_graveyard_flashback_set_program(program)):
        return True
    return _direct_attachment_or_cascade_is_closed(program)


def _direct_attachment_or_cascade_is_closed(program):
    from ..rules.attachment_action_capability_shapes import (
        is_closed_fixed_source_equipment_activation_program, is_closed_targeted_equipment_attachment_program,
        is_closed_sacrifice_aura_activation,
    )
    from ..rules.cast_cascade_grants import is_closed_cast_cascade_program
    from ..rules.next_spell_payment import is_closed_next_spell_payment_program
    if (is_closed_next_spell_payment_program(program) or is_closed_cast_cascade_program(program)
            or is_closed_sacrifice_aura_activation(program)
            or is_closed_fixed_source_equipment_activation_program(program)
            or is_closed_targeted_equipment_attachment_program(program)):
        return True
    from ..rules.hideaway_play import is_closed_hideaway_play_program

    return is_closed_hideaway_play_program(program)


def _closed_terminal_price(program, *, recognizers):
    """Validate the outer casting price before checking the terminal move and body."""
    from .declared_effect_amounts import closed_additional_cost_x_result
    from .fixed_sacrifice_result_promotion import closed_fixed_sacrifice_spell_result

    return (
        closed_additional_cost_x_result(program, recognizers=recognizers)
        or closed_fixed_sacrifice_spell_result(program, recognizers=recognizers)
    )


def _standalone_effect_closure(program) -> bool | None:
    """Return a decision for a recognized effect, leaving unrelated families to their owners."""
    from ..rules.closed_effect_program_shapes import (
        direct_resolution_spell_dependencies, validate_direct_resolution_handler,
    )
    from ..rules.command_the_dreadhorde import mass_return_dependencies
    from ..rules.monarch_transition import fight_monarch_program_dependencies

    try:
        if watched := fight_monarch_program_dependencies(program):
            return set(watched) <= set(program.capability_dependencies)
        from ..rules.monarch_capability_shapes import monarch_equipment_dependencies

        if monarch_trigger := monarch_equipment_dependencies(program):
            return set(monarch_trigger) <= set(program.capability_dependencies)
        if direct_resolution_spell_dependencies(program):
            from ..semantic_choices.defaults import default_semantic_choice_registry
            from ..semantic_runtime import default_semantic_handler_registry

            operation = program.effects[0]["op"]
            validate_direct_resolution_handler(
                operation, default_semantic_handler_registry().describe(operation),
                choice_registry=default_semantic_choice_registry,
            )
            return True
    except (KeyError, TypeError, ValueError):
        return False

    try:
        if mass_return := mass_return_dependencies(program):
            return set(mass_return) <= set(program.capability_dependencies)
    except (KeyError, TypeError, ValueError):
        return False
    from ..rules.paid_exile_creature_power import is_closed_paid_exile_power_spell

    if is_closed_paid_exile_power_spell(program):
        return True
    from ..rules.plunge_into_darkness import program_dependencies as sacrifice_look_dependencies

    try:
        if sacrifice_look := sacrifice_look_dependencies(program):
            return set(sacrifice_look) <= set(program.capability_dependencies)
    except (KeyError, TypeError, ValueError):
        return False
    from ..rules.controller_damage_redirection import is_closed_redirection_program

    if is_closed_redirection_program(program):
        return True
    from ..rules.fight_excess_mana import is_closed_fight_excess_mana

    if is_closed_fight_excess_mana(program):
        return True
    from ..rules.experience_results import is_closed_experience_program

    if is_closed_experience_program(program):
        return True
    from ..rules.time_travel import is_closed_time_travel_program
    if is_closed_time_travel_program(program):
        return True
    from ..rules.linked_graveyard_combat import dependencies as station_graveyard_dependencies

    try:
        if required := station_graveyard_dependencies(program):
            return set(required) <= set(program.capability_dependencies)
    except (AttributeError, KeyError, TypeError, ValueError):
        return False
    from ..rules.cast_spell_suspend import is_closed_cast_spell_suspend_program
    if is_closed_cast_spell_suspend_program(program):
        return True
    return None


def effect_program_is_closed(program, *, recognizers, recursive_is_closed, composed_is_closed):
    """Apply the shared promotion policy to a complete effect program."""
    decision = _standalone_effect_closure(program)
    if decision is not None:
        return decision
    from ..card_programs.runtime_requirements import is_closed_target_death_return_program
    from ..rules.sacrifice_battlefield_return import is_closed_paid_sacrifice_return
    from ..rules.fixed_counter_movement import is_closed_fixed_counter_movement_program
    from ..rules.departure_counter_transfer import is_closed_departure_counter_transfer_program
    from ..rules.counter_recipient_control import is_closed_counter_recipient_control_program
    from ..rules.counter_placement_blocking import is_closed_counter_placement_blocking_program
    from ..rules.controlled_arrival_proliferate import is_closed_controlled_arrival_proliferate_program
    from ..rules.linked_color_cast_exile import is_closed_linked_color_cast_exile
    from ..rules.source_power_opponent_damage import is_closed_source_power_opponent_damage_program
    from ..rules.stack_target_change_shapes import is_closed_greatest_reveal_target_change
    from ..rules.target_announcements import is_closed_announcing_controller_destroy, is_closed_target_announcing_player_damage
    from ..rules.public_zone_move_capability_shapes import is_closed_selected_graveyards_draw
    from ..rules.player_graveyard_selected_shuffle import is_closed_selected_shuffle_program
    from ..rules.entry_permanent_results import is_closed_other_subtype_entry_counter
    from ..rules.spell_cast_events import is_closed_off_turn_cast_damage_program
    from ..rules.saga_chapter_grants import is_closed_opponent_token_chapter
    from ..rules.defended_attack_draw import is_closed_attack_aura
    from ..rules.source_blocked_combat import is_closed_source_blocked_combat_program

    if (is_closed_fixed_counter_movement_program(program) or is_closed_target_death_return_program(program)
            or is_closed_paid_sacrifice_return(program)
            or is_closed_departure_counter_transfer_program(program)
            or is_closed_counter_placement_blocking_program(program)
            or is_closed_counter_recipient_control_program(program)
            or is_closed_controlled_arrival_proliferate_program(program)
            or is_closed_linked_color_cast_exile(program)
            or is_closed_greatest_reveal_target_change(program)
            or is_closed_announcing_controller_destroy(program)
            or is_closed_target_announcing_player_damage(program)
            or is_closed_selected_graveyards_draw(program)
            or is_closed_selected_shuffle_program(program)
            or is_closed_other_subtype_entry_counter(program)
            or is_closed_off_turn_cast_damage_program(program)
            or is_closed_opponent_token_chapter(program)
            or is_closed_attack_aura(program)
            or is_closed_source_blocked_combat_program(program)
            or is_closed_source_power_opponent_damage_program(program)):
        return True
    from ..rules.colored_hand_credit import COLORED_HAND_CREDIT
    from .colored_hand_credit_template import closed_colored_hand_credit_spell

    if COLORED_HAND_CREDIT in (program.cost_schema or {}):
        return closed_colored_hand_credit_spell(program, body_is_closed=recursive_is_closed)

    from ..rules.casting.optional_creature_payments import SACRIFICE_CREDIT_COST
    from .creature_sacrifice_credit import closed_sacrifice_credit_spell

    if SACRIFICE_CREDIT_COST in (program.cost_schema or {}):
        return closed_sacrifice_credit_spell(program, body_is_closed=recursive_is_closed)

    from ..rules.paid_revealed_creature_results import is_closed_paid_revealed_creature_result
    if is_closed_paid_revealed_creature_result(program):
        return True

    from ..rules.kicked_artifact_entry import has_kicked_artifact_entry_limit, is_closed_kicked_artifact_entry_program
    if has_kicked_artifact_entry_limit(program.target_schema):
        return is_closed_kicked_artifact_entry_program(program, body_is_closed=recursive_is_closed)
    from ..rules.entry_x_support import closed_entry_x_support_program, has_entry_x_support
    if has_entry_x_support(program.target_schema):
        return closed_entry_x_support_program(program, body_is_closed=recursive_is_closed)
    from ..rules.entry_x_graveyard_target import closed_entry_x_graveyard_target_program, has_entry_x_target_limit
    if has_entry_x_target_limit(program.target_schema):
        return closed_entry_x_graveyard_target_program(program, body_is_closed=recursive_is_closed)
    from ..rules.announced_mana_value_target import has_announced_mana_value_limit
    if has_announced_mana_value_limit(program.target_schema):
        from .announced_mana_value_target import closed_announced_mana_value_target_program
        return closed_announced_mana_value_target_program(program, body_is_closed=recursive_is_closed)
    from ..rules.variable_mv_gy_exile_token import (
        has_variable_mv_gy_exile_token_program,
        is_closed_variable_mv_gy_exile_token_program,
    )
    if has_variable_mv_gy_exile_token_program(program):
        return is_closed_variable_mv_gy_exile_token_program(program)

    from ..rules.graveyard_exile_branches import is_closed_graveyard_exile_branch_spell
    from ..rules.graveyard_exile_tokens import (
        is_closed_announced_graveyard_copy_spell, is_closed_committed_combat_copy,
        is_closed_graveyard_exile_token_activation,
    )
    from ..rules.graveyard_aura_entry import is_closed_graveyard_aura_entry_program

    if (is_closed_graveyard_aura_entry_program(program) or is_closed_graveyard_exile_branch_spell(program)
            or is_closed_graveyard_exile_token_activation(program) or is_closed_committed_combat_copy(program)
            or is_closed_announced_graveyard_copy_spell(program)):
        return True
    from ..rules.optional_sacrifice_stats import is_closed_optional_sacrifice_stat_program
    from ..rules.shared_return_shapes import closed_shared_return
    if closed_shared_return(program):
        return True
    if is_closed_optional_sacrifice_stat_program(program):return True
    from ..rules.attack_sacrifice_combat_mana import is_closed_program as is_closed_attack_sac_mana
    if is_closed_attack_sac_mana(program):
        return True
    from ..rules.etb_discard_draw_nonland_tokens import is_closed_program as is_closed_pyro_etb
    if is_closed_pyro_etb(program):
        return True
    from ..rules.recover import is_closed_recover_program
    if is_closed_recover_program(program):return True
    from ..rules.paradigm import is_closed_paradigm_program
    if 'paradigm' in program.coverage:return is_closed_paradigm_program(program, recursive_is_closed)
    from ..rules.grantor_damage_redirection import is_closed_grantor_redirect_activation
    if is_closed_grantor_redirect_activation(program):
        return True
    from ..rules.finite_damage_redirection import FINITE_DAMAGE_REDIRECTION_MECHANIC, is_closed_finite_damage_redirection

    if FINITE_DAMAGE_REDIRECTION_MECHANIC in program.coverage:
        return is_closed_finite_damage_redirection(program)
    from ..rules.chosen_damage_redirection import MECHANIC as CHOSEN_REDIRECTION_MECHANIC, is_closed_chosen_damage_redirection

    if CHOSEN_REDIRECTION_MECHANIC in program.coverage:
        return is_closed_chosen_damage_redirection(program)
    from ..rules.current_life_effect_amounts import is_closed_current_life_program
    if is_closed_current_life_program(program):return True
    from ..rules.turn_life_loss_recovery import is_closed_turn_life_loss_program
    if is_closed_turn_life_loss_program(program):return True
    from ..rules.per_player_query_life import is_closed_per_player_query_life_program
    if is_closed_per_player_query_life_program(program):return True
    from ..rules.per_player_query_damage import is_closed_per_player_query_damage_program
    if is_closed_per_player_query_damage_program(program):return True
    from ..rules.per_player_life_damage import is_closed_per_player_life_damage_program
    if is_closed_per_player_life_damage_program(program):return True
    if 'cipher_spell_resolution' in program.coverage:
        from .cipher_nodes import cipher_ordinary_body

        body = cipher_ordinary_body(program)
        return body is not None and recursive_is_closed(body)
    from ..rules.ultimatum_search import is_closed_program as closed_ultimatum_search
    if closed_ultimatum_search(program):return True
    from ..rules.spell_self_exile import TERMINAL_SPELL_MOVE_MECHANICS
    from .spell_self_exile import closed_terminal_spell_move_program
    if TERMINAL_SPELL_MOVE_MECHANICS.intersection(program.coverage):
        return closed_terminal_spell_move_program(
            program, body_is_closed=recursive_is_closed, price_is_closed=_closed_terminal_price,
        )
    from .permanent_additional_cost_nodes import is_closed_permanent_additional_cost_program
    if is_closed_permanent_additional_cost_program(program):
        return True
    if nonleaf_effect_program_is_closed(program,recognizers=recognizers):
        return True
    if composed_is_closed(program,component_recognizers=recognizers):
        return True
    return any(recognizer(program) for recognizer in recognizers)


def _nonleaf_capability_guarded_closure(program) -> bool | None:
    """Evaluate early capability-guarded and permanent-resolution nonleaf shapes."""
    from ..rules.snow_mana_search_life import is_closed as is_closed_snow_mana_search_life

    if is_closed_snow_mana_search_life(program):
        return True
    from ..opponent_library_exile_model import TARGET_OPPONENT_PRIVATE_TOP_CAPABILITY
    from ..rules.opponent_library_exile_triggers import library_exile_trigger_runtime_dependencies

    if TARGET_OPPONENT_PRIVATE_TOP_CAPABILITY in program.capability_dependencies:
        try:
            required = library_exile_trigger_runtime_dependencies(program)
        except (KeyError, TypeError, ValueError):
            return False
        return bool(required) and set(required) <= set(program.capability_dependencies)
    from ..rules.granted_match_protection import is_closed_granted_match_protection
    from ..rules.revealed_library_cast import ENERGY_LOOK_CAPABILITY, energy_library_look_program_dependencies

    if ENERGY_LOOK_CAPABILITY in program.capability_dependencies:
        try:
            required = energy_library_look_program_dependencies(program)
        except (TypeError, ValueError, KeyError):
            return False
        return bool(required) and set(required) <= set(program.capability_dependencies)

    if is_closed_granted_match_protection(program):
        return True
    from ..rules.activation.paid_characteristic_results import (
        PAID_TOUGHNESS_FOOD_MECHANIC, activation_paid_stat_program_is_closed,
    )
    from ..rules.controlled_combat_monarch import CAPABILITY as COMBAT_MONARCH, controlled_combat_monarch_program_dependencies
    from ..rules.permanent_resolution_choices import permanent_resolution_choice_capabilities

    if PAID_TOUGHNESS_FOOD_MECHANIC in program.coverage and activation_paid_stat_program_is_closed(program):
        return True
    if COMBAT_MONARCH in program.capability_dependencies:
        try:
            required = controlled_combat_monarch_program_dependencies(program)
        except (TypeError, ValueError, KeyError):
            return False
        return bool(required) and set(required) <= set(program.capability_dependencies)

    chosen = permanent_resolution_choice_capabilities(
        effects=program.effects, target_schema=program.target_schema,
        mechanics=program.coverage, cost_schema=program.cost_schema,
    )
    if chosen is not None:
        return bool(chosen) and set(chosen) <= set(program.capability_dependencies)
    from ..rules.private_opponent_library_cast_shapes import is_closed_private_opponent_top_two_play

    if is_closed_private_opponent_top_two_play(program):
        return True
    return None


def _nonleaf_stack_and_late_shapes_are_closed(program) -> bool:
    """Evaluate trailing controlled-damage, stack/copy, and late nonleaf result shapes."""
    from ..rules import controlled_creature_damage

    if any(controlled_creature_damage.FIELD in effect for effect in program.effects):
        from ..card_programs.admission import program_has_declared_complete_source_admission

        try:
            required = controlled_creature_damage.program_dependencies(program)
        except (TypeError, ValueError, KeyError):
            return False
        return bool(required) and set(required) <= set(program.capability_dependencies) and program_has_declared_complete_source_admission(program)
    from ..rules.announced_three_target_damage import is_closed_announced_target_damage_program
    from ..rules.multikicker_target_shapes import is_closed_program as is_closed_multikicker_target_program
    if is_closed_announced_target_damage_program(program) or is_closed_multikicker_target_program(program):
        return True
    from ..rules.stack_spell_copy_shapes import fixed_stack_spell_copy_program_is_closed
    if fixed_stack_spell_copy_program_is_closed(program):return True
    from ..rules.linked_exile_activations import is_closed_linked_exile_activation_program

    if is_closed_linked_exile_activation_program(program):
        return True
    from ..rules.linked_clue_copy import is_closed_linked_clue_copy_program
    if is_closed_linked_clue_copy_program(program):
        return True
    from ..rules.stack_target_change_shapes import single_stack_target_change_program_is_closed
    if single_stack_target_change_program_is_closed(program):return True
    from ..face_up_effect_model import face_up_node_capabilities
    from ..card_programs.admission import program_has_declared_complete_source_admission
    face_up=face_up_node_capabilities(effects=program.effects,target_schema=program.target_schema,
        mechanics=set(program.coverage)-{'generated_oracle_ir','spell_resolution','activated_ability'})
    if face_up and program_has_declared_complete_source_admission(program) and set(face_up).issubset(program.capability_dependencies):return True
    from ..rules.paid_entry_copy_shapes import is_closed_paid_entry_copy_program
    if is_closed_paid_entry_copy_program(program):return True
    from ..rules.city_blessing_shapes import ascend_program_is_closed
    if ascend_program_is_closed(program):return True
    from ..random_discard import random_discard_node_capabilities
    if 'fixed-random-discard' in program.coverage:
        from ..rules.fixed_effect_clause_shapes import fixed_optional_effect_node_capabilities
        required = fixed_optional_effect_node_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage)
        if required and set(required).issubset(program.capability_dependencies):
            return True
    from ..rules.linked_exile_return_shapes import linked_exile_return_node_capabilities
    from ..rules.resolution_condition_shapes import resolution_condition_node_capabilities
    from ..rules.affected_player_sacrifice_capability_shapes import fixed_affected_player_sacrifice_node_capabilities
    from ..rules.fractional_player_result_shapes import half_life_node_capabilities, half_choice_node_capabilities
    from ..rules.third_life_shapes import third_life_node_capabilities
    from ..rules.prepared_creature_power_damage_shapes import prepared_creature_power_damage_capabilities
    return _late_nonleaf_result_shapes_are_closed(program, fixed_affected_player_sacrifice_node_capabilities, half_choice_node_capabilities, half_life_node_capabilities, linked_exile_return_node_capabilities, prepared_creature_power_damage_capabilities, random_discard_node_capabilities, resolution_condition_node_capabilities, third_life_node_capabilities)


def nonleaf_effect_program_is_closed(program,*,recognizers=()):
    decision = _nonleaf_capability_guarded_closure(program)
    if decision is not None:
        return decision
    from ..rules.temporary_keyword_removal import is_closed_chosen_keyword_removal_program
    from ..rules.targeted_graveyard_exile import is_closed_targeted_graveyard_exile_program
    from ..rules.paid_vehicle_equipment_search import is_closed_paid_equipment_search_program
    from ..rules.equipment_search_attachment import is_closed_equipment_search_attachment_program
    from ..rules.replacing_linked_exile import is_closed_replacing_exile_program
    from ..rules.linked_power_toughness_exile import is_closed_program as is_closed_linked_characteristic_exile
    from ..rules.relative_exile_protection import is_closed_relative_exile_protection_program
    from ..rules.linked_entry_vehicle_copy import is_closed_program as is_closed_linked_vehicle_copy
    if (is_closed_chosen_keyword_removal_program(program) or is_closed_targeted_graveyard_exile_program(program)
            or is_closed_paid_equipment_search_program(program) or is_closed_replacing_exile_program(program)
            or is_closed_equipment_search_attachment_program(program)
            or is_closed_linked_characteristic_exile(program) or is_closed_linked_vehicle_copy(program)
            or is_closed_relative_exile_protection_program(program)):
        return True
    from ..rules.event_player_modifiers import is_closed_event_player_modifier_program
    if is_closed_event_player_modifier_program(program):return True
    from ..rules.target_player_query_amounts import is_closed_target_player_query_program
    if is_closed_target_player_query_program(program):return True
    from ..rules.colored_hand_reveals import is_closed_colored_hand_reveal_program
    if is_closed_colored_hand_reveal_program(program):return True
    from ..saddle import is_closed_saddle_program
    if is_closed_saddle_program(program):return True
    from .fixed_sacrifice_result_promotion import closed_alternative_damage_death_exile_result, closed_fixed_sacrifice_spell_result
    if (closed_fixed_sacrifice_spell_result(program, recognizers=recognizers)
            or closed_alternative_damage_death_exile_result(program, recognizers=recognizers)):
        return True
    from .nonmana_equip_nodes import is_closed_nonmana_equip_program
    if is_closed_nonmana_equip_program(program):return True
    from ..rules.die_roll_draw import is_closed_controller_hand_count_draw_and_size_program
    if is_closed_controller_hand_count_draw_and_size_program(program):return True
    from ..draw_redirect_model import temporary_draw_redirect_node_capabilities
    from ..rules.next_draw_replacement_shapes import next_draw_replacement_node_capabilities
    from ..rules.temporary_cast_restrictions import temporary_cast_node_capabilities

    from ..rules.next_personal_turn_protection import next_personal_turn_protection_runtime_dependencies
    try:
        protection = next_personal_turn_protection_runtime_dependencies(program)
    except ValueError:
        return False
    if protection and set(protection) <= set(program.capability_dependencies):
        return True

    shape = dict(effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage)
    player_rule = (temporary_cast_node_capabilities(**shape) or temporary_draw_redirect_node_capabilities(**shape)
                   or next_draw_replacement_node_capabilities(**shape))
    if player_rule and set(player_rule) <= set(program.capability_dependencies):
        return True
    from ..rules.random_graveyard_returns import random_graveyard_return_node_capabilities, is_closed_random_exile_cast_program, EXILE_CAST_CAPABILITY
    random_return=random_graveyard_return_node_capabilities(effects=program.effects,target_schema=program.target_schema,mechanic_ids=program.coverage)
    if EXILE_CAST_CAPABILITY in random_return:
        return is_closed_random_exile_cast_program(program)
    if random_return and set(random_return)<=set(program.capability_dependencies):return True
    from .declared_effect_amounts import closed_additional_cost_x_result
    if closed_additional_cost_x_result(program,recognizers=recognizers):return True
    from .random_discard_spell_costs import closed_random_discard_spell_result
    if closed_random_discard_spell_result(program,recognizers=recognizers):return True
    from .waterbend_costs import closed_waterbend_spell_result
    if closed_waterbend_spell_result(program,recognizers=recognizers):return True
    from ..rules.spell_text_variant_shapes import fixed_variant_program_is_closed
    from ..spell_text_variants import SpellTextVariantKind
    if any(fixed_variant_program_is_closed(program,kind) for kind in SpellTextVariantKind):return True
    from ..rules.owned_commander_occurrences import is_closed_commander_counter_land_program

    if is_closed_commander_counter_land_program(program):
        return True
    from ..rules.event_outcome_shapes import event_outcome_program_is_closed
    if event_outcome_program_is_closed(program): return True
    return _nonleaf_stack_and_late_shapes_are_closed(program)


def _late_nonleaf_result_shapes_are_closed(program, fixed_affected_player_sacrifice_node_capabilities, half_choice_node_capabilities, half_life_node_capabilities, linked_exile_return_node_capabilities, prepared_creature_power_damage_capabilities, random_discard_node_capabilities, resolution_condition_node_capabilities, third_life_node_capabilities):
    from ..rules.conditional_target_preparation import conditional_prepared_power_capabilities
    conditional = resolution_condition_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage, cost_schema=program.cost_schema,
    )
    if conditional and set(conditional).issubset(program.capability_dependencies):
        return True
    for resolver in (fixed_self_return_node_capabilities,random_discard_node_capabilities,linked_exile_return_node_capabilities,
                     fixed_affected_player_sacrifice_node_capabilities, half_life_node_capabilities, half_choice_node_capabilities, third_life_node_capabilities,
                     prepared_creature_power_damage_capabilities, conditional_prepared_power_capabilities):
        required=resolver(effects=program.effects,target_schema=program.target_schema,mechanic_ids=program.coverage)
        if required and set(required).issubset(program.capability_dependencies):return True
    return False


def source_and_selection_recognizers():
    from ..semantic_runtime.goldwardens_gambit_runtime import is_closed_distinct_equipment_program
    from ..rules.murmurs_from_beyond import is_closed_opponent_reveal_split_program
    from ..rules.hostile_negotiations import is_closed_opponent_exile_piles_program
    from ..rules.slaughter_the_strong import is_closed_keep_total_power_program
    from ..rules.nonhand_cast_draw import is_closed_nonhand_cast_draw_program
    from ..rules.announced_artifact_copy import paid_graveyard_copy_program_dependencies
    from ..rules.artifact_model_activation import requirements as artifact_copy_requirements
    from ..rules.creature_control_draw_wipe import program_dependencies as creature_draw_wipe_dependencies
    from ..rules.attack_token_count_damage import program_dependencies as attack_token_damage_dependencies
    from ..rules.upkeep_other_subtype import program_dependencies as upkeep_subtype_dependencies
    from ..rules.target_artifact_animation import program_dependencies as artifact_animation_dependencies
    from ..rules.vehicle_dwarf_equipment import program_dependencies as vehicle_dwarf_equipment_dependencies
    from ..rules.depleted_pilot_tokens import program_dependencies as depleted_pilot_dependencies
    """Recognize independently closed source and zone-selection permissions."""
    from ..preparation import is_closed_activated_preparation_program
    from ..rules.loyalty_spell_results import is_closed_loyalty_spell_result_program
    from ..rules.loyalty_permission_programs import is_closed_additional_loyalty_program
    from ..rules.noted_mana import is_closed_noted_mana_charge_program
    from ..rules.controller_top_exile_activation import is_closed_paid_top_exile_counter_program
    from ..rules.extra_turn_shapes import is_closed_fixed_end_turn_program, is_closed_fixed_next_turn_control_program
    from ..rules.chosen_color_target_shapes import is_closed_chosen_color_target_program
    from ..rules.post_exchange_token import is_closed_post_exchange_token_program
    from ..rules.chosen_type_target_shapes import is_closed_chosen_creature_type_target_program
    from ..rules.temporary_self_copy import is_closed_temporary_creature_copy_set_program, is_closed_versioned_copy_program
    from ..rules.temporary_copy_subject import is_closed_temporary_copy_subject_program
    from ..rules.target_player_sequences import is_closed_target_player_sequence_program
    from ..rules.target_set_result_sequences import is_closed_target_set_result_sequence_program
    from ..rules.reanimation_entry_counters import is_closed_reanimation_entry_counter_program
    from ..rules.keyword_counter_choice import is_closed_reanimation_keyword_counter_choice_program
    from ..rules.revealed_library_top import is_closed_public_library_top_result
    from ..rules.library_result_capability_shapes import is_closed_target_permanent_shuffle_reveal_program
    from ..rules.token_mill_repeat import is_closed_token_mill_repeat_program
    from ..rules.library_bottom_results import is_closed_library_bottom_result_program
    from ..rules.exile_distributed_copy import is_closed_distributed_exile_copy_program
    from ..rules.per_player_target_sets import is_closed_per_player_target_program
    from ..emblem_program_model import is_closed_compiled_emblem_program
    from ..rules.ring_capability_shapes import is_closed_ring_color_search_program
    from ..rules.convoked_connive import is_closed_convoked_connive_program
    from ..rules.counter_power_tax import is_closed_counter_power_tax_program
    from ..rules.sacrifice_lesser_return import DEPENDENCIES as SACRIFICE_RETURN_DEPENDENCIES, original_sacrifice_return_program
    from ..rules.source_power_legendary_search import is_closed_source_power_legendary_search_program
    from ..rules.untargeted_untap_shapes import is_closed_fixed_land_untap_choice_program
    from ..rules.equipment_unattach_protection import is_closed_equipment_unattach_protection_program
    from ..rules.delayed_land_untap import is_closed_delayed_land_untap_program
    from ..rules.graveyard_card_targets import is_closed_opposing_graveyard_return_program
    from ..rules.all_kind_counter_shapes import is_closed_all_kind_counter_program
    from ..rules.counter_target_set_shapes import is_closed_quantified_counter_target_program
    from ..rules.any_number_target_shapes import is_closed_any_number_target_program
    from ..public_zone_moves import is_closed_stack_spell_exile_program
    return (
        is_closed_distinct_equipment_program,
        is_closed_opponent_reveal_split_program,
        is_closed_opponent_exile_piles_program,
        is_closed_keep_total_power_program,
        is_closed_nonhand_cast_draw_program,
        creature_draw_wipe_dependencies,
        attack_token_damage_dependencies,
        upkeep_subtype_dependencies,
        artifact_animation_dependencies,
        vehicle_dwarf_equipment_dependencies,
        depleted_pilot_dependencies,
        is_closed_activated_preparation_program, is_closed_loyalty_spell_result_program,
        is_closed_additional_loyalty_program,
        is_closed_noted_mana_charge_program, is_closed_paid_top_exile_counter_program,
        is_closed_fixed_end_turn_program,
        is_closed_fixed_next_turn_control_program,
        is_closed_chosen_creature_type_target_program,
        is_closed_post_exchange_token_program,
        is_closed_chosen_color_target_program,
        is_closed_versioned_copy_program,
        is_closed_temporary_creature_copy_set_program,
        is_closed_temporary_copy_subject_program,
        is_closed_target_player_sequence_program,
        is_closed_target_set_result_sequence_program,
        is_closed_reanimation_entry_counter_program,
        is_closed_reanimation_keyword_counter_choice_program,
        paid_graveyard_copy_program_dependencies,
        artifact_copy_requirements,
        is_closed_public_library_top_result,
        is_closed_target_permanent_shuffle_reveal_program,
        is_closed_token_mill_repeat_program,
        is_closed_library_bottom_result_program,
        is_closed_per_player_target_program,
        is_closed_distributed_exile_copy_program,
        is_closed_compiled_emblem_program,
        is_closed_ring_color_search_program,
        is_closed_convoked_connive_program,
        is_closed_counter_power_tax_program,
        is_closed_source_power_legendary_search_program,
        lambda program: set(SACRIFICE_RETURN_DEPENDENCIES) <= set(program.capability_dependencies)
        and original_sacrifice_return_program(program),
        is_closed_fixed_land_untap_choice_program,
        is_closed_equipment_unattach_protection_program,
        is_closed_delayed_land_untap_program,
        is_closed_all_kind_counter_program,
        is_closed_quantified_counter_target_program,
        is_closed_any_number_target_program,
        is_closed_stack_spell_exile_program,
        is_closed_opposing_graveyard_return_program,
    )


def _counter_and_permanent_result_closure(program):
    from ..rules.verse_counter_upkeep_enchantment import is_closed_verse_counter_sacrifice_program

    if is_closed_verse_counter_sacrifice_program(program):
        return True
    from collections.abc import Mapping
    from ..rules.adjust_time_counter_choice import adjust_time_counter_choice_runtime_dependencies
    from ..rules.adjust_time_counters import adjust_time_counters_runtime_dependencies
    from ..rules.return_nonland_or_suspended import return_nonland_or_suspended_runtime_dependencies

    if len(program.effects) == 1 and isinstance(program.effects[0], Mapping) and program.effects[0].get("op") == "adjust_time_counter_choice":
        try:
            if adjust_time_counter_choice_runtime_dependencies(program):
                return True
        except (TypeError, ValueError, KeyError):
            return False
    if len(program.effects) == 1 and isinstance(program.effects[0], Mapping) and program.effects[0].get("op") == "adjust_time_counters":
        try:
            if adjust_time_counters_runtime_dependencies(program):
                return True
        except (TypeError, ValueError, KeyError):
            return False
    if len(program.effects) == 1 and isinstance(program.effects[0], Mapping) and program.effects[0].get("op") == "return_nonland_or_suspended":
        try:
            if return_nonland_or_suspended_runtime_dependencies(program):
                return True
        except (TypeError, ValueError, KeyError):
            return False
    if len(program.effects) == 1 and isinstance(program.effects[0], Mapping) and program.effects[0].get("op") == "cast_hand_spell_for_suspend_cost":
        from ..rules.suspend_cost_hand_cast import suspend_cost_hand_cast_runtime_dependencies

        try:
            if suspend_cost_hand_cast_runtime_dependencies(program):
                return True
        except (TypeError, ValueError, KeyError):
            return False
    if (
        len(program.effects) == 1
        and isinstance(program.effects[0], Mapping)
        and program.effects[0].get("op") in {"choose_per_power_destroy_rest", "reanimate_each_player_decayed_zombie"}
    ):
        from ..rules.event_outcome_shapes import controller_choice_spell_capabilities

        required = controller_choice_spell_capabilities(
            program.effects, program.target_schema, program.coverage, program.cost_schema,
        )
        return bool(
            required and set(required) <= set(program.capability_dependencies)
            and (program.event, program.active_zone) == ("resolve", "stack")
            and not program.handlers and program.event_condition is None and program.trigger_limit is None
        )
    if len(program.effects) == 1 and isinstance(program.effects[0], Mapping):
        op_name = program.effects[0].get("op")
        if op_name in {
            "scheduled_upkeep_counter_toggle_reflexive_damage",
            "scheduled_end_step_other_life_loss_may_draw",
        }:
            from ..rules.scheduled_upkeep_counter_toggle_reflexive import (
                upkeep_counter_toggle_program_dependencies,
            )
            from ..rules.scheduled_end_step_life_loss_draw import (
                end_step_life_loss_draw_program_dependencies,
            )

            try:
                if op_name == "scheduled_upkeep_counter_toggle_reflexive_damage":
                    return bool(upkeep_counter_toggle_program_dependencies(program))
                return bool(end_step_life_loss_draw_program_dependencies(program))
            except (TypeError, ValueError, KeyError):
                return False
        if op_name == "external_suspend_grant":
            from ..rules.external_suspend_grant import external_suspend_grant_runtime_dependencies

            try:
                return bool(external_suspend_grant_runtime_dependencies(program))
            except (TypeError, ValueError, KeyError):
                return False
        if op_name == "optional_become_red_dragon_4_4_eot":
            from ..rules.flying_attack_dragon_transform import flying_attack_dragon_runtime_dependencies

            try:
                return bool(flying_attack_dragon_runtime_dependencies(program))
            except (TypeError, ValueError, KeyError):
                return False
        if op_name == "schedule_countered_death_return_under_controller":
            from ..rules.countered_creature_dies_delayed_return import countered_death_return_runtime_dependencies

            try:
                return bool(countered_death_return_runtime_dependencies(program))
            except (TypeError, ValueError, KeyError):
                return False
        if op_name == "monarch_combat_hand_tax":
            from ..rules.monarch_combat_hand_tax import monarch_combat_hand_tax_runtime_dependencies

            try:
                return bool(monarch_combat_hand_tax_runtime_dependencies(program))
            except (TypeError, ValueError, KeyError):
                return False
        if op_name in {
            "will_of_the_council_reanimate_or_destroy",
            "will_of_the_council_graveyard_vote_return",
        }:
            from ..rules.will_of_the_council_etb import will_of_the_council_etb_runtime_dependencies

            try:
                return bool(will_of_the_council_etb_runtime_dependencies(program))
            except (TypeError, ValueError, KeyError):
                return False
        if op_name == "cast_coin_bounce_or_copy":
            from ..rules.cast_coin_bounce_or_copy import cast_coin_bounce_or_copy_runtime_dependencies

            try:
                return bool(cast_coin_bounce_or_copy_runtime_dependencies(program))
            except (TypeError, ValueError, KeyError):
                return False
        if op_name == "grant_spell_rebound":
            from ..rules.cast_from_hand_attacked_rebound import grant_spell_rebound_runtime_dependencies

            try:
                return bool(grant_spell_rebound_runtime_dependencies(program))
            except (TypeError, ValueError, KeyError):
                return False
        if op_name in {
            "mutate_exile_nonland_permanent_put_or_hand",
            "mutate_exile_x_permanents_battlefield",
        }:
            from ..rules.mutate_exile_until_permanent import mutate_exile_until_permanent_runtime_dependencies

            try:
                return bool(mutate_exile_until_permanent_runtime_dependencies(program))
            except (TypeError, ValueError, KeyError):
                return False
        if op_name == "dynamic_scavenge_place_counters":
            from ..rules.dynamic_scavenge import dynamic_scavenge_runtime_dependencies

            try:
                return bool(dynamic_scavenge_runtime_dependencies(program))
            except (TypeError, ValueError, KeyError):
                return False
    if (
        len(program.effects) == 1
        and program.target_schema is None
        and set(program.effects[0]) == {"op", "card"}
        and program.effects[0].get("op") == "destroy"
        and isinstance(program.effects[0].get("card"), dict)
        and program.effects[0]["card"].get("kind") == "source_attachment"
        and {"permanent.destroy.effect", "attachment.reference.current_or_lki"} <= set(program.capability_dependencies)
    ):
        from ..attachment_references import AttachmentReferenceSpec

        try:
            AttachmentReferenceSpec.from_dict(program.effects[0]["card"])
        except (KeyError, TypeError, ValueError):
            return False
        return True
    return None
