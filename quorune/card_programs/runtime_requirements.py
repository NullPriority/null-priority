from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from ..util import stable_json
from ..rules.effect_shape_walkers import decoded_effect_shapes
from ..rules.activation.restriction_requirements import activation_restriction_runtime_dependencies
from typing import Any, Mapping

"""Descriptor-owned runtime requirements beyond registered operation minima."""

from .cost_runtime_requirements import _cost_metric_runtime_requirements

from ..object_predicate import object_query_capabilities
from ..next_turn_effect import next_turn_effect_dependencies
from ..adventure import ADVENTURE_CAPABILITY,ADVENTURE_COVERAGE
from ..cast_face_offers import OMEN_COVERAGE
from ..omen import OMEN_CAPABILITY
from ..rules.casting_additional_cost_groups import dynamic_additional_cast_cost_dependencies
from ..rules.fixed_homogeneous_target_set_capability_shapes import announced_target_runtime_dependencies
from ..rules.resolution_condition_shapes import bound_resolution_condition_runtime_dependencies
from ..rules.target_hand_count_shapes import target_hand_count_runtime_dependencies
from ..rules.temporary_keyword_removal import temporary_keyword_removal_runtime_dependencies
from ..rules.increment_condition import increment_runtime_dependencies, paid_cast_power_runtime_dependencies
from ..targeted_spell_costs import self_target_reduction_runtime_dependencies
from ..rules.target_characteristic_sets import characteristic_set_runtime_dependencies
from ..multikicker_result_amounts import multikicker_amount_runtime_dependencies
from ..mana_spent_amounts import mana_color_amount_runtime_dependencies
from ..rules.selected_counter_costs import selected_counter_runtime_dependencies
from ..rules.activation.source_counter_choices import any_source_counter_runtime_dependencies
from ..activation_mana_cost import activation_mana_option_runtime_dependencies
from ..rules.source_keyword_choice_shapes import source_keyword_choice_runtime_dependencies
from ..rules.source_protection_choice_shapes import source_protection_choice_runtime_dependencies
from ..rules.source_fixed_protection_shapes import source_fixed_protection_runtime_dependencies
from ..rules.reconfigure import reconfigure_runtime_dependencies
from ..rules.paid_color_entry import paid_color_entry_runtime_dependencies
from ..rules.paid_mana_resolution import paid_mana_resolution_dependencies
from ..rules.provoke_shapes import provoke_program_runtime_dependencies
from ..qualified_hexproof import qualified_hexproof_runtime_dependencies
from ..protection_attachment_exceptions import attached_protection_runtime_dependencies
from ..query_effect_amount_model import cast_x_runtime_dependencies
from ..rules.fixed_resolution_characteristic_shapes import fixed_resolution_characteristics_runtime_dependencies
from ..rules.linked_exile_return_shapes import linked_ability_exile_runtime_dependencies
from ..rules.resolution_characteristic_shapes import fixed_target_color_runtime_dependencies, temporary_creature_type_runtime_dependencies
from ..rules.closed_effect_program_shapes import closed_effect_program_runtime_dependencies
from ..rules.random_graveyard_returns import random_graveyard_return_runtime_dependencies
from ..rules.temporary_cast_restrictions import temporary_cast_runtime_dependencies
from ..rules.keyword_runtime_requirements import keyword_runtime_dependencies
from ..rules.fixed_blocker_restriction_shapes import fixed_blocker_runtime_dependencies
from ..rules.source_block_pairs import source_block_pair_runtime_dependencies
from ..rules.nonmana_buyback_costs import nonmana_buyback_runtime_dependencies
from ..rules.token_prowess_requirements import token_prowess_runtime_dependencies
from ..emblem_program_model import compiled_emblem_runtime_dependencies
from ..rules.city_blessing_shapes import city_activation_runtime_dependencies
from ..rules.graveyard_cast_costs import paid_graveyard_runtime_dependencies


from .descriptor_requirements import typed_result_amount_runtime_dependencies as typed_result_amount_runtime_dependencies
from .typed_amount_requirements import _typed_amount_value_runtime_requirements
from .event_subscription_requirements import _normalized_event_condition_requirements
from .zone_result_runtime_requirements import (
    _zone_move_runtime_requirements, collect_additional_zone_runtime_requirements, stack_spell_target_counter_runtime_dependencies,
    is_closed_target_death_return_program, target_death_return_runtime_dependencies,
)


def nonmana_equip_runtime_dependencies(program):
    from ..semantic_runtime.activated_abilities import (
        activated_abilities_from_descriptors, is_structural_activated_ability_catalog_program,
    )
    if program.event != 'activate' or is_structural_activated_ability_catalog_program(program):return ()
    from ..rules.attachment_actions import FIXED_NONMANA_EQUIP_CAPABILITY, FIXED_RESTRICTED_EQUIP_CAPABILITY
    required = set()
    for ability in activated_abilities_from_descriptors(program.handlers):
        if ability.builtin_semantic_key != 'builtin:equip':continue
        required.update(('attachment.action.fixed_source', 'target.revalidate_resolution'))
        if (
            ability.life_payment or ability.energy_payment or ability.choices
            or ability.source_counter_removal_cost is not None
        ):
            required.add(FIXED_NONMANA_EQUIP_CAPABILITY)
        else:
            restricted = (ability.activation_limit is not None or ability.target_schema is not None
                and set(ability.target_schema) - {'zones', 'categories', 'controller', 'creature', 'count'})
            required.add(FIXED_RESTRICTED_EQUIP_CAPABILITY if restricted else 'attachment.equip.fixed_mana')
    return tuple(sorted(required))


def _affected_player_choice_runtime_requirements(program):
    from ..rules.affected_player_sacrifice_capability_shapes import (
        greatest_power_sacrifice_runtime_dependencies,
        most_lands_attack_sacrifice_runtime_dependencies,
        other_player_sacrifice_runtime_dependencies,
        source_excluded_sacrifice_runtime_dependencies,
    )
    from ..rules.event_player_choice_shapes import (
        spell_caster_land_return_runtime_dependencies, upkeep_creature_return_runtime_dependencies,
    )
    from ..rules.target_opponent_counter_choice import target_opponent_counter_choice_runtime_dependencies
    from ..rules.source_counter_mill_choice import source_counter_mill_program_dependencies
    from ..rules.recipient_counter_damage import recipient_counter_damage_program_dependencies
    from ..rules.paid_discard_damage import paid_nonland_damage_program_dependencies
    from ..rules.private_look_land_or_hand import private_land_hand_program_dependencies
    from ..rules.apnap_type_return import type_return_program_dependencies
    from ..rules.linked_landfall_play import exploration_program_dependencies
    from ..rules.repeat_top_hand_life import repeat_top_hand_life_program_dependencies
    from ..rules.magecraft_rummage_ordinal import magecraft_ordinal_program_dependencies
    from ..rules.token_entry_resolution_ordinal import program_dependencies as token_entry_ordinal_dependencies
    from ..rules.landfall_resolution_ordinal import program_dependencies as landfall_ordinal_dependencies
    from ..rules.tap_enchanted_unattach_equipment import program_dependencies as tap_enchanted_unattach_dependencies
    from ..rules.self_death_exile_reflexive import program_dependencies as self_death_exile_reflexive_dependencies
    from ..rules.entry_pay_life_counters import program_dependencies as entry_pay_life_counters_dependencies
    from ..rules.hit_counter_combat_exile import program_dependencies as hit_counter_combat_exile_dependencies
    from ..rules.end_step_total_toughness import program_dependencies as end_step_total_toughness_dependencies
    from ..rules.sacrifice_reveal_creature_demon import program_dependencies as sacrifice_reveal_creature_demon_dependencies
    from ..rules.opponent_upkeep_impulse_draw_replacement import program_dependencies as opponent_upkeep_impulse_draw_replacement_dependencies
    from ..rules.end_step_sacrifice_reveal_lesser import program_dependencies as end_step_sacrifice_reveal_lesser_dependencies
    from ..rules.noncreature_cast_collection_sacrifice import program_dependencies as noncreature_cast_collection_sacrifice_dependencies
    from ..rules.draw_step_exile_land_or_free_cast import program_dependencies as draw_step_exile_land_or_free_cast_dependencies
    from ..rules.linked_exile_counter_reanimate import program_dependencies as linked_exile_counter_reanimate_dependencies
    from ..rules.keep_three_sacrifice import keep_three_sacrifice_runtime_dependencies
    from ..rules.counter_marked_keep import keep_counter_runtime_dependencies
    from ..rules.colored_permanent_sacrifice import all_colored_sacrifice_program_dependencies
    from ..rules.ordered_type_sacrifice import ordered_type_sacrifice_program_dependencies
    from ..rules.sacrifice_discard_fallback import sacrifice_discard_fallback_program_dependencies
    from ..source_maintenance import mandatory_creature_source_fallback_program_dependencies
    from ..rules.shared_type_sacrifice import shared_type_sacrifice_runtime_dependencies
    from ..rules.shared_return_shapes import shared_return_program_dependencies
    from ..rules.announced_x_player_rounds import announced_x_player_rounds_program_dependencies
    from ..rules.paired_token_creators import paired_token_program_dependencies
    from ..rules.cycling_activation_x import cycling_x_token_program_dependencies
    from ..rules.die_damage_table import die_damage_table_runtime_dependencies
    from ..rules.optional_source_damage import optional_source_damage_runtime_dependencies
    from ..rules.optional_targeted_control import optional_targeted_control_runtime_dependencies
    from ..rules.landfall_life_loss_counters import optional_loss_source_counter_runtime_dependencies
    from ..rules.opponent_damage_source_sacrifice import opponent_damage_source_sacrifice_runtime_dependencies
    from ..rules.collective_source_damage import collective_source_damage_runtime_dependencies
    from ..rules.cast_trigger_life_payment import cast_trigger_life_payment_runtime_dependencies
    from ..fixed_token_production import announced_populate_runtime_dependencies
    from ..rules.token_creation_capability_shapes import (
        chosen_entry_token_copy_program_dependencies, source_bound_populate_runtime_dependencies,
    )
    from ..token_copy_recipes import optional_controlled_token_copy_runtime_dependencies
    from ..rules.protected_attack_payments import protected_attack_payment_runtime_dependencies
    from ..rules.opponent_discard_results import opponent_discard_runtime_dependencies
    from ..rules.selected_discard_draw import selected_discard_draw_program_dependencies
    from ..rules.watched_combat_draw import watched_combat_draw_program_dependencies
    from ..rules.entry_and_death_characteristics import (
        creature_entry_pump_runtime_dependencies, death_enchantment_return_runtime_dependencies,
    )
    from ..rules.announced_token_sweep import token_sweep_program_dependencies
    from ..rules.controlled_combat_tokens import controlled_combat_token_program_dependencies
    from ..rules.controlled_combat_monarch import controlled_combat_monarch_program_dependencies
    from ..rules.target_graveyard_escape import target_graveyard_escape_runtime_dependencies
    from ..rules.phase_occurrence_shapes import phase_in_token_runtime_dependencies
    from ..rules.target_graveyard_flashback import (
        graveyard_flashback_set_runtime_dependencies, target_graveyard_flashback_runtime_dependencies,
    )
    from ..rules.opponents_graveyards_exile_cast import exile_pool_runtime_dependencies
    from ..rules.owned_graveyard_turn_play import graveyard_turn_play_runtime_dependencies
    from ..zone_devour import devour_entry_result_runtime_dependencies
    from ..semantic_runtime.self_entry_counters import entry_counter_transfer_runtime_dependencies
    from ..rules.color_cast_land_counter import runtime_dependencies as color_cast_land_counter_dependencies

    required, blockers = set(), set()
    for resolver, label in (
        (color_cast_land_counter_dependencies, "color_cast_land_counter"),
        (source_excluded_sacrifice_runtime_dependencies, "source_exclusion"),
        (other_player_sacrifice_runtime_dependencies, "other_player_sacrifice"),
        (most_lands_attack_sacrifice_runtime_dependencies, "most_lands_attack_sacrifice"),
        (greatest_power_sacrifice_runtime_dependencies, "greatest_power_sacrifice"),
        (spell_caster_land_return_runtime_dependencies, "spell_caster_land_return"),
        (upkeep_creature_return_runtime_dependencies, "upkeep_creature_return"),
        (target_opponent_counter_choice_runtime_dependencies, "target_opponent_counter_choice"),
        (source_counter_mill_program_dependencies, "source_counter_mill"),
        (recipient_counter_damage_program_dependencies, "recipient_counter_damage"),
        (paid_nonland_damage_program_dependencies, "paid_nonland_discard_damage"),
        (private_land_hand_program_dependencies, "private_land_hand"),
        (type_return_program_dependencies, "apnap_type_return"),
        (exploration_program_dependencies, "linked_landfall_play"),
        (repeat_top_hand_life_program_dependencies, "repeat_top_hand_life"),
        (magecraft_ordinal_program_dependencies, "magecraft_rummage_ordinal"),
        (token_entry_ordinal_dependencies, "token_entry_resolution_ordinal"),
        (landfall_ordinal_dependencies, "landfall_resolution_ordinal"),
        (tap_enchanted_unattach_dependencies, "tap_enchanted_unattach_equipment"),
        (self_death_exile_reflexive_dependencies, "self_death_exile_reflexive"),
        (entry_pay_life_counters_dependencies, "entry_pay_life_counters"),
        (hit_counter_combat_exile_dependencies, "hit_counter_combat_exile"),
        (end_step_total_toughness_dependencies, "end_step_total_toughness"),
        (sacrifice_reveal_creature_demon_dependencies, "sacrifice_reveal_creature_demon"),
        (opponent_upkeep_impulse_draw_replacement_dependencies, "opponent_upkeep_impulse_draw_replacement"),
        (end_step_sacrifice_reveal_lesser_dependencies, "end_step_sacrifice_reveal_lesser"),
        (noncreature_cast_collection_sacrifice_dependencies, "noncreature_cast_collection_sacrifice"),
        (draw_step_exile_land_or_free_cast_dependencies, "draw_step_exile_land_or_free_cast"),
        (linked_exile_counter_reanimate_dependencies, "linked_exile_counter_reanimate"),
        (keep_three_sacrifice_runtime_dependencies, "keep_three_sacrifice"),
        (keep_counter_runtime_dependencies, "counter_marked_keep"),
        (ordered_type_sacrifice_program_dependencies, "ordered_type_sacrifice"),
        (all_colored_sacrifice_program_dependencies, "all_colored_sacrifice"),
        (sacrifice_discard_fallback_program_dependencies, "sacrifice_discard_fallback"),
        (mandatory_creature_source_fallback_program_dependencies, "mandatory_creature_source_fallback"),
        (shared_type_sacrifice_runtime_dependencies, "shared_type_sacrifice"),
        (shared_return_program_dependencies, "shared_type_return"),
        (announced_x_player_rounds_program_dependencies, "announced_x_player_rounds"),
        (paired_token_program_dependencies, "paired_token_creators"),
        (cycling_x_token_program_dependencies, "cycling_x_token"),
        (die_damage_table_runtime_dependencies, "creature_damage_table"),
        (optional_source_damage_runtime_dependencies, "optional_source_damage"),
        (optional_targeted_control_runtime_dependencies, "optional_targeted_control"),
        (optional_loss_source_counter_runtime_dependencies, "optional_loss_source_counters"),
        (opponent_damage_source_sacrifice_runtime_dependencies, "opponent_damage_source_sacrifice"),
        (collective_source_damage_runtime_dependencies, "collective_source_damage"),
        (cast_trigger_life_payment_runtime_dependencies, "cast_trigger_life_payment"),
        (announced_populate_runtime_dependencies, "announced_populate"),
        (source_bound_populate_runtime_dependencies, "source_bound_populate"),
        (chosen_entry_token_copy_program_dependencies, "chosen_entry_token_copy"),
        (optional_controlled_token_copy_runtime_dependencies, "optional_controlled_token_copy"),
        (protected_attack_payment_runtime_dependencies, "protected_attack_payment"),
        (opponent_discard_runtime_dependencies, "opponent_effect_discard"),
        (selected_discard_draw_program_dependencies, "selected_discard_draw"),
        (watched_combat_draw_program_dependencies, "watched_combat_draw"),
        (death_enchantment_return_runtime_dependencies, "death_enchantment_return"),
        (creature_entry_pump_runtime_dependencies, "creature_entry_pump"),
        (token_sweep_program_dependencies, "cast_x_token_sweep"),
        (controlled_combat_token_program_dependencies, "controlled_combat_token"),
        (controlled_combat_monarch_program_dependencies, "controlled_combat_monarch"),
        (target_graveyard_escape_runtime_dependencies, "target_graveyard_escape"),
        (phase_in_token_runtime_dependencies, "phase_in_token"),
        (target_graveyard_flashback_runtime_dependencies, "target_graveyard_flashback"),
        (graveyard_flashback_set_runtime_dependencies, "graveyard_flashback_set"),
        (exile_pool_runtime_dependencies, "opponents_graveyard_exile_cast"),
        (graveyard_turn_play_runtime_dependencies, "owned_graveyard_turn_play"),
        (devour_entry_result_runtime_dependencies, "devour_entry_result"),
        (entry_counter_transfer_runtime_dependencies, "entry_counter_transfer"),
    ):
        try:
            required.update(resolver(program))
        except (ValueError, TypeError, KeyError) as exc:
            blockers.add(f"runtime_{label}:invalid:{exc}")
    return required, blockers


def _target_shape_runtime_requirements(program, required, blockers):
    from ..rules.conditional_artifact_results import conditional_target_branch_dependencies

    try:
        required.update(conditional_target_branch_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_emblem_artifact_animation:invalid:{exc}")
    from ..rules.creature_power_damage_capability_shapes import target_power_damage_cohort_program_dependencies
    from ..rules.creature_power_damage_capability_shapes import trample_bite_program_dependencies
    from ..rules.controller_graveyard_mana_targets import controller_graveyard_mana_program_dependencies
    from ..rules.fixed_target_sequence_shapes import extended_fixed_target_sequence_runtime_dependencies
    from ..rules.announced_x_modal import announced_x_modal_runtime_dependencies

    from ..rules.chosen_attack_turn import chosen_attack_turn_runtime_dependencies
    try:
        required.update(chosen_attack_turn_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_chosen_attack_turn:invalid:{exc}")
    from ..rules.linked_graveyard_aura import linked_graveyard_aura_program_dependencies
    from ..rules.linked_enchantment_entry import linked_enchantment_entry_program_dependencies
    from ..rules.selected_opponent_creature_tokens import opponent_creature_token_program_dependencies

    try:
        required.update(opponent_creature_token_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_selected_opponent_creature_tokens:invalid:{exc}")
    try:
        required.update(announced_x_modal_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_announced_x_modal:invalid:{exc}")
    for resolve, label in (
        (extended_fixed_target_sequence_runtime_dependencies, "extended_fixed_target_sequence"),
        (controller_graveyard_mana_program_dependencies, "controller_graveyard_mana_target"),
    ):
        try:
            required.update(resolve(program))
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"runtime_{label}:invalid:{exc}")

    try:
        required.update(target_power_damage_cohort_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_target_power_damage:invalid:{exc}")

    for resolve, label in ((linked_graveyard_aura_program_dependencies, "linked_graveyard_aura"),
                           (trample_bite_program_dependencies, "trample_bite")):
        try:
            required.update(resolve(program))
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"runtime_{label}:invalid:{exc}")

    from ..rules.library_result_capability_shapes import public_search_split_runtime_dependencies

    try:
        required.update(public_search_split_runtime_dependencies(program))
        required.update(linked_enchantment_entry_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_public_search_split:invalid:{exc}")
    from ..rules.artifact_sacrifice_return import artifact_sacrifice_return_runtime_dependencies

    try:
        required.update(artifact_sacrifice_return_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_artifact_sacrifice_return:invalid:{exc}")
    from ..rules.planar_vote import runtime as planar_dependencies
    try:
        required.update(planar_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_planar_vote:invalid:{exc}")
    from ..rules.fame_fortune_choices import fame_fortune_runtime_dependencies

    try:
        required.update(fame_fortune_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_fame_fortune:invalid:{exc}")
    from ..rules.announced_destruction_controller_tokens import announced_destruction_controller_token_program_dependencies
    from ..rules.artifact_destruction_life import artifact_destruction_life_runtime_dependencies

    try:
        required.update(artifact_destruction_life_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_artifact_destruction_life:invalid:{exc}")
    from ..rules.artifact_destruction_treasure import artifact_destruction_treasure_program_dependencies
    from ..rules.nonbasic_land_source_untap import nonbasic_land_source_untap_program_dependencies
    from ..rules.destroyed_creature_copy import destroyed_creature_copy_program_dependencies
    from ..rules.linked_death_token_copy import (
        linked_death_token_copy_program_dependencies, source_death_copy_program_dependencies,
    )
    from ..rules.destroyed_creature_toughness_life import optional_destroyed_creature_toughness_dependencies
    from ..rules.stack_controller_life_loss import program_dependencies as stack_controller_life_loss_dependencies

    try:
        required.update(stack_controller_life_loss_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_stack_controller_life_loss:invalid:{exc}")
    from ..rules.destroy_nonbasic_land_damage import destroy_nonbasic_land_damage_program_dependencies
    from ..rules.destroy_other_died_draw import destroy_other_died_draw_program_dependencies
    from ..rules.destroy_subtype_toughness_life import destroy_subtype_toughness_program_dependencies

    try:
        required.update(optional_destroyed_creature_toughness_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_destroyed_creature_toughness:invalid:{exc}")
    try:
        required.update(destroy_nonbasic_land_damage_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_destroy_nonbasic_land_damage:invalid:{exc}")
    try:
        required.update(destroy_other_died_draw_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_destroy_other_died_draw:invalid:{exc}")
    try:
        required.update(destroy_subtype_toughness_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_destroy_subtype_toughness:invalid:{exc}")

    try:
        required.update(linked_death_token_copy_program_dependencies(program))
    except (ValueError, TypeError, KeyError) as exc:
        blockers.add(f"runtime_linked_death_token_copy:invalid:{exc}")
    try:
        required.update(source_death_copy_program_dependencies(program))
    except (ValueError, TypeError, KeyError) as exc:
        blockers.add(f"runtime_source_death_copy:invalid:{exc}")
    try:
        required.update(destroyed_creature_copy_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_destroyed_creature_copy:invalid:{exc}")
    try:
        required.update(nonbasic_land_source_untap_program_dependencies(program))
    except (KeyError, TypeError, ValueError) as exc:
        blockers.add(f"runtime_nonbasic_target_source_untap:invalid:{exc}")
    try:
        required.update(announced_destruction_controller_token_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_announced_destruction_controller_tokens:invalid:{exc}")
    try:
        required.update(artifact_destruction_treasure_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_target_artifact_destruction_treasure:invalid:{exc}")
    from ..rules.target_controller_library_reveal import target_controller_library_program_dependencies

    try:
        required.update(target_controller_library_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_target_controller_library_reveal:invalid:{exc}")
    from ..rules.spell_owner_targets import spell_owner_target_dependencies
    from ..rules.aura_attachment_targets import aura_attachment_destruction_dependencies
    from ..rules.compound_target_sets import optional_destroy_roles_runtime_dependencies
    from ..rules.block_capacity_effect import required_block_capacity_runtime_dependencies
    try:
        required.update(required_block_capacity_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_required_block_capacity:invalid:{exc}')
    try:required.update(optional_destroy_roles_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_optional_destroy_roles:invalid:{exc}')
    from ..rules.permanent_predicate_capability_shapes import collect_fixed_permanent_target_runtime_requirements

    collect_fixed_permanent_target_runtime_requirements(program, required, blockers)
    try:required.update(spell_owner_target_dependencies(getattr(program,'target_schema',None)))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_spell_owner_target:invalid:{exc}')
    try:required.update(aura_attachment_destruction_dependencies(program.effects, program.target_schema))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_aura_attachment_target:invalid:{exc}')


def _scheduled_and_day_night_runtime_dependencies(program):
    from ..day_night_model import day_night_toggle_runtime_dependencies
    from ..rules.scheduled_player_shapes import scheduled_player_departure_runtime_dependencies

    return (*scheduled_player_departure_runtime_dependencies(program),
            *day_night_toggle_runtime_dependencies(program))


def _source_event_runtime_requirements(program, required, blockers):
    from ..rules.extra_turn_shapes import compensated_turn_control_runtime_dependencies

    try:
        required.update(compensated_turn_control_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_compensated_turn_control:invalid:{exc}")
    from ..rules.token_creation_capability_shapes import entry_x_program_runtime_dependencies
    try:required.update(entry_x_program_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_entry_x_amount:invalid:{exc}')
    from ..rules.role_token_shapes import shared_monster_target_runtime_dependencies, shared_royal_target_runtime_dependencies
    try:
        required.update(shared_royal_target_runtime_dependencies(program))
        required.update(shared_monster_target_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f'runtime_shared_role_target:invalid:{exc}')
    from ..ravenous_model import ravenous_runtime_dependencies
    try:required.update(ravenous_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_ravenous:invalid:{exc}')
    from ..rules.source_sacrifice_shapes import fixed_source_sacrifice_runtime_dependencies
    try:required.update(fixed_source_sacrifice_runtime_dependencies(program))
    except (ValueError,TypeError,KeyError) as exc:blockers.add(f'runtime_source_sacrifice:invalid:{exc}')
    from ..rules.referenced_damage_shapes import referenced_damage_runtime_dependencies
    try:required.update(referenced_damage_runtime_dependencies(program))
    except (ValueError,TypeError,KeyError) as exc:blockers.add(f'runtime_referenced_damage:invalid:{exc}')
    from ..rules.graveyard_self_return import graveyard_self_return_runtime_dependencies
    try:required.update(graveyard_self_return_runtime_dependencies(program))
    except (ValueError,TypeError,KeyError) as exc:blockers.add(f'runtime_graveyard_source_return:invalid:{exc}')


def _reflexive_and_cast_event_queries(program):
    from ..rules.reflexive_payment_shapes import reflexive_payment_runtime_dependencies
    from ..rules.token_creation_reflexive import empower_jace_runtime_dependencies, token_creation_reflexive_runtime_dependencies
    from ..rules.surveil_reflexive import runtime_dependencies as surveil_return_dependencies
    from ..rules.created_token_counter_shapes import (
        announced_x_token_wipe_runtime_dependencies, granted_attachment_counter_runtime_dependencies,
    )
    from ..cast_event_amounts import cast_mana_value_runtime_dependencies
    from ..rules.event_spell_copy import cast_copy_runtime_dependencies
    from ..rules.gravestorm import gravestorm_program_dependencies
    from ..rules.demonstrate import demonstrate_program_dependencies
    from ..rules.ripple import ripple_program_dependencies
    from ..rules.named_card_copy import program_dependencies as named_copy_program_dependencies
    from ..rules.casting.spell_mana_payments import expend_runtime_dependencies

    return (
        (reflexive_payment_runtime_dependencies,program,'reflexive_payment'),
        (token_creation_reflexive_runtime_dependencies,program,'token_creation_reflexive'),
        (surveil_return_dependencies,program,'surveil_return_reflexive'),
        (empower_jace_runtime_dependencies,program,'empower_jace'),
        (announced_x_token_wipe_runtime_dependencies,program,'announced_x_created_token_destruction'),
        (granted_attachment_counter_runtime_dependencies,program,'granted_attack_attachment_counters'),
        (cast_mana_value_runtime_dependencies,program,'cast_spell_mana_value'),
        (cast_copy_runtime_dependencies,program,'event_spell_copy'),
        (gravestorm_program_dependencies,program,'gravestorm'),
        (demonstrate_program_dependencies,program,'demonstrate'),
        (ripple_program_dependencies,program,'ripple'),
        (named_copy_program_dependencies,program,'distinct_named_copy'),
        (expend_runtime_dependencies,program,'expend'),
    )


def _event_query_runtime_requirements(program):
    """Infer descriptor-owned subscriptions and normalized event queries."""
    from ..public_history_query_model import public_history_query_dependencies
    from ..spell_history_ordinal_model import qualified_spell_ordinal_dependencies
    from ..rules.x_cost_spell_history import first_x_cost_trigger_dependencies
    from ..rules.qualified_attacks import qualified_attack_runtime_dependencies
    from ..rules.chosen_creature_departure import linked_creature_runtime_dependencies
    from ..saddle import saddle_activation_runtime_dependencies, saddled_attack_runtime_dependencies
    from ..rules.entry_permanent_results import (
        entry_animation_runtime_dependencies, entry_destroy_runtime_dependencies,
        tapped_entry_untap_runtime_dependencies, untapped_entry_tap_runtime_dependencies,
    )
    from ..rules.transform_capability_shapes import triggered_source_transform_runtime_dependencies
    from ..rules.subtype_transform import subtype_transform_runtime_dependencies
    from ..rules.unblocked_attackers import unblocked_attacker_runtime_dependencies
    from ..rules.block_characteristics import qualified_block_runtime_dependencies
    from ..rules.attack_batches import qualified_attack_batch_runtime_dependencies
    from ..rules.combat_damaged_player_metrics import program_dependencies as combat_damage_metric_dependencies
    from ..rules.combat_return_search import program_dependencies as return_search_dependencies
    from ..rules.attacked_player_life import attacked_player_life_runtime_dependencies
    from ..rules.combat_damage_entry_history import combat_damage_entry_runtime_dependencies
    from ..rules.event_player_result_shapes import (
        damaged_player_artifact_treasure_runtime_dependencies,
        event_player_damage_runtime_dependencies, spell_cast_count_life_runtime_dependencies,
    )
    from ..rules.scheduled_turn_skip_shapes import scheduled_turn_skip_event_dependencies
    from ..rules.self_zone_move_followups import self_entry_followup_runtime_dependencies
    from ..rules.source_self_entry_counters import source_self_entry_counter_runtime_dependencies
    from ..rules.combat_defending_players import combat_defending_player_runtime_dependencies
    from ..rules.discard_result_shapes import event_player_discard_result_runtime_dependencies
    from ..rules.event_player_targets import event_player_target_runtime_dependencies
    from ..rules.per_player_target_sets import per_player_target_runtime_dependencies
    from ..rules.reanimation_entry_counters import reanimation_entry_counter_runtime_dependencies
    from ..rules.hand_entry_followup import hand_entry_followup_runtime_dependencies
    from ..rules.finality_counters import finality_counter_runtime_dependencies
    from ..rules.target_set_result_sequences import target_set_result_sequence_runtime_dependencies
    from ..rules.targeted_graveyard_outcomes import targeted_graveyard_outcome_runtime_dependencies
    from ..rules.graveyard_exile_branches import graveyard_exile_branch_runtime_dependencies
    from ..rules.graveyard_exile_tokens import graveyard_exile_token_runtime_dependencies
    from ..rules.graveyard_exile_type_outcomes import graveyard_exile_type_outcome_runtime_dependencies
    from ..rules.linked_death_exile_life import death_exile_return_runtime_dependencies
    from ..rules.target_player_sequences import target_player_sequence_runtime_dependencies
    from ..rules.convoked_connive import program_dependencies as convoked_connive_program_dependencies
    from ..rules.stack_controller_payment_shapes import stack_controller_payment_scope_dependencies
    from ..rules.fixed_effect_payment_shapes import fixed_payment_event_player_runtime_dependencies
    from ..rules.artifact_search_exchange import artifact_search_exchange_program_dependencies
    from ..rules.modal_node_capabilities import modal_event_runtime_dependencies
    from ..rules.fixed_resolution_mana_shapes import fixed_resolution_mana_runtime_dependencies
    from ..rules.special_node_shapes import special_result_trigger_runtime_dependencies
    from ..rules.discarded_card_cast import discarded_card_cast_runtime_dependencies
    from ..rules.state_triggers import state_trigger_runtime_dependencies
    from ..rules.received_damage_events import received_damage_runtime_dependencies
    from ..rules.designation_events import designation_event_runtime_dependencies
    from ..rules.room_unlock import room_runtime_dependencies
    from ..source_entry_cast_information import source_entry_cast_program_dependencies
    from ..rules.tribute import tribute_condition_dependencies
    from ..rules.graveyard_return_choices import graveyard_return_choice_runtime_dependencies
    from ..rules.targeted_graveyard_exile import targeted_graveyard_exile_runtime_dependencies
    from ..rules.additional_beginning import additional_beginning_runtime_dependencies
    from ..rules.additional_end_step import additional_end_step_runtime_dependencies
    from ..triggered_mana_model import fixed_triggered_mana_runtime_dependencies
    required, blockers = _affected_player_choice_runtime_requirements(program)
    _source_event_runtime_requirements(program, required, blockers)
    _target_shape_runtime_requirements(program, required, blockers)
    _normalized_event_condition_requirements(program, required, blockers)
    for resolver,value,label in (
        (linked_creature_runtime_dependencies,program,'linked_creature_departure'),
        (public_history_query_dependencies,program.event_condition,'public_history'),
        (qualified_spell_ordinal_dependencies,program.event_condition,'qualified_spell_ordinal'),
        (first_x_cost_trigger_dependencies,program.event_condition,'first_x_cost_spell_cast'),
        (qualified_attack_runtime_dependencies,program,'qualified_attack'),
        (saddle_activation_runtime_dependencies,program,'saddle_activation'),
        (entry_animation_runtime_dependencies,program,'entry_animation'),
        (entry_destroy_runtime_dependencies,program,'entry_destroy'),
        (tapped_entry_untap_runtime_dependencies, program, 'tapped_entry_untap'),
        (untapped_entry_tap_runtime_dependencies, program, 'untapped_opponent_entry_tap'),
        (triggered_source_transform_runtime_dependencies,program,'triggered_source_transform'),
        (subtype_transform_runtime_dependencies,program,'fixed_subtype_transform'),
        (saddled_attack_runtime_dependencies,program,'saddled_attack'),
        (unblocked_attacker_runtime_dependencies,program,'unblocked_attacker'),
        (qualified_block_runtime_dependencies,program,'qualified_block'),
        (qualified_attack_batch_runtime_dependencies,program,'qualified_attack_batch'),
        (attacked_player_life_runtime_dependencies,program,'attacked_player_life'),
        (combat_damage_entry_runtime_dependencies,program,'combat_damage_entry_history'),
        (event_player_damage_runtime_dependencies,program,'event_player_damage'),
        (spell_cast_count_life_runtime_dependencies,program,'spell_cast_count_life'),
        (scheduled_turn_skip_event_dependencies,program,'scheduled_turn_skip_player'),
        (self_entry_followup_runtime_dependencies,program,'self_entry_followup'),
        (source_self_entry_counter_runtime_dependencies,program,'source_self_entry_counter'),
        (combat_defending_player_runtime_dependencies,program,'combat_defending_player'),
        (event_player_discard_result_runtime_dependencies,program,'event_player_discard_result'),
        (damaged_player_artifact_treasure_runtime_dependencies,program,'damaged_player_artifact_treasures'),
        (combat_damage_metric_dependencies, program, 'combat_damaged_player_metric_comparisons'),
        (return_search_dependencies, program, 'combat_return_search'),
        (event_player_target_runtime_dependencies,program,'event_player_target'),
        (per_player_target_runtime_dependencies,program,'per_player_targets'),
        (reanimation_entry_counter_runtime_dependencies,program,'reanimation_entry_counters'),
        (hand_entry_followup_runtime_dependencies,program,'hand_entry_followup'),
        (finality_counter_runtime_dependencies,program,'finality_counter'),
        (target_set_result_sequence_runtime_dependencies,program,'target_set_result_sequence'),
        (targeted_graveyard_outcome_runtime_dependencies,program,'targeted_graveyard_outcome'),
        (graveyard_exile_branch_runtime_dependencies,program,'graveyard_exile_branch'),
        (graveyard_exile_token_runtime_dependencies,program,'graveyard_exile_token'),
        (graveyard_exile_type_outcome_runtime_dependencies,program,'graveyard_exile_type_outcomes'),
        (death_exile_return_runtime_dependencies,program,'linked_death_exile_return'),
        (target_player_sequence_runtime_dependencies,program,'target_player_sequence'),
        (convoked_connive_program_dependencies,program,'convoked_connive'),
        (stack_controller_payment_scope_dependencies,program,'stack_controller_payment_scope'),
        (fixed_payment_event_player_runtime_dependencies,program,'payment_event_player'),
        (artifact_search_exchange_program_dependencies,program,'artifact_search_exchange'),
        *_reflexive_and_cast_event_queries(program),
        (modal_event_runtime_dependencies,program,'modal_event'),
        (fixed_resolution_mana_runtime_dependencies,program,'fixed_resolution_mana'),
        (special_result_trigger_runtime_dependencies,program,'special_result_trigger'),
        (discarded_card_cast_runtime_dependencies,program,'discarded_card_cast'),
        (state_trigger_runtime_dependencies,program,'state_trigger'),
        (received_damage_runtime_dependencies,program,'received_damage'),
        (designation_event_runtime_dependencies,program,'designation_event'),
        (room_runtime_dependencies,program,'room'),
        (source_entry_cast_program_dependencies,program,'source_entry_cast'),
        (tribute_condition_dependencies,program,'tribute_entry'),
        (graveyard_return_choice_runtime_dependencies,program,'graveyard_return_choice'),
        (targeted_graveyard_exile_runtime_dependencies,program,'targeted_graveyard_exile'),
        (_scheduled_and_day_night_runtime_dependencies,program,'scheduled_player_departure'),
        (additional_beginning_runtime_dependencies,program,'additional_beginning'),
        (additional_end_step_runtime_dependencies,program,'additional_end_step'),
        (fixed_triggered_mana_runtime_dependencies,program,'fixed_triggered_mana'),
    ):
        try:required.update(resolver(value))
        except (ValueError,TypeError) as exc:blockers.add(f'runtime_{label}:invalid:{exc}')
    return required,blockers


def _intrinsic_spell_face_dependencies(coverage):
    return {capability for marker, capability in (
        (ADVENTURE_COVERAGE, ADVENTURE_CAPABILITY), (OMEN_COVERAGE, OMEN_CAPABILITY),
    ) if marker in coverage}


def _characteristic_quantity_runtime_requirements(program, values):
    from ..characteristic_fragments import characteristic_quantity_capabilities
    from ..rules.live_modifier_quantities import validate_chosen_color_definition_program

    required = set(characteristic_quantity_capabilities((*values, program.event_condition)))
    blockers = set()
    try:
        validate_chosen_color_definition_program(program, required)
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_chosen_color_definition:invalid:{exc}")
    return required, blockers


def _fixed_damage_value_runtime_requirements(program, required, blockers):
    """Check the runtime owners for fixed and announced damage results."""
    from ..rules.combat_player_creature_damage import combat_player_creature_damage_runtime_dependencies
    from ..rules.fixed_dual_damage import fixed_dual_damage_runtime_dependencies
    from ..rules.enchantment_loyalty_results import loyalty_result_runtime_dependencies
    try:
        required.update(loyalty_result_runtime_dependencies(program))
        from ..rules.announced_three_target_damage import program_dependencies as spell_x_target_dependencies

        required.update(spell_x_target_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_loyalty_damage:invalid:{exc}")
    try:
        required.update(fixed_dual_damage_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_fixed_target_controller_damage:invalid:{exc}')
    try:
        required.update(combat_player_creature_damage_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_combat_player_creature_damage:invalid:{exc}")

def _turn_damage_value_requirements(program, required, blockers):
    from ..rules.damage_capability_shapes import (
        turn_damage_prevention_runtime_dependencies, turn_damage_recovery_runtime_dependencies,
    )

    for name, resolve in (
        ("turn_damage_prevention", turn_damage_prevention_runtime_dependencies),
        ("turn_damage_recovery", turn_damage_recovery_runtime_dependencies),
    ):
        try:
            required.update(resolve(program))
        except (TypeError, ValueError) as exc:
            blockers.add(f"runtime_{name}:invalid:{exc}")


def _value_runtime_requirements(program):
    """Infer the existing minima for typed values and their public predicates."""
    from ..rules.casting.public_conditions import self_public_condition_dependencies

    values = (program.effects, program.handlers, program.target_schema, program.cost_schema)
    required, blockers = _characteristic_quantity_runtime_requirements(program, values)
    from ..rules.apnap_counter_attack_truce import counter_attack_truce_program_dependencies
    try:
        required.update(counter_attack_truce_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_apnap_counter_attack_truce:invalid:{exc}")
    from ..rules.event_optional_draw_shapes import event_optional_draw_runtime_dependencies
    try:required.update(event_optional_draw_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:blockers.add(f'runtime_event_optional_draw:invalid:{exc}')
    from ..rules.fixed_controller_effect_shapes import temporary_life_gain_runtime_dependencies
    from ..rules.public_life_gain_scopes import public_life_gain_runtime_dependencies
    try:
        required.update(public_life_gain_runtime_dependencies(program))
        required.update(temporary_life_gain_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_public_life_gain:invalid:{exc}')
    _turn_damage_value_requirements(program, required, blockers)
    from ..rules.target_library_shuffle import target_shuffle_runtime_dependencies
    try:required.update(target_shuffle_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:blockers.add(f'runtime_target_library_shuffle:invalid:{exc}')
    from ..rules.permanent_subtype_hand_queries import permanent_subtype_hand_runtime_dependencies
    try:required.update(permanent_subtype_hand_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:blockers.add(f'runtime_permanent_subtype_hand:invalid:{exc}')
    from ..source_prevention import source_block_combat_runtime_dependencies
    try:required.update(source_block_combat_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:blockers.add(f'runtime_source_block_combat:invalid:{exc}')
    from ..rules.target_all_counter_removal import target_all_counter_variant_runtime_dependencies
    try:required.update(target_all_counter_variant_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:blockers.add(f'runtime_target_all_counter_variant:invalid:{exc}')
    from ..rules.chosen_counter_removal import chosen_counter_removal_runtime_dependencies
    try:required.update(chosen_counter_removal_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:blockers.add(f'runtime_chosen_counter_removal:invalid:{exc}')
    from ..rules.conditional_target_preparation import conditional_preparation_runtime_dependencies
    try:
        required.update(conditional_preparation_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_conditional_target_preparation:invalid:{exc}')
    from ..reciprocal_power_damage import reciprocal_power_damage_runtime_dependencies
    try:
        required.update(reciprocal_power_damage_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_reciprocal_power_damage:invalid:{exc}')
    from ..rules.counter_spell_suspend import counter_suspend_runtime_dependencies
    try:
        required.update(counter_suspend_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_counter_suspend:invalid:{exc}")
    from ..rules.counter_spelljack import counter_spelljack_runtime_dependencies
    try:
        required.update(counter_spelljack_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_counter_spelljack:invalid:{exc}")
    from ..rules.stack_counter_followup import stack_counter_followup_runtime_dependencies
    try:
        required.update(stack_counter_followup_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_stack_counter_followup:invalid:{exc}")
    _fixed_damage_value_runtime_requirements(program, required, blockers)
    from ..rules.multikicker_target_shapes import program_dependencies as multikicker_target_dependencies
    try:
        required.update(multikicker_target_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_multikicker_targets:invalid:{exc}")
    try:
        required.update(next_turn_effect_dependencies(program.effects))
    except ValueError as exc:
        blockers.add(f"runtime_next_turn_duration:invalid:{exc}")
    from ..rules.grouped_tapped_merfolk import runtime_dependencies as grouped_tap_dependencies
    try:
        required.update(grouped_tap_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_grouped_tap:invalid:{exc}")
    from ..source_tap_effect import source_tap_effect_dependencies
    from ..rules.tap_state_capability_shapes import untap_runtime_dependencies
    try:
        required.update(source_tap_effect_dependencies(program.effects))
        required.update(untap_runtime_dependencies(program))
    except ValueError as exc:
        blockers.add(f"runtime_source_tap_duration:invalid:{exc}")
    try:
        required.update(self_public_condition_dependencies((program.handlers, program.cost_schema)))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_self_public_condition:invalid:{exc}")
    from ..rules.cast_name_graveyard_returns import cast_name_graveyard_return_runtime_dependencies

    try:
        required.update(cast_name_graveyard_return_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_typed_result_amount:invalid:{exc}")
    _typed_amount_value_runtime_requirements(program, values, required, blockers)
    try:
        from ..rules.fixed_effect_clause_shapes import source_characteristic_tap_runtime_dependencies
        required.update(source_characteristic_tap_runtime_dependencies(program))
        required.update(fixed_resolution_characteristics_runtime_dependencies(program))
        required.update(temporary_creature_type_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_resolution_characteristics:invalid:{exc}")
    try:
        required.update(linked_ability_exile_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_linked_ability_exile:invalid:{exc}")
    from ..rules.delayed_draw_capability_shapes import turn_creature_cast_draw_runtime_dependencies
    from ..rules.next_creature_cast_entry import next_creature_cast_entry_runtime_dependencies
    from ..rules.same_turn_life_gain_loss import runtime_dependencies as life_gain_loss_dependencies

    try:
        required.update(turn_creature_cast_draw_runtime_dependencies(program))
        required.update(next_creature_cast_entry_runtime_dependencies(program))
        required.update(life_gain_loss_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_turn_creature_cast_draw:invalid:{exc}")
    from ..rules.exile_count_reveal import FIELD as COUNTED, TEMPLATE as COUNT_TEMPLATE, closed, DEPS
    if program.provenance.get("template_id") == COUNT_TEMPLATE or any(COUNTED in e for e in program.effects):
        if not closed(program):
            blockers.add("runtime_exile_count_reveal:invalid")
        required.update(DEPS)
    from ..rules.delayed_land_untap import delayed_land_untap_runtime_dependencies

    try:
        required.update(delayed_land_untap_runtime_dependencies(program))
    except ValueError as exc:
        blockers.add(f"runtime_delayed_land_untap:invalid:{exc}")
    try:
        required.update(fixed_target_color_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_fixed_target_color:invalid:{exc}")
    from ..rules.defender_permission_effect import temporary_defender_permission_runtime_dependencies
    try:
        required.update(temporary_defender_permission_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_defender_permission:invalid:{exc}")
    from ..query_effect_amount_model import CAST_X_HALF_LIFE_DRAW_CAPABILITY
    from ..rules.cast_x_half_life_draw import validate_cast_x_half_life_draw_program

    try:
        cast_x_capabilities = cast_x_runtime_dependencies(values)
        if CAST_X_HALF_LIFE_DRAW_CAPABILITY in cast_x_capabilities:
            validate_cast_x_half_life_draw_program(program)
        required.update(cast_x_capabilities)
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_cast_x_amount:invalid:{exc}")
    return required, blockers


def _attached_subtype_otherwise_runtime_dependencies(program):
    from ..bound_declaration_model import (
        ATTACHED_SUBTYPE_OTHERWISE_TEMPLATE, BOUND_DECLARATION_HANDLER,
        BoundStaticDeclarationRulesSpec, attached_subtype_otherwise_restrictions,
    )

    if program.provenance.get("template_id") != ATTACHED_SUBTYPE_OTHERWISE_TEMPLATE:
        return ()
    from ..semantic_runtime.conditional_continuous import FixedPublicStateCharacteristicsHandler

    if ((program.event, program.active_zone) != ("characteristics.evaluate", "battlefield")
            or len(program.handlers) != 2 or program.target_schema is not None or program.cost_schema is not None):
        raise ValueError("Complementary attached branches need both original static components")
    stats, restraint = program.handlers
    node = FixedPublicStateCharacteristicsHandler().validate(stats)
    if (node.target_kind != "attached" or node.subject_types_all != ("creature",)
            or node.abilities or node.fragments or not (node.power or node.toughness)):
        raise ValueError("A positive attached subtype supplies a fixed stat modifier")
    expected = attached_subtype_otherwise_restrictions(node.source_condition)
    fragment = restraint.get("fragment", {})
    if (restraint.get("handler_id") != BOUND_DECLARATION_HANDLER
            or fragment.get("kind") != "bound_static_declaration_rules"
            or BoundStaticDeclarationRulesSpec.from_dict(fragment.get("value")) != expected):
        raise ValueError("The negative branch must prohibit attack and block on the complementary attached creature")
    return tuple(sorted({"continuous.attached.fixed_characteristics", *expected.required_capabilities()}))


def _fixed_keywords_and_color_protection_runtime_dependencies(program):
    from ..compiler.attached_ability_templates import FIXED_KEYWORDS_AND_COLOR_PROTECTION_TEMPLATE

    if program.provenance.get("template_id") != FIXED_KEYWORDS_AND_COLOR_PROTECTION_TEMPLATE:
        return ()
    if ((program.event, program.active_zone) != ("characteristics.evaluate", "battlefield")
            or len(program.handlers) != 2 or program.target_schema is not None or program.cost_schema is not None):
        raise ValueError("Fixed keywords and color protection require both original static grants")
    ordinary, protected = program.handlers
    if (ordinary.get("handler_id") != "continuous.ability.fixed-query-keyword-grant.v1"
            or protected.get("handler_id") != "continuous.ability.fixed-query-protection-grant.v2"
            or ordinary.get("condition") != protected.get("condition")):
        raise ValueError("Fixed keywords and color protection must govern the same current recipients")
    return ("continuous.ability.fixed_query_keyword_grant", "protection.typed.debt")


def _turn_source_enchantment_creature_keywords_runtime_dependencies(program):
    from ..compiler.conditional_granted_ability_templates import TURN_SOURCE_ENCHANTMENT_CREATURE_KEYWORDS_TEMPLATE

    if program.provenance.get("template_id") != TURN_SOURCE_ENCHANTMENT_CREATURE_KEYWORDS_TEMPLATE:
        return ()
    from ..continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec
    from ..object_predicate import ObjectQuerySpec
    from ..semantic_runtime.conditional_continuous import ConditionalTypedKeywordHandler

    if ((program.event, program.active_zone) != ("characteristics.evaluate", "battlefield")
            or len(program.handlers) != 2 or program.target_schema is not None
            or program.cost_schema is not None or program.effects
            or any("recipient" in item for item in program.handlers)):
        raise ValueError("Conditional source and enchantment-creature grants require both original static branches")
    handler = ConditionalTypedKeywordHandler()
    source, others = (handler.validate(item) for item in program.handlers)
    controller_turn = FixedPublicStateConditionSpec(FixedPublicStateConditionKind.CONTROLLER_TURN)
    if (source.source_condition != controller_turn or others.source_condition != controller_turn
            or source.target_kind != "source" or others.target_kind != "fixed_query"
            or others.target_controller != "source_controller" or not others.exclude_source
            or others.predicate != ObjectQuerySpec(zones=("battlefield",), types_all=("creature", "enchantment"))):
        raise ValueError("The current controller turn grant requires disjoint source and enchantment-creature recipients")
    if (source.power or source.toughness or others.power or others.toughness
            or source.abilities != others.abilities or source.fragments != others.fragments):
        raise ValueError("Conditional source and enchantment creatures require the same complete typed keyword list")
    return handler.capability_dependencies


def _controller_player_and_permanent_hexproof_runtime_dependencies(program):
    from ..compiler.player_target_protection_nodes import (
        PLAYER_HUMAN_HEXPROOF_TEMPLATE, PLAYER_PLANESWALKER_CREATURE_HEXPROOF_TEMPLATE,
    )

    template = program.provenance.get("template_id")
    if template not in {PLAYER_HUMAN_HEXPROOF_TEMPLATE, PLAYER_PLANESWALKER_CREATURE_HEXPROOF_TEMPLATE}:
        return ()
    from ..object_predicate import ObjectQuerySpec
    from ..semantic_runtime.continuous_components import FixedQueryKeywordGrantHandler
    from ..semantic_runtime.player_target_protection import PlayerTargetProtectionHandler

    battlefield = ("battlefield",)
    if template == PLAYER_HUMAN_HEXPROOF_TEMPLATE:
        expected = ((ObjectQuerySpec(zones=battlefield, subtypes_all=("human",)), False),)
    else:
        expected = (
            (ObjectQuerySpec(zones=battlefield, types_all=("planeswalker",)), False),
            (ObjectQuerySpec(zones=battlefield, types_all=("creature",)), True),
        )
    if ((program.event, program.active_zone) != ("characteristics.evaluate", "battlefield")
            or len(program.handlers) != len(expected) + 1 or program.target_schema is not None
            or program.cost_schema is not None or program.effects):
        raise ValueError("Compound Hexproof requires a player grant and every original permanent grant")
    player, *permanents = program.handlers
    player_handler = PlayerTargetProtectionHandler()
    if player_handler.validate(player) != "hexproof":
        raise ValueError("Compound Hexproof requires player Hexproof")
    permanent_handler = FixedQueryKeywordGrantHandler()
    for item, (predicate, exclude_source) in zip(permanents, expected):
        node = permanent_handler.validate(item)
        if (node.target_controller != "source_controller" or node.predicate != predicate
                or node.exclude_source != exclude_source or node.abilities != ("Hexproof",) or node.fragments):
            raise ValueError("Compound Hexproof requires the original controlled permanent queries and source exclusion")
    return (*player_handler.capability_dependencies, *permanent_handler.capability_dependencies,
            "target.protection.hexproof_permanent")


def _controller_turn_player_and_source_hexproof_runtime_dependencies(program):
    from ..compiler.player_target_protection_nodes import TURN_PLAYER_AND_SOURCE_HEXPROOF_TEMPLATE

    if program.provenance.get("template_id") != TURN_PLAYER_AND_SOURCE_HEXPROOF_TEMPLATE:
        return ()
    from ..semantic_runtime.conditional_continuous import FixedPublicStateCharacteristicsHandler
    from ..semantic_runtime.player_target_protection import (
        CONTROLLER_TURN_PLAYER_HEXPROOF_CONDITION, ControllerTurnPlayerHexproofHandler,
    )

    if ((program.event, program.active_zone) != ("characteristics.evaluate", "battlefield")
            or len(program.handlers) != 2 or program.target_schema is not None
            or program.cost_schema is not None or program.effects or "recipient" in program.handlers[1]):
        raise ValueError("Turn-scoped Hexproof requires both player and source grants")
    player, source = program.handlers
    player_handler = ControllerTurnPlayerHexproofHandler()
    player_handler.validate(player)
    node = FixedPublicStateCharacteristicsHandler().validate(source)
    if (node.source_condition != CONTROLLER_TURN_PLAYER_HEXPROOF_CONDITION
            or node.target_kind != "source" or node.abilities != ("Hexproof",)
            or node.power or node.toughness or node.fragments):
        raise ValueError("Turn-scoped Hexproof requires the same current controller turn on the source")
    return (*player_handler.capability_dependencies, "target.protection.hexproof_permanent")


def _declaration_rule_runtime_requirements(program, required, blockers):
    """Aggregate independent declaration owners without changing their diagnostics."""
    from .event_subscription_requirements import collect_bound_result_runtime_requirements

    collect_bound_result_runtime_requirements(program, required, blockers)
    from ..declaration_condition_runtime import defending_player_rad_block_dependencies
    from ..rules.attack_counter_unblockable import attack_counter_unblockable_runtime_dependencies
    from ..rules.counter_placement_blocking import counter_placement_blocking_program_dependencies
    from ..rules.echo_capability_shapes import discard_echo_runtime_dependencies
    from ..rules.source_counter_reflexive import source_counter_reflexive_runtime_dependencies
    from ..rules.third_resolved_source_trigger import third_source_trigger_runtime_dependencies
    from ..rules.temporary_all_blockers import temporary_all_blocker_runtime_dependencies
    from ..rules.temporary_declaration_restrictions import source_controlled_block_program_dependencies
    from ..rules.match_outcome_restrictions import match_outcome_restriction_runtime_dependencies
    from ..semantic_runtime.untap_steps import static_extra_turn_skip_dependencies
    from ..rules.equipped_planeswalker import equipped_damage_runtime_dependencies
    from ..rules.equipment_unattach_protection import equipment_unattach_protection_runtime_dependencies
    from ..rules.loyalty_attachment import loyalty_attachment_runtime_dependencies
    from ..rules.transform_opponent_win import victory_runtime_dependencies
    from ..rules.variable_library_selection_shapes import (
        combat_damage_creature_land_runtime_dependencies, devotion_library_win_runtime_dependencies,
        kicked_land_count_selection_runtime_dependencies,
    )
    from ..rules.next_turn_attack_restrictions import directional_attack_runtime_dependencies
    from ..rules.temporary_attack_requirements import (
        created_token_combat_attack_program_dependencies, temporary_attack_requirement_runtime_dependencies,
        goad_chapter_program_dependencies,
    )
    from ..rules.fixed_effect_clause_shapes import shared_damage_attack_runtime_dependencies
    from ..maximum_hand_size import linked_maximum_runtime_dependencies
    from ..linked_card_type import linked_card_type_protection_runtime_dependencies
    from ..rules.linked_entry_opponent import linked_entry_opponent_runtime_dependencies
    from ..rules.chosen_color_target_shapes import linked_color_protection_runtime_dependencies
    from ..rules.chosen_counter_placement import chosen_counter_placement_program_dependencies
    from ..rules.controlled_attachment_batch import controlled_attachment_set_runtime_dependencies
    from ..rules.creature_stat_counter_set import other_creature_stat_counter_runtime_dependencies
    from ..rules.time_travel import time_travel_program_dependencies
    from ..rules.controlled_arrival_proliferate import controlled_arrival_proliferate_program_dependencies
    from ..rules.captured_draw_keyword_grant import captured_draw_keyword_grant_program_dependencies
    from ..rules.nonhuman_undying_anthem import nonhuman_undying_anthem_runtime_dependencies
    from .turn_result_requirements import turn_result_runtime_resolvers
    from ..rules.opponent_blight import opponent_blight_program_dependencies

    for resolver, label in (
        *turn_result_runtime_resolvers(),
        (defending_player_rad_block_dependencies, "defending_player_rad_block"),
        (source_block_pair_runtime_dependencies, 'source_block_pair'),
        (source_controlled_block_program_dependencies, 'source_controlled_block'),
        (counter_placement_blocking_program_dependencies, "counter_placement_blocking"),
        (time_travel_program_dependencies, "time_travel"),
        (controlled_arrival_proliferate_program_dependencies, "controlled_arrival_proliferate"),
        (discard_echo_runtime_dependencies, "discard_echo"),
        (source_counter_reflexive_runtime_dependencies, 'source_counter_reflexive'),
        (third_source_trigger_runtime_dependencies, 'third_source_trigger'),
        (attack_counter_unblockable_runtime_dependencies, 'attack_counter_unblockable'),
        (fixed_blocker_runtime_dependencies, 'fixed_blocker'),
        (match_outcome_restriction_runtime_dependencies, "match_outcome_restriction"),
        (static_extra_turn_skip_dependencies, "static_extra_turn_skip"),
        (equipped_damage_runtime_dependencies, "equipped_planeswalker_combat_loyalty"),
        (equipment_unattach_protection_runtime_dependencies, "equipment_unattachment_protection"),
        (loyalty_attachment_runtime_dependencies, "loyalty_attachment"),
        (victory_runtime_dependencies, "upkeep_game_win"),
        (devotion_library_win_runtime_dependencies, "devotion_library_win"),
        (combat_damage_creature_land_runtime_dependencies, "combat_damage_creature_land"),
        (kicked_land_count_selection_runtime_dependencies, "kicked_land_count_selection"),
        (temporary_all_blocker_runtime_dependencies, 'temporary_all_blocker'),
        (temporary_attack_requirement_runtime_dependencies, 'temporary_attack_requirement'),
        (created_token_combat_attack_program_dependencies, "created_token_combat_attack_requirement"),
        (directional_attack_runtime_dependencies, 'directional_attack_restriction'),
        (goad_chapter_program_dependencies, 'goad_chapter'),
        (shared_damage_attack_runtime_dependencies, "shared_damage_attack_requirement"),
        (linked_entry_opponent_runtime_dependencies, "linked_entry_opponent"),
        (linked_card_type_protection_runtime_dependencies, "linked_card_type_protection"),
        (linked_color_protection_runtime_dependencies, "linked_color_protection"),
        (chosen_counter_placement_program_dependencies, "chosen_counter_placement"),
        (controlled_attachment_set_runtime_dependencies, "controlled_attachment_set"),
        (other_creature_stat_counter_runtime_dependencies, "other_creature_stat_counter_set"),
        (captured_draw_keyword_grant_program_dependencies, "captured_draw_keyword_grant"),
        (linked_maximum_runtime_dependencies, "linked_player_maximum"),
        (_attached_subtype_otherwise_runtime_dependencies, "attached_subtype_otherwise"),
        (_fixed_keywords_and_color_protection_runtime_dependencies, "fixed_keywords_and_color_protection"),
        (nonhuman_undying_anthem_runtime_dependencies, "nonhuman_undying_anthem"),
        (opponent_blight_program_dependencies, "opponent_blight"),
        (_turn_source_enchantment_creature_keywords_runtime_dependencies, "turn_source_enchantment_creature_keywords"),
        (_controller_player_and_permanent_hexproof_runtime_dependencies, "controller_player_and_permanent_hexproof"),
        (_controller_turn_player_and_source_hexproof_runtime_dependencies, "controller_turn_player_and_source_hexproof"),
    ):
        try:
            required.update(resolver(program))
        except (ValueError, TypeError) as exc:
            blockers.add(f'runtime_{label}:invalid:{exc}')


def _dynamic_reference_runtime_requirements(program):
    """Gather announced targets, live dealer references and public query minima."""
    required = set()
    blockers = set()
    from ..rules.damage_capability_shapes import dealt_damage_life_gain_runtime_dependencies
    from ..rules.excess_damage_treasure import excess_treasure_runtime_dependencies

    try:
        required.update(dealt_damage_life_gain_runtime_dependencies(program))
        required.update(excess_treasure_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_dealt_life_gain:invalid:{exc}")
    from ..rules.experience_results import experience_program_dependencies

    try:
        required.update(experience_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_experience_results:invalid:{exc}")
    from ..rules.optional_counter_capability_shapes import (
        controlled_combat_quest_counter_runtime_dependencies, owned_graveyard_quest_counter_runtime_dependencies,
    )
    from ..rules.opponent_end_step_zero_life_counter import program_dependencies as opponent_end_step_counter_dependencies
    for name, resolver in (
        ("owned_graveyard_quest_counter", owned_graveyard_quest_counter_runtime_dependencies),
        ("controlled_combat_quest_counter", controlled_combat_quest_counter_runtime_dependencies),
        ("opponent_end_step_zero_life_counter", opponent_end_step_counter_dependencies),
    ):
        try:
            required.update(resolver(program))
        except (TypeError, ValueError) as exc:
            blockers.add(f"runtime_{name}:invalid:{exc}")
    from ..rules.target_creature_power_results import target_creature_power_runtime_dependencies
    try:
        required.update(target_creature_power_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_target_creature_power:invalid:{exc}')
    from ..rules.cumulative_graveyard_upkeep import cumulative_graveyard_upkeep_runtime_dependencies
    try:required.update(cumulative_graveyard_upkeep_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_graveyard_upkeep:invalid:{exc}')
    from ..rules.attachment_source_return import attachment_source_return_runtime_dependencies
    try:required.update(attachment_source_return_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:blockers.add(f'runtime_attachment_source_return:invalid:{exc}')
    from ..rules.cumulative_effect_cost_upkeep import cumulative_effect_cost_upkeep_runtime_dependencies
    try:required.update(cumulative_effect_cost_upkeep_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_upkeep_effect_cost:invalid:{exc}')
    from ..rules.cumulative_alternative_mana_upkeep import cumulative_alternative_mana_upkeep_runtime_dependencies
    try:required.update(cumulative_alternative_mana_upkeep_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_alternative_mana_upkeep:invalid:{exc}')
    from ..rules.cumulative_counter_upkeep import cumulative_counter_upkeep_runtime_dependencies
    try:required.update(cumulative_counter_upkeep_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_cumulative_counter_upkeep:invalid:{exc}')
    from ..rules.cumulative_object_upkeep import cumulative_object_upkeep_runtime_dependencies
    try:required.update(cumulative_object_upkeep_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_cumulative_object_upkeep:invalid:{exc}')
    from ..rules.source_counter_cast_value import source_counter_cast_runtime_dependencies
    try:required.update(source_counter_cast_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_source_counter_cast:invalid:{exc}')
    from ..rules.event_outcome_shapes import event_outcome_runtime_dependencies
    try: required.update(event_outcome_runtime_dependencies(program))
    except (TypeError,ValueError) as exc: blockers.add(f'runtime_event_outcome:invalid:{exc}')
    from ..rules.stack_target_change_shapes import single_stack_target_change_runtime_dependencies
    try:
        required.update(single_stack_target_change_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_stack_target_change:invalid:{exc}')
    from ..rules.stack_spell_copy_shapes import qualified_stack_copy_runtime_dependencies
    try:required.update(qualified_stack_copy_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_qualified_stack_copy:invalid:{exc}')
    from ..rules.combat_damage_library_access import combat_damage_library_program_dependencies
    from ..rules.fixed_counter_movement import fixed_counter_movement_program_dependencies
    from ..rules.departure_counter_transfer import departure_counter_transfer_program_dependencies
    from ..rules.targeted_opponent_library_top import opponent_top_exile_program_dependencies
    from ..rules.defender_land_reveal import program_dependencies as defender_land_dependencies
    from ..rules.defending_player_top_exile import defending_player_top_exile_program_dependencies
    from ..rules.impulse_access_capability_shapes import shuffled_top_free_play_runtime_dependencies
    from ..rules.land_entry_library_exile import land_entry_top_exile_program_dependencies
    from ..rules.loyalty_spell_results import loyalty_spell_result_runtime_dependencies
    from ..rules.loyalty_permission_programs import additional_loyalty_program_dependencies

    for owner, resolver in (
        ("defender_land_reveal", defender_land_dependencies),
        ("defending_player_top_exile", defending_player_top_exile_program_dependencies),
        ("land_entry_top_exile", land_entry_top_exile_program_dependencies),
        ("combat_damage_library_access", combat_damage_library_program_dependencies),
        ("shuffled_top_free_play", shuffled_top_free_play_runtime_dependencies),
        ("fixed_loyalty_spell_result", loyalty_spell_result_runtime_dependencies),
        ("additional_loyalty_permission", additional_loyalty_program_dependencies),
    ):
        try:
            required.update(resolver(program))
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"runtime_{owner}:invalid:{exc}")
    try:
        required.update(opponent_top_exile_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_opponent_top_exile:invalid:{exc}")
    try:
        required.update(fixed_counter_movement_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_fixed_counter_movement:invalid:{exc}")
    try:
        required.update(departure_counter_transfer_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_departure_counter_transfer:invalid:{exc}")
    try:
        required.update(announced_target_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_target_count:invalid:{exc}')
    from ..rules.fixed_controller_effect_shapes import player_history_life_loss_runtime_dependencies
    try:
        required.update(player_history_life_loss_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_player_history:invalid:{exc}')
    try:
        from ..rules.event_damage_sources import event_damage_source_runtime_dependencies
        required.update(event_damage_source_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_event_damage_source:invalid:{exc}')
    try:
        required.update(object_query_capabilities((program.effects,program.handlers,program.target_schema)))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_query:invalid:{exc}')
    return required, blockers


def _player_quantity_runtime_requirements(program,required,blockers):
    from ..rules.library_search_rules import repeat_plains_search_program_dependencies
    from ..rules.black_devotion_library_search import black_devotion_search_runtime_dependencies
    from ..rules.query_bound_library_search import source_death_power_search_program_dependencies

    try:
        required.update(source_death_power_search_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_source_death_power_search:invalid:{exc}")
    try:
        required.update(black_devotion_search_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_black_devotion_search:invalid:{exc}")
    from ..rules.controlled_land_mana_value_search import controlled_land_mana_value_program_dependencies

    try:
        required.update(controlled_land_mana_value_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_controlled_land_mana_value_search:invalid:{exc}")
    try:
        required.update(repeat_plains_search_program_dependencies(program))
        from ..semantic_choices.land_surplus import dependencies as departure_search_dependencies
        required.update(departure_search_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_repeat_plains_search:invalid:{exc}")
    """Validate independently bound public player quantities and their frames."""
    from ..rules.current_life_effect_amounts import current_life_program_dependencies
    from ..rules.owned_commander_amount import owned_commander_amount_runtime_dependencies
    from ..rules.opponent_draw_result import opponent_draw_dependencies
    from ..rules.turn_life_loss_recovery import turn_life_loss_program_dependencies
    from ..rules.target_player_query_amounts import target_player_query_program_dependencies
    from ..rules.per_player_query_life import per_player_query_life_program_dependencies
    from ..rules.source_charge_life_totals import source_charge_life_program_dependencies
    from ..semantic_runtime.self_entry_counters import typed_dynamic_entry_counter_runtime_dependencies
    for resolver,label in ((current_life_program_dependencies,'current_life'),
            (opponent_draw_dependencies, 'distinct_opponent_draw'),
            (owned_commander_amount_runtime_dependencies, 'owned_commander_amount'),
            (typed_dynamic_entry_counter_runtime_dependencies, 'typed_dynamic_entry_counter'),
            (source_charge_life_program_dependencies, 'source_charge_life_total'),
            (turn_life_loss_program_dependencies,'turn_life_loss'),
            (target_player_query_program_dependencies,'target_player_query'),
            (per_player_query_life_program_dependencies,'per_player_query_life'),
            (target_hand_count_runtime_dependencies,'target_hand_count')):
        try:required.update(resolver(program))
        except (ValueError,TypeError) as exc:blockers.add(f'runtime_{label}:invalid:{exc}')


def _temporary_player_rule_requirements(program, required, blockers):
    from ..rules.turn_retained_resolution_mana import fight_excess_red_program_dependencies
    try:
        required.update(fight_excess_red_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_fight_excess_red:invalid:{exc}")
    from ..rules.next_spell_payment import (
        turn_color_spell_protection_runtime_dependencies, turn_spell_source_color_protection_runtime_dependencies,
    )

    from ..draw_redirect_model import temporary_draw_redirect_runtime_dependencies
    from ..rules.turn_creature_target_prohibition import turn_creature_target_prohibition_program_dependencies
    from ..rules.next_draw_replacement_shapes import next_draw_replacement_runtime_dependencies

    required.update(qualified_hexproof_runtime_dependencies(program))
    try:
        required.update(temporary_draw_redirect_runtime_dependencies(program))
        required.update(next_draw_replacement_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_temporary_draw_redirect:invalid:{exc}")
    try:
        required.update(temporary_cast_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_temporary_cast_restriction:invalid:{exc}")
    try:
        required.update(turn_color_spell_protection_runtime_dependencies(program))
        required.update(turn_spell_source_color_protection_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_turn_color_spell_protection:invalid:{exc}")
    try:
        required.update(turn_creature_target_prohibition_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_turn_creature_target_prohibition:invalid:{exc}")


def _action_permission_runtime_requirements(program, required, blockers):
    from ..kicker import positive_generic_kicker_runtime_dependencies
    from ..rules.library_order_shapes import paid_private_top_cycle_runtime_dependencies
    from ..rules.controller_hand_exile import controller_hand_exile_program_dependencies
    from ..rules.player_capped_land_reveal import player_capped_land_reveal_runtime_dependencies
    from ..rules.exert import guarded_exert_runtime_dependencies, other_creature_extra_combat_runtime_dependencies
    from ..extra_combat_model import protected_goad_runtime_dependencies
    from ..semantic_runtime.action_permissions import qualified_library_top_runtime_dependencies
    from ..semantic_runtime.mana_spending import tap_mana_multiplier_runtime_dependencies

    for resolver, label in (
        (qualified_library_top_runtime_dependencies, "qualified_library_top"),
        (paid_private_top_cycle_runtime_dependencies, "paid_private_top_cycle"),
        (controller_hand_exile_program_dependencies, "controller_hand_exile"),
        (positive_generic_kicker_runtime_dependencies, "positive_generic_kicker"),
        (player_capped_land_reveal_runtime_dependencies, "player_capped_land_reveal"),
        (tap_mana_multiplier_runtime_dependencies, "tap_mana_multiplier"),
        (guarded_exert_runtime_dependencies, "guarded_exert"),
        (other_creature_extra_combat_runtime_dependencies, "other_creature_extra_combat"),
        (protected_goad_runtime_dependencies, "protected_goad_combat"),
    ):
        try:
            required.update(resolver(program))
        except (ValueError, TypeError) as exc:
            blockers.add(f"runtime_{label}:invalid:{exc}")


def _battlefield_runtime_requirements(program, required, blockers):
    from ..rules.hideaway_library import hideaway_selection_program_dependencies
    from ..rules.hideaway_play import hideaway_play_program_dependencies
    from ..rules.activation.battlefield_grants import battlefield_grant_runtime_dependencies
    from ..end_combat_counterpart_runtime import end_combat_counterpart_runtime_dependencies
    from .impending import impending_program_dependencies
    from ..rules.damage_capability_shapes import (
        controller_damage_result_life_floor_runtime_dependencies, half_damage_prevention_runtime_dependencies,
        noncombat_prevention_life_runtime_dependencies,
        source_relative_damage_runtime_dependencies,
    )
    from ..rules.all_player_turn_rules import all_player_turn_rule_runtime_dependencies
    from ..rules.main_phase_creature_cohort import creature_cohort_addendum_program_dependencies
    from ..rules.turn_match_outcome_protection import turn_match_outcome_runtime_dependencies
    from ..semantic_runtime.battlefield_cascade_grants import (
        first_exile_cascade_runtime_dependencies, first_treasure_cascade_runtime_dependencies,
    )
    from ..semantic_runtime.static_cast_rules import controller_spell_split_second_dependencies
    from ..rules.characteristic_life_exchange import characteristic_life_exchange_program_dependencies
    from ..rules.graveyard_aura_entry import graveyard_aura_entry_runtime_dependencies
    from ..rules.player_life_exchange import player_life_exchange_runtime_dependencies
    from ..rules.random_activation_target import random_activation_target_runtime_dependencies
    from ..rules.die_roll_draw import die_draw_hand_size_runtime_dependencies
    from ..rules.die_roll_token_count import die_token_count_runtime_dependencies
    from ..rules.rolled_graveyard_reanimation import die_graveyard_reanimation_runtime_dependencies
    from ..rules.rolled_combat_counters import die_counter_result_runtime_dependencies
    from ..rules.targeted_attack_die_copy import targeted_attack_die_copy_dependencies
    from ..rules.die_roll_library_depth import die_library_depth_runtime_dependencies
    from ..rules.random_opponent_damage import random_opponent_damage_runtime_dependencies
    from ..rules.current_combat_blocker_count import current_blocker_bonus_runtime_dependencies
    from ..rules.defending_land_power_pump import defending_land_power_pump_runtime_dependencies
    from ..rules.source_power_self_counters import runtime_dependencies as source_power_self_counter_dependencies
    from ..rules.finite_damage_redirection import finite_damage_redirection_runtime_dependencies
    from ..rules.controller_damage_redirection import redirection_program_dependencies
    from ..rules.grantor_damage_redirection import grantor_redirect_activation_dependencies
    from ..rules.chosen_damage_redirection import chosen_damage_redirection_runtime_dependencies
    from ..semantic_runtime.random_hand_look import random_hand_look_runtime_dependencies
    from ..semantic_runtime.announced_unblockable_power import announced_unblockable_power2_runtime_dependencies
    from ..semantic_runtime.damage_and_controller_draw_x import damage_and_draw_x_runtime_dependencies
    from ..semantic_runtime.turn_graveyard_loss import turn_graveyard_loss_runtime_dependencies
    from ..semantic_runtime.goad_draw_mana import goad_draw_add_red_runtime_dependencies
    from ..semantic_runtime.roll_d4_treasure_pass_right import roll_d4_treasures_pass_right_runtime_dependencies
    from ..semantic_runtime.target_become_prepared import target_become_prepared_runtime_dependencies
    from ..semantic_runtime.multi_zone_artifact_copy import multi_zone_artifact_copy_runtime_dependencies
    from ..semantic_runtime.ghost_vacuum import ghost_vacuum_runtime_dependencies
    from ..semantic_runtime.mass_sacrifice_reanimate_prior import mass_sac_reanimate_prior_runtime_dependencies
    from ..semantic_runtime.graveyard_adventure import graveyard_adventure_runtime_dependencies
    from ..rules.qualified_destruction import combat_damaged_controller_destruction_runtime_dependencies
    from ..rules.live_modifier_quantities import controller_turn_life_loss_modifier_runtime_dependencies
    from ..rules.temporary_ability_grant import (
        combat_prevention_draw_runtime_dependencies, temporary_combat_draw_unblockable_runtime_dependencies,
        temporary_combat_firebending_runtime_dependencies, power_bounded_combat_draw_runtime_dependencies,
        indestructible_damage_counters_runtime_dependencies,
    )
    from ..rules.untap_tap_damage_grant import untap_tap_damage_program_dependencies
    from ..rules.departing_x_reflexive import program_dependencies as departure_x_program_dependencies
    from ..rules.name_stickers import program_dependencies as name_sticker_program_dependencies
    from ..resolving_cast_budget_model import program_dependencies as budgeted_cast_dependencies
    from ..rules.source_counter_kind_draw import source_counter_kind_draw_runtime_dependencies
    from ..rules.source_mutation_damage import source_mutation_damage_runtime_dependencies
    from ..rules.paid_entrant_artifact_copy import paid_entrant_artifact_copy_program_dependencies
    from ..rules.token_creation_capability_shapes import post_entry_copy_grant_runtime_dependencies
    from ..semantic_runtime.target_requirements import flagbearer_requirement_dependencies
    from ..rules.prevention_component_shapes import other_creature_counter_prevention_runtime_dependencies

    for resolve, label in (
        (other_creature_counter_prevention_runtime_dependencies, "other_creature_prevention_counters"),
        (hideaway_selection_program_dependencies, "hideaway_selection"),
        (hideaway_play_program_dependencies, "hideaway_play"),
        (die_library_depth_runtime_dependencies, "die_library_depth"),
        (combat_prevention_draw_runtime_dependencies, "combat_prevention_draw"),
        (source_counter_kind_draw_runtime_dependencies, "source_counter_kind_draw"),
        (departure_x_program_dependencies, "departure_x_reflexive"),
        (name_sticker_program_dependencies, "source_entry_name_sticker"),
        (budgeted_cast_dependencies, "budgeted_hand_graveyard_cast"),
        (source_mutation_damage_runtime_dependencies, "source_mutation_damage"),
        (post_entry_copy_grant_runtime_dependencies, "post_entry_copy_grant"),
        (paid_entrant_artifact_copy_program_dependencies, "paid_entrant_artifact_copy"),
        (temporary_combat_draw_unblockable_runtime_dependencies, "temporary_combat_draw_unblockable"),
        (power_bounded_combat_draw_runtime_dependencies, "power_bounded_combat_draw"),
        (indestructible_damage_counters_runtime_dependencies, "indestructible_damage_counters"),
        (temporary_combat_firebending_runtime_dependencies, "temporary_combat_firebending"),
        (untap_tap_damage_program_dependencies, "untap_tap_damage_grant"),
        (flagbearer_requirement_dependencies, "flagbearer_requirement"),
        (battlefield_grant_runtime_dependencies, "battlefield_activation_grants"),
        (end_combat_counterpart_runtime_dependencies, "end_combat_counterpart"),
        (graveyard_aura_entry_runtime_dependencies, "graveyard_aura_entry"),
        (impending_program_dependencies, "impending"),
        (noncombat_prevention_life_runtime_dependencies, "static_noncombat_prevention_life"),
        (half_damage_prevention_runtime_dependencies, "half_damage_prevention"),
        (controller_damage_result_life_floor_runtime_dependencies, "controller_damage_result_life_floor"),
        (turn_match_outcome_runtime_dependencies, "turn_match_outcome_protection"),
        (first_exile_cascade_runtime_dependencies, "first_exile_cascade"),
        (first_treasure_cascade_runtime_dependencies, "first_treasure_cascade"),
        (controller_spell_split_second_dependencies, "controller_spell_split_second"),
        (all_player_turn_rule_runtime_dependencies, "all_player_turn_rules"),
        (creature_cohort_addendum_program_dependencies, "main_phase_creature_cohort"),
        (controller_turn_life_loss_modifier_runtime_dependencies, "controller_turn_life_loss_modifier"),
        (source_relative_damage_runtime_dependencies, "source_relative_damage"),
        (finite_damage_redirection_runtime_dependencies, "finite_damage_redirection"),
        (redirection_program_dependencies, "controller_damage_redirection"),
        (grantor_redirect_activation_dependencies, "grantor_redirection"),
        (chosen_damage_redirection_runtime_dependencies, "chosen_damage_redirection"),
        (random_hand_look_runtime_dependencies, "random_hand_look"),
        (announced_unblockable_power2_runtime_dependencies, "announced_unblockable_power2"),
        (damage_and_draw_x_runtime_dependencies, "damage_and_draw_x"),
        (turn_graveyard_loss_runtime_dependencies, "turn_graveyard_loss"),
        (goad_draw_add_red_runtime_dependencies, "goad_draw_add_red"),
        (roll_d4_treasures_pass_right_runtime_dependencies, "roll_d4_treasures_pass_right"),
        (target_become_prepared_runtime_dependencies, "target_become_prepared"),
        (multi_zone_artifact_copy_runtime_dependencies, "multi_zone_artifact_copy"),
        (ghost_vacuum_runtime_dependencies, "ghost_vacuum"),
        (mass_sac_reanimate_prior_runtime_dependencies, "mass_sac_reanimate_prior"),
        (graveyard_adventure_runtime_dependencies, "graveyard_adventure"),
        (combat_damaged_controller_destruction_runtime_dependencies, "combat_damaged_controller_destruction"),
        (die_draw_hand_size_runtime_dependencies, "single_d20_draw_hand_size"),
        (die_token_count_runtime_dependencies, "die_token_count"),
        (die_graveyard_reanimation_runtime_dependencies, "die_graveyard_reanimation"),
        (die_counter_result_runtime_dependencies, "die_counter_result"),
        (targeted_attack_die_copy_dependencies, "targeted_attack_die_copy"),
        (random_opponent_damage_runtime_dependencies, "random_opponent_damage"),
        (random_activation_target_runtime_dependencies, "random_activation_target"),
        (current_blocker_bonus_runtime_dependencies, "source_current_blocker_count"),
        (defending_land_power_pump_runtime_dependencies, "defending_land_power_pump"),
        (source_power_self_counter_dependencies, "source_power_self_counters"),
        (characteristic_life_exchange_program_dependencies, "characteristic_life_exchange"),
        (player_life_exchange_runtime_dependencies, "player_life_exchange"),
    ):
        try:
            required.update(resolve(program))
        except (TypeError, ValueError) as exc:
            blockers.add(f"runtime_{label}:invalid:{exc}")


_deck_requirement_cache: ContextVar[
    dict[str, tuple[frozenset[str], frozenset[str]]] | None
] = ContextVar("deck_requirement_cache", default=None)


@contextmanager
def deck_requirement_snapshot():
    """Reuse exact program requirements within one capability-pinned deck review."""
    token = _deck_requirement_cache.set({})
    try:
        yield
    finally:
        _deck_requirement_cache.reset(token)


def program_dynamic_runtime_requirements(program):
    cache = _deck_requirement_cache.get()
    if cache is None:
        return _collect_dynamic_runtime_requirements(program)
    from ..semantics import SemanticProgram

    if type(program) is not SemanticProgram:
        return _collect_dynamic_runtime_requirements(program)
    # SemanticProgram is mutable. Key the complete current content so even
    # a changed nested result cannot use the earlier requirements.
    try:
        key = stable_json(program.to_dict())
    except (TypeError, ValueError):
        return _collect_dynamic_runtime_requirements(program)
    cached = cache.get(key)
    if cached is not None:
        required, blockers = cached
        return set(required), set(blockers)
    required, blockers = _collect_dynamic_runtime_requirements(program)
    if len(cache) < 512:
        cache[key] = frozenset(required), frozenset(blockers)
    return required, blockers


def _paid_effect_runtime_requirements(program, required, blockers):
    from ..rules.linked_loyalty_emblem import linked_loyalty_emblem_program_dependencies

    try:
        required.update(linked_loyalty_emblem_program_dependencies(program))
    except (ValueError, TypeError, KeyError) as exc:
        blockers.add(f"runtime_linked_loyalty_emblem:invalid:{exc}")
    from ..rules.commander_entry_counter_riders import program_dependencies

    try:required.update(program_dependencies(program))
    except (KeyError,TypeError,ValueError) as exc:blockers.add(f"runtime_commander_entry_counter_riders:invalid:{exc}")
    try:
        required.update(paid_mana_resolution_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_paid_mana_resolution:invalid:{exc}')
    try:
        required.update(paid_color_entry_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_paid_color_entry:invalid:{exc}')
    try:
        required.update(reconfigure_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_reconfigure:invalid:{exc}')


@decoded_effect_shapes()
def _collect_dynamic_runtime_requirements(program):
    from ..rules.target_land_type import target_land_type_runtime_dependencies
    from ..rules.graveyard_recycling import graveyard_recycling_runtime_dependencies
    from ..preparation import preparation_runtime_dependencies
    from ..rules.fuse_shapes import fuse_runtime_requirements
    try:
        fused=fuse_runtime_requirements(program)
        if fused is not None and 'fused_spell_resolution' in program.coverage:return fused
    except (TypeError,ValueError) as exc:return {'casting.method.fuse'},{f'runtime_fuse:invalid:{exc}'}
    required,blockers=_event_query_runtime_requirements(program)
    collect_additional_zone_runtime_requirements(program, required, blockers)
    from ..rules.variable_private_draw import hand_program_dependencies

    try:
        required.update(hand_program_dependencies(program))
    except (KeyError, TypeError, ValueError) as exc:
        blockers.add(f"runtime_hand_draw:invalid:{exc}")
    from ..rules.cast_hand_refill import program_dependencies as cast_hand_refill_dependencies
    from ..rules.matching_discard_counter import program_dependencies as matching_discard_counter_dependencies

    from ..rules.controller_end_step_hand_refill import program_dependencies as end_step_refill_dependencies
    from ..rules.controller_step_hand_refill import UPKEEP_HAND_REFILL
    from ..rules.resolved_land_name import program_dependencies as resolving_land_name_dependencies

    for check in (cast_hand_refill_dependencies, matching_discard_counter_dependencies, end_step_refill_dependencies,
                  UPKEEP_HAND_REFILL.program_dependencies, resolving_land_name_dependencies):
        try:
            required.update(check(program))
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"runtime_cast_hand_refill_or_matching_discard:invalid:{exc}")
    _battlefield_runtime_requirements(program, required, blockers)
    from ..rules.colored_hand_reveals import colored_hand_reveal_program_dependencies
    try:required.update(colored_hand_reveal_program_dependencies(program))
    except (ValueError,TypeError,KeyError) as exc:blockers.add(f'runtime_colored_hand_reveal:invalid:{exc}')
    _player_quantity_runtime_requirements(program,required,blockers)
    try:required.update(target_land_type_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_target_land_type:invalid:{exc}')
    try:required.update(graveyard_recycling_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_graveyard_recycling:invalid:{exc}')
    try:
        required.update(preparation_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_source_preparation:invalid:{exc}")
    required.update(_intrinsic_spell_face_dependencies(program.coverage))
    value_requirements, value_blockers = _value_runtime_requirements(program)
    required.update(value_requirements)
    blockers.update(value_blockers)
    try:required.update(city_activation_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_city_activation:invalid:{exc}')
    try:required.update(paid_graveyard_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_paid_graveyard:invalid:{exc}')
    if fused is not None:
        required.update(fused[0]);blockers.update(fused[1])
    try:required.update(nonmana_equip_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_nonmana_equip:invalid:{exc}')
    try:required.update(token_prowess_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_token_prowess:invalid:{exc}')
    try:required.update(compiled_emblem_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_emblem_program:invalid:{exc}')
    try:required.update(nonmana_buyback_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_nonmana_buyback:invalid:{exc}')
    _declaration_rule_runtime_requirements(program, required, blockers)
    from .independent_seat_runtime_requirements import independent_seat_runtime_requirements
    independent_seat_runtime_requirements(program, required, blockers)
    from ..rules.occurrence_object_results import collect_occurrence_runtime_requirements

    collect_occurrence_runtime_requirements(program, required, blockers)
    try:required.update(keyword_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_attached_keyword:invalid:{exc}')
    _temporary_player_rule_requirements(program, required, blockers)
    _action_permission_runtime_requirements(program, required, blockers)
    try:required.update(random_graveyard_return_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_random_graveyard_return:invalid:{exc}')
    _zone_move_runtime_requirements(program, required, blockers)
    try:required.update(closed_effect_program_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_closed_effect_program:invalid:{exc}')
    try:required.update(activation_restriction_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_boast:invalid:{exc}')
    try:
        required.update(attached_protection_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_attached_protection:invalid:{exc}')
    try:
        required.update(provoke_program_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_provoke:invalid:{exc}')
    return _cost_and_resolution_runtime_requirements(program, required, blockers)


def _cost_and_resolution_runtime_requirements(program, required, blockers):
    from ..rules.announced_artifact_copy import paid_graveyard_copy_program_dependencies
    from ..semantic_runtime.emerge import emerge_program_spec

    # An Emerge handler has a common envelope but its sacrifice quality
    # determines the minimum dependencies, even for stored programs.
    try:
        emerge = emerge_program_spec(program)
        if emerge is not None:
            required.update(emerge.capabilities)
    except (KeyError, TypeError, ValueError) as exc:
        blockers.add(f"runtime_emerge:invalid:{exc}")

    try:
        required.update(paid_graveyard_copy_program_dependencies(program))
    except (ValueError, TypeError, KeyError) as exc:
        blockers.add(str(exc))
    _paid_effect_runtime_requirements(program, required, blockers)
    cost_required, cost_blockers = _cost_metric_runtime_requirements(program)
    required.update(cost_required)
    blockers.update(cost_blockers)
    try:
        required.update(source_fixed_protection_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_source_fixed_protection:invalid:{exc}')
    try:
        required.update(source_protection_choice_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_source_protection_choice:invalid:{exc}')
    from ..rules.temporary_target_interaction_shapes import (
        chosen_card_type_protection_runtime_dependencies, chosen_color_target_grants_runtime_dependencies,
        land_count_sign_runtime_dependencies,
    )

    try:
        required.update(land_count_sign_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_land_count_sign:invalid:{exc}")

    try:
        required.update(chosen_color_target_grants_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_chosen_color_target_grants:invalid:{exc}")
    try:
        required.update(chosen_card_type_protection_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_chosen_card_type_protection:invalid:{exc}")
    try:
        required.update(source_keyword_choice_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_source_keyword_choice:invalid:{exc}')
    try:
        required.update(activation_mana_option_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_activation_mana_options:invalid:{exc}')
    try:
        required.update(any_source_counter_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_any_source_counter_cost:invalid:{exc}')
    try:
        required.update(selected_counter_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_selected_counter_cost:invalid:{exc}')
    try:
        required.update(characteristic_set_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_target_characteristics:invalid:{exc}')
    try:
        required.update(mana_color_amount_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_spent_mana_color_amount:invalid:{exc}')
    try:
        required.update(multikicker_amount_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_multikicker_amount:invalid:{exc}')
    try:
        required.update(self_target_reduction_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_self_target_reduction:invalid:{exc}')
    reference_required, reference_blockers = _dynamic_reference_runtime_requirements(program)
    required.update(reference_required)
    blockers.update(reference_blockers)
    try:
        required.update(dynamic_additional_cast_cost_dependencies(program.cost_schema))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_cast_cost:invalid:{exc}')
    from ..rules.opponent_caster_discard_payment import caster_discard_payment_program_dependencies

    try:
        required.update(caster_discard_payment_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_caster_discard_payment:invalid:{exc}")
    try:
        required.update(bound_resolution_condition_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_same_target_replacement:invalid:{exc}')
    try:
        required.update(temporary_keyword_removal_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_temporary_keyword_removal:invalid:{exc}')
    try:
        required.update(increment_runtime_dependencies(program))
        required.update(paid_cast_power_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_increment:invalid:{exc}')
    return required,blockers
