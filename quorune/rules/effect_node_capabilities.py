"""Canonical dispatch to independently owned typed effect capability shapes."""

from __future__ import annotations

from typing import Any,Mapping,Sequence
from .library_result_capability_shapes import library_result_node_capabilities
from ..attachment_references import AttachmentReferenceError, attachment_information_capabilities
from ..preparation_model import preparation_result_node_capabilities
from ..emblem_program_model import compiled_emblem_node_capabilities
from .untargeted_untap_shapes import fixed_land_untap_choice_capabilities
from .control_capability_shapes import resolution_control_node_capabilities
from .graveyard_recycling import source_graveyard_recycling_node_capabilities
from .city_blessing_shapes import ascend_spell_node_capabilities
from .public_event_counter_set_shapes import public_event_counter_set_node_capabilities
from ..extra_combat_model import extra_combat_node_capabilities
from .entry_and_death_characteristics import creature_entry_pump_node_capabilities
from .announced_token_sweep import token_sweep_node_capabilities
from .controlled_combat_tokens import controlled_combat_token_node_capabilities
from .extra_turn_shapes import (
    fixed_end_turn_node_capabilities, fixed_extra_turn_node_capabilities, fixed_next_turn_control_node_capabilities,
)
from .scheduled_turn_skip_shapes import scheduled_turn_skip_node_capabilities
from .combat_removal_shapes import combat_removal_node_capabilities
from .whole_hand_discard_shapes import unchosen_hand_discard_node_capabilities
from .connive_capability_shapes import fixed_connive_node_capabilities
from .recruit import recruit_node_capabilities
from .endure_shapes import fixed_endure_node_capabilities
from .earthbend_shapes import earthbend_node_capabilities
from .suspect_shapes import suspect_node_capabilities
from .blight_shapes import fixed_blight_node_capabilities
from .opponent_blight import fixed_opponent_blight_node_capabilities
from .goad_capability_shapes import fixed_goad_node_capabilities
from .exploit_capability_shapes import exploit_instruction_node_capabilities
from .source_keyword_choice_shapes import source_keyword_choice_capabilities
from .source_protection_choice_shapes import source_protection_choice_capabilities
from .source_fixed_protection_shapes import source_fixed_protection_capabilities
from .attachment_action_capability_shapes import fixed_attachment_action_node_capabilities
from .counter_capability_shapes import fixed_counter_placement_group_node_capabilities
from .creature_power_damage_capability_shapes import fixed_creature_power_damage_node_capabilities
from .main_phase_creature_cohort import creature_cohort_addendum_node_capabilities
from .prepared_creature_power_damage_shapes import prepared_creature_power_damage_capabilities
from .delayed_draw_capability_shapes import delayed_draw_node_capabilities
from ..delayed_object_model import delayed_object_node_capabilities
from .delayed_counter_shapes import delayed_counter_node_capabilities
from .graveyard_card_targets import targeted_graveyard_return_node_capabilities
from .graveyard_return_choices import graveyard_return_choice_node_capabilities
from .targeted_graveyard_exile import targeted_graveyard_exile_node_capabilities
from .public_zone_move_capability_shapes import (
    fixed_owner_zone_move_node_capabilities, fixed_public_zone_move_set_node_capabilities,
    public_graveyard_card_exile_node_capabilities, triggered_source_exile_node_capabilities,
)
from .prevention_component_shapes import fixed_prevention_component_capabilities
from .reanimation_capability_shapes import fixed_target_reanimation_node_capabilities
from .counter_removal_capabilities import all_counter_removal_node_capabilities, fixed_counter_removal_node_capabilities
from .affected_player_sacrifice_capability_shapes import fixed_affected_player_sacrifice_node_capabilities
from .permanent_protection_life import protection_then_life_capabilities
from .affected_player_discard_capability_shapes import fixed_affected_player_discard_node_capabilities, fixed_controller_discard_node_capabilities, fixed_context_player_discard_node_capabilities
from .affected_player_discard_capability_shapes import fixed_affected_player_hand_exile_node_capabilities
from .alternative_discard_shapes import alternative_discard_node_capabilities
from .entry_permanent_results import entry_permanent_result_capabilities
from .entry_return_capability_shapes import fixed_entry_return_node_capabilities
from .commander_return_choice import commander_battlefield_entry_capabilities
from .node_capability_shapes import fixed_counter_placement_batch_node_capabilities, fixed_counter_placement_node_capabilities, fixed_counter_placement_set_node_capabilities, fixed_counter_placement_target_set_node_capabilities, fixed_target_effect_sequence_node_capabilities, fixed_source_effect_sequence_node_capabilities, fixed_source_characteristics_node_capabilities, fixed_target_characteristics_node_capabilities, temporary_declaration_restriction_node_capabilities, fixed_player_counter_placement_node_capabilities, fixed_damage_node_capabilities, mass_destruction_node_capabilities, fixed_draw_node_capabilities, fixed_scry_node_capabilities, single_explore_node_capabilities, single_proliferate_node_capabilities, self_regeneration_node_capabilities, fixed_self_counter_keyword_action_node_capabilities, fixed_bolster_node_capabilities, fixed_amass_node_capabilities, targeted_counter_node_capabilities, targeted_destruction_node_capabilities, targeted_exile_node_capabilities, targeted_return_to_hand_node_capabilities, targeted_tap_state_node_capabilities
from .token_creation_capability_shapes import fixed_token_creation_node_capabilities
from .event_player_result_shapes import fixed_mill_node_capabilities, fixed_event_player_result_node_capabilities
from .event_player_choice_shapes import event_player_choice_node_capabilities
from .tap_state_event_capability_shapes import tap_state_event_player_node_capabilities
from .scheduled_player_shapes import scheduled_player_node_capabilities
from .impulse_access_capability_shapes import fixed_impulse_access_node_capabilities
from .monarch_capability_shapes import fixed_monarch_node_capabilities
from ..initiative_model import dungeon_choice_node_capabilities
from .ring_capability_shapes import ring_temptation_node_capabilities
from .champion_capability_shapes import champion_node_capabilities
from .fixed_rule_action_coverage import transform_rule_action_capabilities
from .class_level_capability_shapes import class_level_node_capabilities
from .temporary_target_interaction_shapes import temporary_target_interaction_node_capabilities
from .surveil_capability_shapes import fixed_surveil_node_capabilities
from .self_return_capability_shapes import fixed_self_return_node_capabilities
from .graveyard_self_return import graveyard_self_return_node_capabilities
from .target_player_sequences import target_player_sequence_node_capabilities
from .fixed_resolution_characteristic_shapes import fixed_resolution_characteristic_set_node_capabilities
from .optional_counter_capability_shapes import optional_fixed_counter_event_trigger_node_capabilities
from .graft_capability_shapes import graft_node_capabilities
from .soulbond_capability_shapes import soulbond_node_capabilities
from .enlist_shapes import enlist_reflexive_capabilities
from .fixed_resolution_mana_shapes import fixed_resolution_mana_capabilities
from .created_token_counter_shapes import created_token_counter_node_capabilities
from .incubate_capability_shapes import incubate_node_capabilities
from .discover_capability_shapes import discover_node_capabilities
from .detain import detain_node_capabilities, direct_action_prohibition_node_capabilities
from .fixed_controller_effect_shapes import fixed_counter_controller_effect_sequence_node_capabilities, fixed_controller_effect_sequence_node_capabilities, fixed_life_node_capabilities
from .artifact_search_exchange import artifact_search_exchange_node_capabilities
from .fixed_effect_clause_shapes import fixed_effect_clause_sequence_node_capabilities, fixed_optional_mana_payment_node_capabilities, fixed_optional_effect_node_capabilities
from .fixed_homogeneous_target_set_capability_shapes import fixed_homogeneous_target_set_node_capabilities, announced_target_set_node_capabilities
from .closed_effect_program_shapes import closed_effect_program_node_capabilities
from .linked_exile_return_shapes import linked_ability_exile_node_capabilities
from .next_spell_payment import temporary_player_rule_node_capabilities
from .token_mill_repeat import token_mill_repeat_node_capabilities
from .library_bottom_results import library_bottom_result_node_capabilities
from .temporary_self_copy import temporary_creature_copy_set_node_capabilities, temporary_self_copy_node_capabilities
from .temporary_copy_subject import temporary_copy_subject_node_capabilities
from .linked_exile_copy import linked_exile_copy_node_capabilities
from .announced_artifact_copy import announced_artifact_copy_node_capabilities
from .announced_graveyard_copy import announced_graveyard_copy_node_capabilities
from .graveyard_exile_copy import graveyard_exile_copy_node_capabilities
from .land_self_copy import land_self_copy_node_capabilities
from .persistent_public_copy import controlled_artifact_copy_node_capabilities, persistent_public_copy_node_capabilities
from .temporary_occurrence_copy import temporary_occurrence_copy_node_capabilities


from .source_counter_mill_choice import source_counter_mill_node_capabilities
from .dragon_attack_hand_entry import node_capabilities as dragon_attack_hand_entry_capabilities
from .optional_hand_plot import node_capabilities as optional_hand_plot_capabilities
from .optional_saga_death_returns import node_capabilities as optional_saga_return_capabilities
from .pirate_damage_control import node_capabilities as pirate_damage_control_capabilities
from .player_turn_life_repeat import node_capabilities as player_turn_life_capabilities
from .saga_treasure_sacrifice import node_capabilities as saga_treasure_sacrifice_capabilities
from .shrine_reveal_entry import node_capabilities as shrine_reveal_entry_capabilities
from .dack_fayden_helping_hand import node_capabilities as dack_fayden_helping_hand_capabilities
from .aurora_awakener_vivid import node_capabilities as aurora_awakener_vivid_capabilities

from .recipient_counter_damage import recipient_counter_damage_node_capabilities

from .controller_graveyard_mana_targets import controller_graveyard_mana_node_capabilities

from .paid_discard_damage import paid_nonland_damage_node_capabilities

from .apnap_type_return import type_return_node_capabilities

from .prior_qualified_cast_copy import prior_cast_copy_node_capabilities

from .magecraft_rummage_ordinal import magecraft_ordinal_node_capabilities
from .contract_aura_token import node_capabilities as contract_aura_node_capabilities
from .player_graveyard_selected_shuffle import node_capabilities as player_graveyard_shuffle_capabilities

_TURN_SCHEDULE_NODE_RESOLVERS = (
    dragon_attack_hand_entry_capabilities,
    optional_hand_plot_capabilities,
    optional_saga_return_capabilities,
    saga_treasure_sacrifice_capabilities,
    shrine_reveal_entry_capabilities,
    dack_fayden_helping_hand_capabilities,
    aurora_awakener_vivid_capabilities,
    player_turn_life_capabilities,
    pirate_damage_control_capabilities,
    source_counter_mill_node_capabilities,
    recipient_counter_damage_node_capabilities,
    controller_graveyard_mana_node_capabilities,
    paid_nonland_damage_node_capabilities,
    type_return_node_capabilities,
    prior_cast_copy_node_capabilities,
    magecraft_ordinal_node_capabilities,
    contract_aura_node_capabilities,
    player_graveyard_shuffle_capabilities,
    fixed_end_turn_node_capabilities,
    fixed_extra_turn_node_capabilities,
    fixed_next_turn_control_node_capabilities,
    extra_combat_node_capabilities,
    token_sweep_node_capabilities,
    controlled_combat_token_node_capabilities,
    scheduled_turn_skip_node_capabilities,
)


_TEMPORARY_CHARACTERISTIC_RESOLVERS = (
    fixed_target_characteristics_node_capabilities,
    creature_entry_pump_node_capabilities,
    temporary_target_interaction_node_capabilities,
    fixed_source_characteristics_node_capabilities,
    source_keyword_choice_capabilities,
    source_protection_choice_capabilities,
    source_fixed_protection_capabilities,
    temporary_declaration_restriction_node_capabilities,
    temporary_self_copy_node_capabilities,
    linked_exile_copy_node_capabilities,
    announced_artifact_copy_node_capabilities,
    announced_graveyard_copy_node_capabilities,
    graveyard_exile_copy_node_capabilities,
    land_self_copy_node_capabilities,
    persistent_public_copy_node_capabilities,
    controlled_artifact_copy_node_capabilities,
    temporary_creature_copy_set_node_capabilities,
    temporary_copy_subject_node_capabilities,
    temporary_occurrence_copy_node_capabilities,
)


_LAZY_LOADED = False
_devour_entry_result_node_capabilities: Any = None
_end_step_refill_capabilities: Any = None
_UPKEEP_HAND_REFILL_CAPABILITIES: Any = None
_target_spell_counter_protection_node_capabilities: Any = None
_entry_tap_proliferate_capabilities: Any = None
_resolving_land_name_capabilities: Any = None
_colored_hand_reveal_node_capabilities: Any = None
_reanimation_entry_counter_node_capabilities: Any = None
_reveal_top_node_capabilities: Any = None
_actual_life_transfer_capabilities: Any = None
_per_player_target_node_capabilities: Any = None
_block_counterpart_zone_capabilities: Any = None
_temporary_library_search_node_capabilities: Any = None
_occurrence_object_node_capabilities: Any = None
_flying_entry_haste_node_capabilities: Any = None
_vehicle_animation_node_capabilities: Any = None
_attack_event_characteristic_capabilities: Any = None
_random_graveyard_return_node_capabilities: Any = None
_event_outcome_node_capabilities: Any = None
_STACK_TARGET_EFFECT_RESOLVERS: tuple[Any, ...] = ()

_combat_departure_capabilities: Any = None
_LAZY_POST_RESOLVERS: tuple[Any, ...] = ()
_LAZY_TAIL_RESOLVERS: tuple[Any, ...] = ()
_REFILL_DEPENDENCIES: Any = None
_REFILL_EFFECT: Any = None
_REFILL_FIELD: Any = None
_finality_counter_dependencies: Any = None


def _load_lazy_resolvers() -> None:
    """Import lazily-bound effect resolvers once, avoiding per-call import overhead."""
    global _LAZY_LOADED
    global _devour_entry_result_node_capabilities
    global _end_step_refill_capabilities
    global _UPKEEP_HAND_REFILL_CAPABILITIES
    global _target_spell_counter_protection_node_capabilities
    global _entry_tap_proliferate_capabilities
    global _resolving_land_name_capabilities
    global _colored_hand_reveal_node_capabilities
    global _reanimation_entry_counter_node_capabilities
    global _reveal_top_node_capabilities
    global _actual_life_transfer_capabilities
    global _per_player_target_node_capabilities
    global _block_counterpart_zone_capabilities
    global _temporary_library_search_node_capabilities
    global _occurrence_object_node_capabilities
    global _flying_entry_haste_node_capabilities
    global _vehicle_animation_node_capabilities
    global _attack_event_characteristic_capabilities
    global _random_graveyard_return_node_capabilities
    global _event_outcome_node_capabilities
    global _STACK_TARGET_EFFECT_RESOLVERS
    global _combat_departure_capabilities
    global _LAZY_POST_RESOLVERS
    global _LAZY_TAIL_RESOLVERS
    global _REFILL_DEPENDENCIES
    global _REFILL_EFFECT
    global _REFILL_FIELD
    global _finality_counter_dependencies

    if _LAZY_LOADED:
        return

    from .reanimation_entry_counters import reanimation_entry_counter_node_capabilities
    from ..zone_devour import devour_entry_result_node_capabilities
    from .revealed_library_top import reveal_top_node_capabilities
    from .actual_life_transfer import actual_life_transfer_capabilities
    from .per_player_target_sets import per_player_target_node_capabilities
    from .event_outcome_shapes import event_outcome_node_capabilities
    from .colored_hand_reveals import colored_hand_reveal_node_capabilities
    from .stack_target_change_shapes import STACK_TARGET_EFFECT_RESOLVERS
    from .library_search_rule_shapes import temporary_library_search_node_capabilities
    from .random_graveyard_returns import random_graveyard_return_node_capabilities
    from .occurrence_object_results import occurrence_object_node_capabilities, block_counterpart_zone_capabilities
    from .qualified_entry_effects import flying_entry_haste_node_capabilities
    from .attack_event_results import attack_event_characteristic_capabilities
    from .crew_capability_shapes import vehicle_animation_node_capabilities
    from .controller_end_step_hand_refill import node_capabilities as end_step_refill_capabilities
    from .controller_step_hand_refill import UPKEEP_HAND_REFILL
    from .target_spell_counter_protection import target_spell_counter_protection_node_capabilities
    from .optional_entry_tap_proliferate import entry_tap_proliferate_capabilities
    from .resolved_land_name import node_capabilities as resolving_land_name_capabilities

    from .reanimation_counter_allocation import node_capabilities as counter_allocation_capabilities
    from .combat_departure import node_capabilities as combat_departure_capabilities
    from .creature_control_draw_wipe import node_capabilities as creature_draw_wipe_capabilities
    from .attack_token_count_damage import node_capabilities as attack_token_damage_capabilities
    from .upkeep_other_subtype import node_capabilities as upkeep_subtype_capabilities
    from .target_artifact_animation import node_capabilities as artifact_animation_capabilities
    from .vehicle_dwarf_equipment import node_capabilities as vehicle_dwarf_equipment_capabilities
    from .paid_vehicle_equipment_search import node_capabilities as paid_equipment_search_capabilities
    from .replacing_linked_exile import node_capabilities as replacing_linked_exile_capabilities
    from .linked_power_toughness_exile import node_capabilities as linked_characteristic_exile_capabilities
    from ..cast_event_amounts import cast_locked_node_dependencies
    from .relative_exile_protection import relative_exile_protection_node_capabilities
    from .controller_color_damage_protection import controller_color_damage_protection_node_capabilities
    from .first_main_charge_removal_mana import first_main_charge_mana_node_capabilities

    from .cast_hand_refill import DEPENDENCIES as REFILL_DEPENDENCIES, EFFECT as REFILL_EFFECT, FIELD as REFILL_FIELD
    from .departing_x_reflexive import node_capabilities as departure_x_node_capabilities
    from .turned_face_up_pump import turned_face_up_pump_node_capabilities
    from .paired_kicker_entry_life import paired_kicker_entry_life_node_capabilities
    from .query_temporary_keywords import query_temporary_keyword_node_capabilities
    from .query_counter_placement import query_counter_placement_node_capabilities
    from .conditional_destroy import conditional_destroy_node_capabilities
    from .name_stickers import node_capabilities as name_sticker_node_capabilities
    from ..resolving_cast_budget_model import node_capabilities as budgeted_cast_node_capabilities
    from ..semantic_runtime.random_hand_look import random_hand_look_node_capabilities
    from ..semantic_runtime.announced_unblockable_power import announced_unblockable_power2_node_capabilities
    from ..semantic_runtime.damage_and_controller_draw_x import damage_and_draw_x_node_capabilities
    from ..semantic_runtime.turn_graveyard_loss import turn_graveyard_loss_node_capabilities
    from ..semantic_runtime.goad_draw_mana import goad_draw_add_red_node_capabilities
    from ..semantic_runtime.roll_d4_treasure_pass_right import roll_d4_treasures_pass_right_node_capabilities
    from ..semantic_runtime.target_become_prepared import target_become_prepared_node_capabilities
    from ..semantic_runtime.multi_zone_artifact_copy import multi_zone_artifact_copy_node_capabilities
    from ..semantic_runtime.ghost_vacuum import ghost_vacuum_node_capabilities
    from ..semantic_runtime.mass_sacrifice_reanimate_prior import mass_sac_reanimate_prior_node_capabilities
    from ..semantic_runtime.graveyard_adventure import graveyard_adventure_node_capabilities
    from .finality_counters import finality_counter_dependencies

    _devour_entry_result_node_capabilities = devour_entry_result_node_capabilities
    _end_step_refill_capabilities = end_step_refill_capabilities
    _UPKEEP_HAND_REFILL_CAPABILITIES = UPKEEP_HAND_REFILL.node_capabilities
    _target_spell_counter_protection_node_capabilities = target_spell_counter_protection_node_capabilities
    _entry_tap_proliferate_capabilities = entry_tap_proliferate_capabilities
    _resolving_land_name_capabilities = resolving_land_name_capabilities
    _colored_hand_reveal_node_capabilities = colored_hand_reveal_node_capabilities
    _reanimation_entry_counter_node_capabilities = reanimation_entry_counter_node_capabilities
    _reveal_top_node_capabilities = reveal_top_node_capabilities
    _actual_life_transfer_capabilities = actual_life_transfer_capabilities
    _per_player_target_node_capabilities = per_player_target_node_capabilities
    _block_counterpart_zone_capabilities = block_counterpart_zone_capabilities
    _temporary_library_search_node_capabilities = temporary_library_search_node_capabilities
    _occurrence_object_node_capabilities = occurrence_object_node_capabilities
    _flying_entry_haste_node_capabilities = flying_entry_haste_node_capabilities
    _vehicle_animation_node_capabilities = vehicle_animation_node_capabilities
    _attack_event_characteristic_capabilities = attack_event_characteristic_capabilities
    _random_graveyard_return_node_capabilities = random_graveyard_return_node_capabilities
    _event_outcome_node_capabilities = event_outcome_node_capabilities
    _STACK_TARGET_EFFECT_RESOLVERS = tuple(STACK_TARGET_EFFECT_RESOLVERS)

    _combat_departure_capabilities = combat_departure_capabilities
    _LAZY_POST_RESOLVERS = (
        counter_allocation_capabilities,
        creature_draw_wipe_capabilities,
        attack_token_damage_capabilities,
        upkeep_subtype_capabilities,
        artifact_animation_capabilities,
        vehicle_dwarf_equipment_capabilities,
        paid_equipment_search_capabilities,
        replacing_linked_exile_capabilities,
        linked_characteristic_exile_capabilities,
        cast_locked_node_dependencies,
        relative_exile_protection_node_capabilities,
        controller_color_damage_protection_node_capabilities,
        first_main_charge_mana_node_capabilities,
    )
    _REFILL_DEPENDENCIES = REFILL_DEPENDENCIES
    _REFILL_EFFECT = REFILL_EFFECT
    _REFILL_FIELD = REFILL_FIELD
    _LAZY_TAIL_RESOLVERS = (
        departure_x_node_capabilities,
        turned_face_up_pump_node_capabilities,
        paired_kicker_entry_life_node_capabilities,
        query_temporary_keyword_node_capabilities,
        query_counter_placement_node_capabilities,
        conditional_destroy_node_capabilities,
        name_sticker_node_capabilities,
        budgeted_cast_node_capabilities,
        random_hand_look_node_capabilities,
        announced_unblockable_power2_node_capabilities,
        damage_and_draw_x_node_capabilities,
        turn_graveyard_loss_node_capabilities,
        goad_draw_add_red_node_capabilities,
        roll_d4_treasures_pass_right_node_capabilities,
        target_become_prepared_node_capabilities,
        multi_zone_artifact_copy_node_capabilities,
        ghost_vacuum_node_capabilities,
        mass_sac_reanimate_prior_node_capabilities,
        graveyard_adventure_node_capabilities,
    )
    _finality_counter_dependencies = finality_counter_dependencies
    _LAZY_LOADED = True


def _effect_node_resolvers():
    """Return the effect-shape resolvers in their existing dispatch order."""
    if not _LAZY_LOADED:
        _load_lazy_resolvers()

    return (
        _devour_entry_result_node_capabilities,
        _end_step_refill_capabilities,
        _UPKEEP_HAND_REFILL_CAPABILITIES,
        _target_spell_counter_protection_node_capabilities,
        _entry_tap_proliferate_capabilities,
        _resolving_land_name_capabilities,
        _colored_hand_reveal_node_capabilities,
        library_result_node_capabilities,
        _reanimation_entry_counter_node_capabilities,
        _reveal_top_node_capabilities,
        token_mill_repeat_node_capabilities,
        library_bottom_result_node_capabilities,
        _actual_life_transfer_capabilities,
        _per_player_target_node_capabilities,
        _block_counterpart_zone_capabilities,
        compiled_emblem_node_capabilities,
        fixed_land_untap_choice_capabilities,
        fixed_prevention_component_capabilities,
        created_token_counter_node_capabilities,
        incubate_node_capabilities,
        discover_node_capabilities,
        detain_node_capabilities,
        direct_action_prohibition_node_capabilities,
        _temporary_library_search_node_capabilities,
        _occurrence_object_node_capabilities,
        _flying_entry_haste_node_capabilities,
        entry_permanent_result_capabilities,
        _vehicle_animation_node_capabilities,
        _attack_event_characteristic_capabilities,
        temporary_player_rule_node_capabilities,
        _random_graveyard_return_node_capabilities,
        graveyard_return_choice_node_capabilities,
        targeted_graveyard_exile_node_capabilities,
        _event_outcome_node_capabilities,
        *_STACK_TARGET_EFFECT_RESOLVERS,
        *_TURN_SCHEDULE_NODE_RESOLVERS,
        combat_removal_node_capabilities,
        ascend_spell_node_capabilities,
        public_event_counter_set_node_capabilities,
        unchosen_hand_discard_node_capabilities,
        fixed_connive_node_capabilities, fixed_goad_node_capabilities, exploit_instruction_node_capabilities,
        fixed_endure_node_capabilities, recruit_node_capabilities,
        earthbend_node_capabilities,
        suspect_node_capabilities,
        fixed_blight_node_capabilities,
        fixed_opponent_blight_node_capabilities,
        resolution_control_node_capabilities,
        fixed_attachment_action_node_capabilities,
        all_counter_removal_node_capabilities,
        fixed_counter_placement_batch_node_capabilities,
        fixed_counter_placement_group_node_capabilities,
        fixed_counter_placement_node_capabilities,
        fixed_counter_removal_node_capabilities,
        fixed_counter_placement_set_node_capabilities,
        fixed_counter_placement_target_set_node_capabilities,
        fixed_homogeneous_target_set_node_capabilities,
        announced_target_set_node_capabilities,
        fixed_player_counter_placement_node_capabilities,
        optional_fixed_counter_event_trigger_node_capabilities,
        *_TEMPORARY_CHARACTERISTIC_RESOLVERS,
        fixed_target_effect_sequence_node_capabilities,
        fixed_source_effect_sequence_node_capabilities,
        fixed_creature_power_damage_node_capabilities,
        creature_cohort_addendum_node_capabilities,
        prepared_creature_power_damage_capabilities,
        fixed_damage_node_capabilities,
        mass_destruction_node_capabilities,
        delayed_draw_node_capabilities,
        delayed_object_node_capabilities,
        delayed_counter_node_capabilities,
        fixed_draw_node_capabilities,
        alternative_discard_node_capabilities,
        fixed_affected_player_discard_node_capabilities,
        fixed_affected_player_hand_exile_node_capabilities,
        fixed_controller_discard_node_capabilities,
        fixed_context_player_discard_node_capabilities,
        fixed_affected_player_sacrifice_node_capabilities,
        protection_then_life_capabilities,
        fixed_entry_return_node_capabilities,
        commander_battlefield_entry_capabilities,
        fixed_mill_node_capabilities, tap_state_event_player_node_capabilities, scheduled_player_node_capabilities,fixed_event_player_result_node_capabilities,
        event_player_choice_node_capabilities,
        fixed_impulse_access_node_capabilities,
        fixed_monarch_node_capabilities,
        dungeon_choice_node_capabilities,
        ring_temptation_node_capabilities,
        champion_node_capabilities,
        transform_rule_action_capabilities,
        preparation_result_node_capabilities,
        class_level_node_capabilities,
        fixed_life_node_capabilities,
        fixed_controller_effect_sequence_node_capabilities,
        fixed_counter_controller_effect_sequence_node_capabilities,
        fixed_effect_clause_sequence_node_capabilities,
        fixed_optional_mana_payment_node_capabilities,
        artifact_search_exchange_node_capabilities,
        fixed_optional_effect_node_capabilities,
        linked_ability_exile_node_capabilities,
        closed_effect_program_node_capabilities,
        fixed_scry_node_capabilities,
        fixed_surveil_node_capabilities,
        fixed_self_return_node_capabilities,
        graveyard_self_return_node_capabilities,
        triggered_source_exile_node_capabilities,
        target_player_sequence_node_capabilities,
        fixed_resolution_characteristic_set_node_capabilities,
        single_explore_node_capabilities,
        single_proliferate_node_capabilities,
        self_regeneration_node_capabilities,
        fixed_self_counter_keyword_action_node_capabilities,
        graft_node_capabilities,
        soulbond_node_capabilities,
        enlist_reflexive_capabilities,
        fixed_resolution_mana_capabilities,
        fixed_bolster_node_capabilities,
        fixed_amass_node_capabilities,
        targeted_counter_node_capabilities,
        targeted_destruction_node_capabilities,
        targeted_exile_node_capabilities,
        targeted_return_to_hand_node_capabilities,
        targeted_graveyard_return_node_capabilities, fixed_target_reanimation_node_capabilities,
        public_graveyard_card_exile_node_capabilities,
        fixed_owner_zone_move_node_capabilities,
        source_graveyard_recycling_node_capabilities,
        fixed_public_zone_move_set_node_capabilities,
        targeted_tap_state_node_capabilities,
        fixed_token_creation_node_capabilities,
    )


def effect_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanics: set[str],
) -> set[str]:
    if not effects:
        return set()
    if not _LAZY_LOADED:
        _load_lazy_resolvers()

    for effect in effects:
        if "combat_departure_v1" in effect:
            return set(_combat_departure_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics))

    try:
        attached = attachment_information_capabilities(effects)
    except AttachmentReferenceError:
        return set()
    dependencies: set[str] = set(attached) if attached else set()

    # Keep module-level resolver names read live from globals so mock.patch stays active.
    resolvers = (
        _devour_entry_result_node_capabilities,
        _end_step_refill_capabilities,
        _UPKEEP_HAND_REFILL_CAPABILITIES,
        _target_spell_counter_protection_node_capabilities,
        _entry_tap_proliferate_capabilities,
        _resolving_land_name_capabilities,
        _colored_hand_reveal_node_capabilities,
        library_result_node_capabilities,
        _reanimation_entry_counter_node_capabilities,
        _reveal_top_node_capabilities,
        token_mill_repeat_node_capabilities,
        library_bottom_result_node_capabilities,
        _actual_life_transfer_capabilities,
        _per_player_target_node_capabilities,
        _block_counterpart_zone_capabilities,
        compiled_emblem_node_capabilities,
        fixed_land_untap_choice_capabilities,
        fixed_prevention_component_capabilities,
        created_token_counter_node_capabilities,
        incubate_node_capabilities,
        discover_node_capabilities,
        detain_node_capabilities,
        direct_action_prohibition_node_capabilities,
        _temporary_library_search_node_capabilities,
        _occurrence_object_node_capabilities,
        _flying_entry_haste_node_capabilities,
        entry_permanent_result_capabilities,
        _vehicle_animation_node_capabilities,
        _attack_event_characteristic_capabilities,
        temporary_player_rule_node_capabilities,
        _random_graveyard_return_node_capabilities,
        graveyard_return_choice_node_capabilities,
        targeted_graveyard_exile_node_capabilities,
        _event_outcome_node_capabilities,
        *_STACK_TARGET_EFFECT_RESOLVERS,
        *_TURN_SCHEDULE_NODE_RESOLVERS,
        combat_removal_node_capabilities,
        ascend_spell_node_capabilities,
        public_event_counter_set_node_capabilities,
        unchosen_hand_discard_node_capabilities,
        fixed_connive_node_capabilities, fixed_goad_node_capabilities, exploit_instruction_node_capabilities,
        fixed_endure_node_capabilities, recruit_node_capabilities,
        earthbend_node_capabilities,
        suspect_node_capabilities,
        fixed_blight_node_capabilities,
        fixed_opponent_blight_node_capabilities,
        resolution_control_node_capabilities,
        fixed_attachment_action_node_capabilities,
        all_counter_removal_node_capabilities,
        fixed_counter_placement_batch_node_capabilities,
        fixed_counter_placement_group_node_capabilities,
        fixed_counter_placement_node_capabilities,
        fixed_counter_removal_node_capabilities,
        fixed_counter_placement_set_node_capabilities,
        fixed_counter_placement_target_set_node_capabilities,
        fixed_homogeneous_target_set_node_capabilities,
        announced_target_set_node_capabilities,
        fixed_player_counter_placement_node_capabilities,
        optional_fixed_counter_event_trigger_node_capabilities,
        *_TEMPORARY_CHARACTERISTIC_RESOLVERS,
        fixed_target_effect_sequence_node_capabilities,
        fixed_source_effect_sequence_node_capabilities,
        fixed_creature_power_damage_node_capabilities,
        creature_cohort_addendum_node_capabilities,
        prepared_creature_power_damage_capabilities,
        fixed_damage_node_capabilities,
        mass_destruction_node_capabilities,
        delayed_draw_node_capabilities,
        delayed_object_node_capabilities,
        delayed_counter_node_capabilities,
        fixed_draw_node_capabilities,
        alternative_discard_node_capabilities,
        fixed_affected_player_discard_node_capabilities,
        fixed_affected_player_hand_exile_node_capabilities,
        fixed_controller_discard_node_capabilities,
        fixed_context_player_discard_node_capabilities,
        fixed_affected_player_sacrifice_node_capabilities,
        protection_then_life_capabilities,
        fixed_entry_return_node_capabilities,
        commander_battlefield_entry_capabilities,
        fixed_mill_node_capabilities, tap_state_event_player_node_capabilities, scheduled_player_node_capabilities, fixed_event_player_result_node_capabilities,
        event_player_choice_node_capabilities,
        fixed_impulse_access_node_capabilities,
        fixed_monarch_node_capabilities,
        dungeon_choice_node_capabilities,
        ring_temptation_node_capabilities,
        champion_node_capabilities,
        transform_rule_action_capabilities,
        preparation_result_node_capabilities,
        class_level_node_capabilities,
        fixed_life_node_capabilities,
        fixed_controller_effect_sequence_node_capabilities,
        fixed_counter_controller_effect_sequence_node_capabilities,
        fixed_effect_clause_sequence_node_capabilities,
        fixed_optional_mana_payment_node_capabilities,
        artifact_search_exchange_node_capabilities,
        fixed_optional_effect_node_capabilities,
        linked_ability_exile_node_capabilities,
        closed_effect_program_node_capabilities,
        fixed_scry_node_capabilities,
        fixed_surveil_node_capabilities,
        fixed_self_return_node_capabilities,
        graveyard_self_return_node_capabilities,
        triggered_source_exile_node_capabilities,
        target_player_sequence_node_capabilities,
        fixed_resolution_characteristic_set_node_capabilities,
        single_explore_node_capabilities,
        single_proliferate_node_capabilities,
        self_regeneration_node_capabilities,
        fixed_self_counter_keyword_action_node_capabilities,
        graft_node_capabilities,
        soulbond_node_capabilities,
        enlist_reflexive_capabilities,
        fixed_resolution_mana_capabilities,
        fixed_bolster_node_capabilities,
        fixed_amass_node_capabilities,
        targeted_counter_node_capabilities,
        targeted_destruction_node_capabilities,
        targeted_exile_node_capabilities,
        targeted_return_to_hand_node_capabilities,
        targeted_graveyard_return_node_capabilities, fixed_target_reanimation_node_capabilities,
        public_graveyard_card_exile_node_capabilities,
        fixed_owner_zone_move_node_capabilities,
        source_graveyard_recycling_node_capabilities,
        fixed_public_zone_move_set_node_capabilities,
        targeted_tap_state_node_capabilities,
        fixed_token_creation_node_capabilities,
        *_LAZY_POST_RESOLVERS,
    )
    update = dependencies.update
    for resolver in resolvers:
        found = resolver(
            effects=effects,
            target_schema=target_schema,
            mechanic_ids=mechanics,
        )
        if found:
            update(found)
    if (target_schema is None and len(effects) == 1 and type(effects[0].get(_REFILL_FIELD)) is int
            and effects[0] == _REFILL_EFFECT):
        update(_REFILL_DEPENDENCIES)
    for resolver in _LAZY_TAIL_RESOLVERS:
        found = resolver(
            effects=effects,
            target_schema=target_schema,
            mechanic_ids=mechanics,
        )
        if found:
            update(found)
    if dependencies:
        found = _finality_counter_dependencies(effects)
        if found:
            update(found)
    return dependencies


def main_phase_extra_combat_program_dependencies(program):
    from ..extra_combat_model import (
        EXTRA_COMBAT_FOLLOWUP_FIELD, MAIN_PHASE_EXTRA_COMBAT_MECHANIC,
        extra_combat_effect_capabilities, main_phase_extra_combat_condition,
    )
    from ..replacement.immutable import FrozenMap
    from .effect_shape_walkers import nested_effects

    marked = tuple(effect for effect in nested_effects((program.effects, program.handlers))
                   if isinstance(effect.get(EXTRA_COMBAT_FOLLOWUP_FIELD), Mapping)
                   and "untap_at_granted_combat" in effect[EXTRA_COMBAT_FOLLOWUP_FIELD])
    if not (marked or MAIN_PHASE_EXTRA_COMBAT_MECHANIC in program.coverage):
        return ()
    if (
        len(marked) != 1 or tuple(program.effects) != marked or program.handlers
        or program.target_schema is not None or program.cost_schema is not None or program.trigger_limit is not None
        or (program.event, program.active_zone) != ("land.enter", "battlefield")
        or FrozenMap(program.event_condition or {}) != FrozenMap(main_phase_extra_combat_condition())
        or not {"intervening_condition", MAIN_PHASE_EXTRA_COMBAT_MECHANIC}.issubset(program.coverage)
    ):
        raise ValueError("Main-phase combat requires its complete untargeted own-main landfall trigger")
    return (*extra_combat_effect_capabilities(marked[0]),
            "trigger.event.normalized_zone_change", "trigger.placement.apnap")
