from __future__ import annotations

"""Reviewed closure of separately owned fixed rule-action instructions."""

from typing import TYPE_CHECKING

from .counter_program_closure import _node_capabilities_close_program

from ..rules.artifact_sacrifice_return import is_closed_artifact_sacrifice_return_program
from ..rules.airbend import is_closed_airbend_creature_set_program
from ..rules.excess_damage_treasure import is_closed_excess_treasure_program
from ..rules.delayed_draw_capability_shapes import fixed_next_turn_draw_node_capabilities
from ..rules.extra_turn_shapes import is_closed_fixed_extra_turn_program
from ..rules.scheduled_turn_skip_shapes import is_closed_scheduled_turn_skip_program
from ..rules.earthbend_shapes import is_closed_earthbend_program
from ..rules.suspect_shapes import is_closed_permanent_designation_program
from ..rules.combat_removal_shapes import is_closed_combat_removal_program
from ..rules.connive_capability_shapes import is_closed_fixed_connive_program
from ..rules.recruit import is_closed_recruit_program
from ..rules.endure_shapes import is_closed_fixed_endure_program
from ..rules.blight_shapes import is_closed_fixed_blight_program
from ..rules.goad_capability_shapes import is_closed_fixed_goad_program
from ..rules.attachment_reassignment import is_closed_attachment_reassignment_program
from ..rules.exploit_capability_shapes import is_closed_exploit_instruction_program
from ..rules.created_token_counter_shapes import is_closed_created_token_counter_program
from ..rules.token_creation_reflexive import is_closed_empower_jace_program, is_closed_token_creation_reflexive_program
from ..rules.announced_token_sweep import is_closed_token_sweep_program
from ..rules.incubate_capability_shapes import is_closed_incubate_program
from ..rules.ring_capability_shapes import is_closed_graveyard_ring_activation
from ..rules.discover_capability_shapes import is_closed_discover_program
from ..rules.milled_creature_tokens import is_closed_milled_creature_token_program
from ..rules.watched_combat_draw import is_closed_watched_combat_draw_program
from ..rules.source_counter_mill_choice import is_closed_source_counter_mill_program
from ..rules.activation.paid_characteristic_results import is_closed_sacrificed_source_counter_token_program
from ..rules.committed_mill_cards import is_closed_committed_mill_card_program
from ..rules.death_battlefield_return import is_closed_counterless_death_return_program
from ..rules.opponent_draw_result import is_closed_opponent_draw_program
from ..rules.selected_discard_draw import is_closed_selected_discard_draw_program
from ..rules.milled_permanent_battlefield import is_closed_milled_permanent_battlefield_program
from ..rules.hand_entry_followup import is_closed_hand_land_entry_draw_repeat_program
from ..rules.ordered_type_sacrifice import is_closed_ordered_type_sacrifice_program
from ..rules.sacrifice_battlefield_return import is_closed_sacrifice_return_program
from ..rules.combat_recipient_goad import is_closed_combat_recipient_goad_program
from ..rules.countered_death_land import is_closed_countered_death_land_program
from ..rules.current_base_power_counters import is_closed_current_base_power_program
from ..rules.counter_marked_keep import is_closed_keep_counter_program
from ..rules.targeted_discard_spell_copy import is_closed_targeted_discard_copy_program
from ..rules.named_card_copy import is_closed_named_copy_program
from ..rules.targeted_return_spell_copy import is_closed_targeted_return_copy_program
from ..rules.variable_library_selection_shapes import is_closed_variable_library_selection_program
from ..rules.reveal_until_library_selection_shapes import is_closed_reveal_until_library_selection_program
from ..rules.repeat_top_hand_life import is_closed_repeat_top_hand_life_program
from ..rules.recipient_counter_damage import is_closed_recipient_counter_damage_program
from ..rules.qualified_destruction import is_closed_combat_damaged_controller_destruction_program
from ..rules.paid_discard_damage import is_closed_paid_nonland_damage_program
from ..rules.private_look_land_or_hand import is_closed_private_land_hand_program
from ..rules.apnap_type_return import is_closed_type_return_program
from ..rules.detain import is_closed_permanent_action_prohibition_program
from ..rules.distinct_sacrifices import is_closed_distinct_sacrifice_program
from ..drawing.captured_hand import is_closed_captured_draw_cast_program
from ..bounded_hand_cast_model import is_closed_bounded_hand_cast_program
from ..rules.announced_x_damage_hand_cast import is_closed_announced_x_damage_hand_cast_program
from ..dungeon_progress import is_closed_venture_program
from ..initiative_model import is_closed_initiative_program
from ..rules.monarch_capability_shapes import is_closed_fixed_monarch_program
from ..rules.library_result_capability_shapes import is_closed_mana_contribution_draw_program
from ..rules.secret_number_choices import is_closed_secret_number_program
from ..rules.announced_permanent_reveal import is_closed_announced_permanent_reveal_program
from ..rules.owner_library_position_shapes import (
    is_closed_draw_source_owner_top_program,
    is_closed_owner_library_position_entry_program,
)
from ..rules.loot_transform_graveyard import is_closed_loot_transform_or_graveyard_cast_program
from ..rules.controller_private_top_exile_model import is_closed_controller_private_top_exile_program
from ..rules.controller_top_exile_activation import is_closed_controller_top_exile_program
from ..rules.opponents_only_activations import is_closed_program as is_closed_opponents_only_activation
from ..rules.opponent_library_exile_triggers import (
    is_closed_draw_then_opponent_exile_program,
    is_closed_free_one_opponent_exile_program,
)
from ..rules.linked_exile_return_shapes import (
    is_closed_controller_library_top_hand_program, is_closed_linked_fading_activation_program,
)
from ..rules.linked_loyalty_exile_shapes import is_closed_linked_loyalty_activation_program
from ..rules.next_spell_payment import (
    is_closed_turn_color_spell_protection_program, is_closed_turn_spell_source_color_protection_program,
)

if TYPE_CHECKING:
    from ..semantics import SemanticProgram


def is_closed_fixed_next_turn_draw_program(program: SemanticProgram) -> bool:
    """Recognize only the canonical single-use delayed controller draw."""

    return _node_capabilities_close_program(
        program,
        fixed_next_turn_draw_node_capabilities,
    )


def is_closed_fixed_instruction_program(program):
    from ..delayed_object_model import is_closed_paid_source_owner_hand_program

    from ..rules.delayed_counter_shapes import MONARCH_ATTACK_CAPABILITY, monarch_attack_dependencies
    from ..rules.rdup_5_common import is_closed_typed_program

    if MONARCH_ATTACK_CAPABILITY in program.capability_dependencies:
        return is_closed_typed_program(monarch_attack_dependencies, program)

    if is_closed_paid_source_owner_hand_program(program):
        return True
    from ..rules.matching_discard_counter import is_closed_matching_counter_program

    if is_closed_matching_counter_program(program):
        return True
    from ..rules.loyalty_land_animation import CAPABILITY, loyalty_land_animation_runtime_dependencies

    if CAPABILITY in program.capability_dependencies:
        try:
            required = loyalty_land_animation_runtime_dependencies(program)
        except (TypeError, ValueError):
            return False
        return bool(required) and set(required).issubset(program.capability_dependencies)

    from ..rules.cycling_activation_x import is_closed_cycling_x_token_program

    if is_closed_cycling_x_token_program(program):
        return True
    from ..rules.die_damage_table import is_closed_die_damage_table_program

    if is_closed_die_damage_table_program(program):
        return True
    from ..rules.die_roll_library_depth import is_closed_die_library_depth_program
    if is_closed_die_library_depth_program(program):
        return True
    from ..rules.occurrence_object_results import is_closed_phase_out_program
    if is_closed_phase_out_program(program):
        return True
    from ..rules.shared_type_library import is_closed_shared_type_library_program
    if is_closed_shared_type_library_program(program):
        return True
    from ..rules.fixed_hand_putback import is_closed_fixed_putback_program
    if is_closed_fixed_putback_program(program):return True
    from ..rules.imprint_tokens import requirements as imprint_requirements
    try:
        if required := imprint_requirements(program):
            return set(required) <= set(program.capability_dependencies)
    except ValueError:
        return False
    from ..rules.linked_hand_copy_cast import is_closed_linked_hand_copy_program
    from ..rules.linked_hand_mana import is_closed_linked_hand_imprint
    from ..rules.linked_graveyard_mana import is_closed_linked_graveyard_mana_producer

    if (is_closed_linked_hand_imprint(program) or is_closed_linked_graveyard_mana_producer(program)
            or is_closed_linked_hand_copy_program(program)):
        return True
    from ..rules.draw_step_drawing_settlement import is_closed_draw_step_settlement_program
    if is_closed_draw_step_settlement_program(program):
        return True
    from ..rules.hand_library_redraw import is_closed_hand_library_redraw_program
    if is_closed_hand_library_redraw_program(program):return True
    from ..rules.referenced_damage_shapes import is_closed_referenced_damage_program
    if is_closed_referenced_damage_program(program):return True
    from ..rules.source_self_entry_counters import is_closed_source_self_entry_counter_program
    if is_closed_source_self_entry_counter_program(program):return True
    from ..rules.self_zone_move_followups import is_closed_self_entry_followup_program
    if is_closed_self_entry_followup_program(program):return True
    return _is_closed_typed_instruction_family(program)


def _declared_instruction_closure(program) -> bool | None:
    from ..rules.crew_capability_shapes import CONTRIBUTOR_BONUS_CAPABILITY, contributor_bonus_runtime_dependencies

    if CONTRIBUTOR_BONUS_CAPABILITY in program.capability_dependencies:
        try:
            required = contributor_bonus_runtime_dependencies(program)
        except (TypeError, ValueError, KeyError):
            return False
        return bool(required) and set(required).issubset(program.capability_dependencies)

    from ..rules.random_hand_exile_cast import CAPABILITY as RANDOM_HAND_EXILE, runtime_dependencies as random_hand_exile_dependencies
    from ..rules.sacrifice_lesser_return import CAPABILITY as SACRIFICE_RETURN, original_sacrifice_return_program
    from ..rules.opponent_land_prefix import CAPABILITY as OPPONENT_PREFIX, opponent_land_prefix_dependencies
    from ..rules.convoked_connive import CAPABILITY as CONVOKED_CONNIVE, program_dependencies as convoked_connive_dependencies

    from ..rules.sacrifice_source_power import (
        CAPABILITY as SOURCE_POWER_SACRIFICE, sacrifice_source_power_dependencies,
    )

    from ..rules.departing_attacking_token import CAPABILITY as DEPARTING_TOKEN, departing_attacking_token_dependencies
    from ..rules.first_tap_untap import CAPABILITY as FIRST_TAP_UNTAP, first_tap_untap_dependencies
    from ..rules.possibility_storm import POSSIBILITY_STORM_CAPABILITY, storm_dependencies
    from ..rules.legendary_hand_reveal import CAPABILITY as LEGENDARY_HAND_REVEAL, legendary_hand_reveal_dependencies
    from ..rules.opposing_token_copy import CAPABILITY as OPPOSING_TOKEN_COPY, opposing_token_copy_dependencies

    for capability, closes in ((SOURCE_POWER_SACRIFICE, sacrifice_source_power_dependencies),
            (DEPARTING_TOKEN, departing_attacking_token_dependencies), (FIRST_TAP_UNTAP, first_tap_untap_dependencies),
            (POSSIBILITY_STORM_CAPABILITY, storm_dependencies),
            (LEGENDARY_HAND_REVEAL, legendary_hand_reveal_dependencies), (OPPOSING_TOKEN_COPY, opposing_token_copy_dependencies),
            (RANDOM_HAND_EXILE, random_hand_exile_dependencies),
            (SACRIFICE_RETURN, original_sacrifice_return_program),
            (OPPONENT_PREFIX, opponent_land_prefix_dependencies), (CONVOKED_CONNIVE, convoked_connive_dependencies)):
        if capability in program.capability_dependencies:
            try:
                return bool(closes(program))
            except (TypeError, ValueError, KeyError):
                return False


def _is_closed_typed_instruction_family(program):
    """Check independently owned instruction shapes with their existing precedence."""
    declared = _declared_instruction_closure(program)
    if declared is not None:
        return declared
    from ..rules.departing_x_reflexive import is_closed_program as is_closed_departure_x_program
    from ..rules.name_stickers import is_closed_program as is_closed_name_sticker_program
    from ..resolving_cast_budget_model import is_closed_body as is_closed_budgeted_cast_body
    from ..rules.event_optional_draw_shapes import is_closed_event_optional_draw_program
    from ..rules.source_sacrifice_shapes import is_closed_fixed_source_sacrifice_program
    from ..rules.target_all_counter_removal import is_closed_target_all_counter_variant_program
    from ..rules.chosen_counter_removal import is_closed_chosen_counter_removal_program
    from ..rules.chosen_counter_placement import is_closed_chosen_counter_placement_program
    from ..rules.captured_draw_keyword_grant import is_closed_captured_draw_keyword_grant_program
    from ..rules.optional_target_results import is_closed_optional_target_result_program
    from ..rules.transform_capability_shapes import is_closed_counter_end_step_flip_program
    from ..rules.target_land_type import is_closed_target_land_type_program
    from ..rules.graveyard_recycling import is_closed_graveyard_recycling_program
    from ..rules.graveyard_return_subtype_draw import is_closed_graveyard_return_subtype_draw_program
    from ..rules.subtype_gy_return_power_life import is_closed_subtype_gy_return_power_life_program
    from ..rules.target_library_inspection import is_closed_target_library_inspection_program
    from ..semantic_runtime.random_hand_look import is_closed_random_hand_look_program
    from ..semantic_runtime.announced_unblockable_power import is_closed_announced_unblockable_power2_program
    from ..semantic_runtime.damage_and_controller_draw_x import is_closed_damage_and_draw_x_program
    from ..semantic_runtime.turn_graveyard_loss import is_closed_turn_graveyard_loss_program
    from ..semantic_runtime.goad_draw_mana import is_closed_goad_draw_add_red_program
    from ..semantic_runtime.roll_d4_treasure_pass_right import is_closed_roll_d4_treasures_pass_right_program
    from ..semantic_runtime.target_become_prepared import is_closed_target_become_prepared_program
    from ..semantic_runtime.multi_zone_artifact_copy import is_closed_multi_zone_artifact_copy_program
    from ..semantic_runtime.ghost_vacuum import is_closed_ghost_vacuum_program
    from ..semantic_runtime.mass_sacrifice_reanimate_prior import is_closed_mass_sac_reanimate_prior_program
    from ..semantic_runtime.graveyard_adventure import is_closed_graveyard_adventure_program
    from ..rules.fixed_damage_roles import is_closed_fixed_damage_role_program
    from ..rules.loyalty_damage import is_closed_loyalty_damage_program
    from ..rules.optional_source_damage import is_closed_optional_source_damage_program
    from ..rules.collective_source_damage import is_closed_collective_source_damage_program
    from ..rules.protected_attack_payments import is_closed_protected_attack_payment_program
    from ..rules.opponent_discard_results import is_closed_opponent_discard_program
    from ..rules.planar_vote import closed as is_closed_planar_vote_program
    from ..rules.fame_fortune_choices import is_closed_fame_fortune_program
    from ..rules.shared_type_sacrifice import is_closed_shared_type_sacrifice_program
    from ..rules.linked_death_token_copy import is_closed_linked_death_copy_program
    from ..rules.controlled_creature_main_combat import is_closed_attacking_keywords_combat_program
    return any(recognizer(program) for recognizer in (
        is_closed_shared_type_sacrifice_program,
        is_closed_event_optional_draw_program,
        is_closed_departure_x_program,
        is_closed_name_sticker_program,
        is_closed_budgeted_cast_body,
        is_closed_mana_contribution_draw_program,
        is_closed_secret_number_program,
        is_closed_announced_permanent_reveal_program,
        is_closed_draw_source_owner_top_program,
        is_closed_owner_library_position_entry_program,
        is_closed_controller_top_exile_program,
        is_closed_controller_private_top_exile_program,
        is_closed_loot_transform_or_graveyard_cast_program,
        is_closed_draw_then_opponent_exile_program,
    is_closed_free_one_opponent_exile_program,
    is_closed_opponents_only_activation,
        is_closed_fixed_source_sacrifice_program,
        is_closed_target_all_counter_variant_program,
        is_closed_chosen_counter_removal_program,
        is_closed_chosen_counter_placement_program,
        is_closed_captured_draw_keyword_grant_program,
        is_closed_optional_target_result_program,
        is_closed_counter_end_step_flip_program,
        is_closed_target_land_type_program,
        is_closed_graveyard_recycling_program,
        is_closed_graveyard_return_subtype_draw_program,
        is_closed_subtype_gy_return_power_life_program,
        is_closed_target_library_inspection_program,
        is_closed_random_hand_look_program,
        is_closed_announced_unblockable_power2_program,
        is_closed_damage_and_draw_x_program,
        is_closed_turn_graveyard_loss_program,
        is_closed_goad_draw_add_red_program,
        is_closed_roll_d4_treasures_pass_right_program,
        is_closed_target_become_prepared_program,
        is_closed_multi_zone_artifact_copy_program,
        is_closed_ghost_vacuum_program,
        is_closed_mass_sac_reanimate_prior_program,
        is_closed_graveyard_adventure_program,
        is_closed_fixed_damage_role_program,
        is_closed_excess_treasure_program,
        is_closed_loyalty_damage_program,
        is_closed_optional_source_damage_program,
        is_closed_collective_source_damage_program,
        is_closed_protected_attack_payment_program,
        is_closed_opponent_discard_program,
        is_closed_planar_vote_program,
        is_closed_fame_fortune_program,
        is_closed_linked_death_copy_program,
        is_closed_attacking_keywords_combat_program,
        is_closed_artifact_sacrifice_return_program,
        is_closed_created_token_counter_program,
        is_closed_token_creation_reflexive_program, is_closed_empower_jace_program,
        is_closed_token_sweep_program,
        is_closed_distinct_sacrifice_program,
        is_closed_targeted_discard_copy_program,
        is_closed_named_copy_program,
        is_closed_targeted_return_copy_program,
        is_closed_captured_draw_cast_program,
        is_closed_bounded_hand_cast_program,
        is_closed_announced_x_damage_hand_cast_program,
        is_closed_airbend_creature_set_program,
        is_closed_venture_program,
        is_closed_initiative_program,
        is_closed_fixed_monarch_program,
        is_closed_linked_fading_activation_program,
        is_closed_controller_library_top_hand_program,
        is_closed_linked_loyalty_activation_program,
        is_closed_turn_color_spell_protection_program,
        is_closed_turn_spell_source_color_protection_program,
        is_closed_incubate_program,
        is_closed_graveyard_ring_activation,
        is_closed_fixed_endure_program,
        is_closed_fixed_blight_program,
        is_closed_discover_program,
        is_closed_milled_creature_token_program,
        is_closed_watched_combat_draw_program,
        is_closed_source_counter_mill_program,
        is_closed_sacrificed_source_counter_token_program,
        is_closed_committed_mill_card_program,
        is_closed_counterless_death_return_program,
        is_closed_opponent_draw_program,
        is_closed_selected_discard_draw_program,
        is_closed_milled_permanent_battlefield_program,
        is_closed_hand_land_entry_draw_repeat_program,
        is_closed_ordered_type_sacrifice_program,
        is_closed_sacrifice_return_program, is_closed_combat_recipient_goad_program,
        is_closed_countered_death_land_program, is_closed_current_base_power_program,
        is_closed_keep_counter_program,
        is_closed_permanent_action_prohibition_program,
        is_closed_variable_library_selection_program,
        is_closed_reveal_until_library_selection_program,
        is_closed_repeat_top_hand_life_program,
        is_closed_recipient_counter_damage_program,
        is_closed_combat_damaged_controller_destruction_program,
        is_closed_paid_nonland_damage_program,
        is_closed_private_land_hand_program,
        is_closed_type_return_program,
        is_closed_fixed_extra_turn_program, is_closed_fixed_connive_program, is_closed_fixed_goad_program,
        is_closed_attachment_reassignment_program,
        is_closed_scheduled_turn_skip_program, is_closed_recruit_program,
        is_closed_earthbend_program,
        is_closed_permanent_designation_program,
        is_closed_combat_removal_program,
        is_closed_exploit_instruction_program,
    ))
