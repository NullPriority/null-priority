from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any


if __package__:
    from .tooling_io import read_json
else:
    import sys as _sys
    _scripts_dir = str(Path(__file__).resolve().parent)
    if _scripts_dir not in _sys.path:
        _sys.path.insert(0, _scripts_dir)
    from tooling_io import read_json

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quorune.util import stable_json_sha256 as _hash
from scripts.update_architecture_audit import analyze_production


OUTPUT = ROOT / "platform" / "module-classifications.json"
POLICY = ROOT / "platform" / "architecture-policy.json"
ALLOWED_DEPENDENCIES = {
    "domain": ["domain"],
    "rules": ["domain", "rules", "semantics"],
    "semantics": ["adapter", "domain", "rules", "semantics"],
    "adapter": ["adapter", "application", "domain", "rules", "semantics"],
    "application": [
        "adapter",
        "application",
        "domain",
        "rules",
        "semantics",
    ],
    "transport": [
        "adapter",
        "application",
        "domain",
        "rules",
        "semantics",
        "transport",
    ],
}


def _layer(relative: str, protected_rules_modules: set[str]) -> str:
    if relative in {
        "quorune/sealed_journal.py",
        "quorune/keyword_capability_model.py",
        "quorune/commander_pairing_model.py",
        "quorune/native_rules.py",
        "quorune/transaction_snapshot.py",
        "quorune/damage_recipient_types.py",
        "quorune/ninjutsu_reveal_version.py",
        "quorune/replacement_shield_model.py",
        "quorune/foretold_spell_condition_model.py",
    }:
        return "domain"
    if relative in {
        "quorune/command_sources.py",
        "quorune/planar.py",
        "quorune/team.py",
        "quorune/variant_setup.py",
        "quorune/declaration_restriction_block_rules.py",
        "quorune/declaration_restriction_evaluation.py",
    }:
        return "rules"
    if relative in {"quorune/attack_history_quantity.py", "quorune/departure_grant.py"}:
        return "domain"
    if relative in {
        "quorune/attached_defender.py", "quorune/attack_reselection.py",
        "quorune/trigger_conditions.py", "quorune/zone_arrival_order.py",
        "quorune/shortcut_priority.py", "quorune/runtime_alias.py",
    }:
        return "rules"
    if relative in {"quorune/continuous_native.py", "quorune/native_observer_interest.py"}:
        return "rules"
    if relative in {"quorune/turn_creature_cast_draw_model.py", "quorune/next_cast_library_model.py"}:
        return "domain"
    if relative in {
        "quorune/harmonize.py",
        "quorune/recipient_counter_occurrences.py",
        "quorune/escalate_mana_model.py",
        "quorune/source_sacrifice_model.py",
        "quorune/declaration_condition_precedence.py",
    }:
        return "rules"
    if relative in {
        "quorune/paid_discard_model.py",
        "quorune/committed_land_search_model.py",
        "quorune/delayed_combat_draw_model.py",
    }:
        return "domain"
    if relative in {"quorune/temporary_graveyard_escape.py", "quorune/temporary_graveyard_flashback.py"}:
        return "rules"
    if relative in {'quorune/opponent_library_exile.py', 'quorune/resolving_library_exile.py', 'quorune/linked_card_type.py'}:
        return 'rules'
    if relative == "quorune/targeted_exile_land_entry.py":
        return "domain"
    if relative in {"quorune/escalate_tap_model.py", "quorune/kicked_modal.py", "quorune/pawprint_modes.py"}:
        return "rules"
    if relative == "quorune/rad_counter_model.py":
        return "domain"
    if relative == "quorune/rad_counters.py":
        return "rules"
    if relative in {
        "quorune/controller_creature_keyword_absence.py",
        "quorune/death_keyword_absence.py",
        "quorune/additional_beginning_model.py",
        "quorune/extra_combat_model.py",
        "quorune/life_gain_watcher_model.py",
        "quorune/rules/main_phase_combat_model.py",
        "quorune/ability_resolution_ordinal.py",
        "quorune/other_spell_history_model.py",
        "quorune/next_player_untap_model.py",
        "quorune/next_turn_attack_restriction_model.py",
        "quorune/chosen_attack_turn_model.py",
        "quorune/per_player_query_life_spec.py",
        "quorune/stack_spell_targeting.py",
        "quorune/stack_target_change_model.py",
        "quorune/stack_spell_name_scan_model.py",
        "quorune/control_exchange_model.py",
        "quorune/entry_control_exchange_model.py",
        "quorune/library_bottom_result_model.py",
        "quorune/end_combat_counterpart_model.py",
        "quorune/offering_model.py",
        "quorune/sacrifice_prohibition_model.py",
    }:
        return "domain"
    if relative == "quorune/end_combat_counterpart_runtime.py":
        return "semantics"
    if relative in {
        "quorune/spell_caster_sacrifice_payment.py",
        "quorune/unattachment_triggers.py",
    }:
        return "rules"
    if relative == 'quorune/graveyard_exile_branches_model.py':return 'domain'
    if relative == 'quorune/graveyard_exile_token_model.py':return 'rules'
    if relative == 'quorune/targeted_graveyard_outcome_model.py':return 'domain'
    if relative == 'quorune/graveyard_card_result_model.py':return 'domain'
    if relative in {'quorune/graveyard_arrival_order_model.py', 'quorune/ordered_incarnation_exclusion.py'}:
        return 'domain'
    if relative == 'quorune/graveyard_exile_result_model.py':return 'domain'
    if relative == 'quorune/enchant_public_state_model.py':return 'domain'
    if relative == 'quorune/targeted_graveyard_exile_model.py':return 'domain'
    if relative in {'quorune/fractional_life_payment_model.py', 'quorune/paid_activation_card_types.py'}:return 'domain'
    if relative == 'quorune/optional_sacrifice_stat_model.py':return 'domain'
    if relative == 'quorune/per_player_life_damage_model.py':return 'rules'
    if relative == 'quorune/event_player_modifier_model.py':return 'domain'
    if relative == 'quorune/opponent_discard_entry_model.py':return 'semantics'
    if relative == 'quorune/ripple_model.py':return 'domain'
    if relative == 'quorune/attacking_opponent_model.py':return 'domain'
    if relative == 'quorune/third_quantity_model.py':return 'domain'
    if relative == 'quorune/keyword_sacrifice_cost_model.py':return 'domain'
    if relative == 'quorune/death_cast_permission_model.py':return 'domain'
    if relative in {'quorune/all_player_turn_rule_model.py', 'quorune/gift_card_model.py', 'quorune/turn_history_model.py',
                    'quorune/turn_match_outcome_model.py'}:
        return 'domain'
    if relative == 'quorune/death_history_name_model.py':return 'domain'
    if relative == 'quorune/death_history_names.py':return 'rules'
    if relative == 'quorune/token_copy_recipient_model.py':return 'domain'
    if relative == 'quorune/mana_value_exile_model.py':return 'rules'
    if relative == 'quorune/recover_model.py':return 'rules'
    if relative == 'quorune/spell_resolution_name_model.py':return 'domain'
    if relative == "quorune/spell_cast_name_model.py":
        return "domain"
    if relative == 'quorune/paradigm_model.py':return 'domain'
    if relative == 'quorune/spell_resolution_name_codec.py':return 'domain'
    if relative == 'quorune/current_life_effect_amount_model.py':return 'domain'
    if relative == 'quorune/spell_resolution_names.py':return 'rules'
    if relative == "quorune/spell_cast_names.py":
        return "rules"
    if relative == 'quorune/turn_life_loss_amount_model.py':return 'domain'
    if relative == 'quorune/cumulative_upkeep_specs.py':return 'domain'
    if relative == 'quorune/per_player_query_life_model.py':return 'rules'
    if relative == 'quorune/attachment_source_return.py':return 'rules'
    if relative == 'quorune/attachment_source_return_model.py':return 'domain'
    if relative == 'quorune/per_player_query_damage_model.py':return 'rules'
    if relative == 'quorune/target_player_query_amount_model.py':return 'domain'
    if relative == 'quorune/cumulative_counter_upkeep.py':return 'domain'
    if relative == 'quorune/cumulative_object_upkeep.py':return 'rules'
    if relative == 'quorune/paid_alternative_cast_model.py':return 'domain'
    if relative == 'quorune/colored_hand_reveal_model.py':return 'domain'
    if relative in ('quorune/qualified_return_cost_model.py','quorune/cast_source_sacrifice_payment.py'):return 'rules'
    if relative == 'quorune/upkeep_hand_difference_model.py':return 'domain'
    if relative == 'quorune/selected_graveyard_mill_count.py':
        return 'domain'
    if relative in {'quorune/defending_player_library_exile.py', 'quorune/land_entry_library_exile_model.py', 'quorune/combat_damage_library_exile.py'}:
        return 'domain'
    if relative == 'quorune/monarch_counter_doubling_condition.py':
        return 'domain'
    if relative in {'quorune/opponent_library_top_model.py', 'quorune/opponent_library_exile_model.py'}:
        return 'domain'
    if relative == 'quorune/fixed_counter_movement_model.py':
        return 'domain'
    if relative == 'quorune/split_two_counter_target_amount.py':
        return 'domain'
    if relative == 'quorune/block_as_though_model.py':return 'domain'
    if relative == 'quorune/event_damage_source_model.py':return 'domain'
    if relative in {"quorune/attack_recipient_model.py", "quorune/triggered_token_movement_model.py"}:
        return "domain"
    if relative == 'quorune/fixed_hand_putback_model.py':return 'domain'
    if relative == 'quorune/hand_library_redraw_model.py':return 'domain'
    if relative == 'quorune/battlefield_mana_value_query.py':return 'domain'
    if relative == 'quorune/linked_exile_characteristic_model.py':return 'domain'
    if relative in {
        "quorune/hideaway_model.py",
        "quorune/linked_library_imprint_model.py",
        "quorune/target_permanent_shuffle_reveal_model.py",
        "quorune/private_opponent_library_cast_model.py",
    }:
        return "rules"
    if relative == 'quorune/land_exile_source_return_model.py':return 'domain'
    if relative == 'quorune/turn_creature_target_prohibition_model.py':return 'domain'
    if relative == 'quorune/attachment_destruction_model.py':return 'rules'
    if relative in {'quorune/graveyard_exile_model.py','quorune/zone_object_qualifications.py'}:return 'domain'
    if relative == 'quorune/source_self_entry_counter_model.py':return 'domain'
    if relative == 'quorune/self_zone_move_followups.py':return 'domain'
    if relative == 'quorune/hand_exile_evoke_model.py':return 'rules'
    if relative == 'quorune/chosen_counter_removal_model.py':return 'domain'
    if relative == 'quorune/optional_target_result_model.py':return 'domain'
    if relative == 'quorune/target_land_type_model.py':return 'domain'
    if relative == 'quorune/graveyard_recycling_model.py':return 'domain'
    if relative == 'quorune/target_library_inspection_model.py':return 'domain'
    if relative in {'quorune/declare_attack_cast_model.py', 'quorune/target_replacement_model.py', 'quorune/temporary_attack_requirement_model.py', 'quorune/protected_attack_payment_model.py'}:return 'domain'
    if relative == 'quorune/qualified_library_search_model.py':return 'domain'
    if relative in {'quorune/named_search_model.py', 'quorune/cast_x_search_model.py',
                    'quorune/library_search_control.py'}:
        return 'domain'
    if relative == 'quorune/activation_paid_characteristic_model.py':return 'domain'
    if relative == "quorune/private_hand_entry_model.py":
        return "rules"
    if relative=='quorune/fixed_damage_role_model.py':return 'domain'
    if relative=='quorune/resolution_color_model.py':return 'rules'
    if relative == 'quorune/activation_target_values.py':return 'domain'
    if relative == "quorune/exiled_target_library_search.py":
        return "rules"
    if relative == 'quorune/search_allocation_model.py':return 'domain'
    if relative == 'quorune/search_allocation.py':return 'rules'
    if relative == 'quorune/conditional_target_preparation_model.py':return 'domain'
    if relative=='quorune/conditional_search_model.py':return 'domain'
    if relative=='quorune/conditional_search_placement.py':return 'rules'
    if relative in {'quorune/recipient_control_model.py','quorune/target_controller_reference.py','quorune/owner_control_model.py','quorune/player_maximum_model.py'}:return 'domain'
    if relative=='quorune/player_maximum.py':return 'rules'
    if relative == 'quorune/stack_resolution_inputs.py':return 'domain'
    if relative=='quorune/fixed_dual_damage_model.py':return 'domain'
    if relative=='quorune/graveyard_target_unions.py':return 'rules'
    if relative == 'quorune/next_spell_cost_model.py':return 'domain'
    if relative == 'quorune/next_spell_costs.py':return 'rules'
    if relative in {"quorune/announced_damage.py", "quorune/announced_counter_allocation.py"}:
        return "rules"
    if relative in {"quorune/triggered_mana.py", "quorune/triggered_mana_model.py"}:
        return "rules"
    if relative in {"quorune/source_tap_effect.py", "quorune/source_control_phase_in_model.py"}:
        return "domain"
    if relative in {'quorune/legend_rule_model.py', 'quorune/state_based_legend_model.py'}:
        return 'domain'
    if relative=='quorune/state_based_legend_choices.py':return 'rules'
    if relative=='quorune/created_token_cleanup_model.py':return 'domain'
    if relative in {'quorune/additional_end_step_model.py', 'quorune/turn_skip_model.py', 'quorune/mandatory_loop_model.py'}:
        return 'domain'
    if relative in {'quorune/earthbend_model.py', 'quorune/suspect_model.py'}:return 'domain'
    if relative in {'quorune/dungeon_catalog.py', 'quorune/dungeon_progress.py', 'quorune/next_turn_effect.py'}:return 'domain'
    if relative == "quorune/initiative_model.py":return "domain"
    if relative in {"quorune/dungeon_runtime.py", "quorune/initiative_runtime.py"}:return "rules"
    if relative == 'quorune/apnap_object_payment.py':return 'domain'
    if relative=='quorune/earthbend.py':return 'rules'
    if relative=='quorune/created_token_cleanup.py':return 'rules'
    if relative=='quorune/battle_cry_resolution_model.py':return 'domain'
    if relative=='quorune/battle_cry_resolution.py':return 'rules'
    if relative=='quorune/entry_x_amount_model.py':return 'domain'
    if relative == "quorune/targeted_graveyard_cast_model.py":
        return "rules"
    if relative in {"quorune/bounded_hand_cast_model.py", "quorune/resolving_cast_budget_model.py"}:
        return "rules"
    if relative=='quorune/ravenous_model.py':return 'domain'
    if relative=='quorune/fixed_top_exile.py':return 'rules'
    if relative=='quorune/variable_resolution_mana_model.py':return 'rules'
    if relative=='quorune/permanent_event_state_model.py':return 'domain'
    if relative=='quorune/alternative_discard_model.py':return 'domain'
    if relative=='quorune/delayed_object_model.py':return 'domain'
    if relative=='quorune/block_characteristic_model.py':return 'domain'
    if relative=='quorune/unblocked_attacker_model.py':return 'domain'
    if relative in {'quorune/damage_recipient_model.py', 'quorune/damage_death_exile_model.py'}:
        return 'domain'
    if relative == 'quorune/linked_departure_exile_model.py':
        return 'domain'
    if relative=='quorune/delayed_object_actions.py':return 'semantics'
    if relative=='quorune/reanimation_entry_counters.py':return 'semantics'
    if relative in {
        'quorune/library_selection_knowledge_model.py',
        'quorune/characteristic_query_boundary_model.py',
        'quorune/resolution_characteristic_wire.py',
        'quorune/stack_resolution_authority_model.py',
    }:
        return 'domain'
    if relative in {'quorune/mutate_model.py','quorune/fixed_mana_model.py'}:return 'domain'
    if relative=='quorune/trigger_participation_query_model.py':return 'domain'
    if relative=='quorune/library_selection_knowledge_model.py':return 'domain'
    if relative == "quorune/public_library_piles_model.py":
        return "rules"
    if relative=='quorune/reveal_until_library_selection_model.py':return 'rules'
    if relative=='quorune/transform_order_model.py':return 'rules'
    if relative=='quorune/decision_completion.py':return 'adapter'
    if relative=='quorune/transform_timestamp_model.py':return 'domain'
    if relative=='quorune/face_status_timestamp_model.py':return 'domain'
    if relative=='quorune/face_down_characteristics_model.py':return 'domain'
    if relative == "quorune/shared_type_doors.py":
        return "domain"
    if relative=='quorune/composition_batch_order_model.py':return 'domain'
    if relative=='quorune/commander_damage_identity_model.py':return 'domain'
    if relative=='quorune/commander_cast_count_model.py':return 'domain'
    if relative in {'quorune/commander_cast_counts.py','quorune/commander_cast_copies.py'}:return 'rules'
    if relative=='quorune/composition_commander_replacement_model.py':return 'domain'
    if relative=='quorune/composition_zone_replacement_model.py':return 'domain'
    if relative in {"quorune/life_total_setting_model.py", "quorune/life_payment_log_model.py"}:
        return "domain"
    if relative=='quorune/token_creation_batch_model.py':return 'domain'
    if relative=='quorune/token_creation_events.py':return 'rules'
    if relative == "quorune/creature_token_definition_replacement.py": return "rules"
    if relative=='quorune/crime_model.py':return 'domain'
    if relative in {'quorune/composition_departure_batch.py','quorune/composition_state_based_order.py'}:return 'rules'
    if relative=='quorune/composition_characteristics.py':return 'rules'
    if relative=='quorune/composition_replacements.py':return 'rules'
    if relative=='quorune/composition_ordering.py':return 'rules'
    if relative=='quorune/composition_departure_commit.py':return 'rules'
    if relative=='quorune/composition_face_changes.py':return 'rules'
    if relative=='quorune/game_object_store.py':return 'rules'
    if relative == 'quorune/characteristic_read_frames.py':
        return 'rules'
    if relative.startswith("server/") or relative == "simctl.py":
        return "transport"
    if relative in {
        "quorune/additional_cost_vocabulary.py",
        "quorune/activated_ability_descriptor.py",
        "quorune/attachment_duration.py",
        "quorune/spell_mana_counts.py",
        "quorune/spell_mana_conditions.py",
        "quorune/ability_fragment_primitives.py",
        "quorune/ability_fragments.py",
        "quorune/object_query_union.py",
        "quorune/static_player_restriction_model.py",
        "quorune/life_gain_permission.py",
        "quorune/ability_source_information.py",
        "quorune/cast_face_offers.py",
        "quorune/counter_permission.py",
        "quorune/damage_prevention_permission.py",
        "quorune/combat_prevention_draw_model.py",
        "quorune/conditional_recipient_model.py",
        "quorune/kicked_target_model.py",
        "quorune/kicked_target_replacement_model.py",
        "quorune/recipient_modifier_model.py",
        "quorune/shared_creature_type_model.py",
        "quorune/state_trigger_model.py",
        "quorune/cast_event_type_model.py",
        "quorune/cast_source_placement_model.py",
        "quorune/printed_mana_cost_model.py",
        "quorune/mana_source_counter_payment_model.py",
        "quorune/mana_value_filter.py",
        "quorune/library_order_model.py",
        "quorune/source_entry_cast_information.py",
        "quorune/permanent_composition.py",
        "quorune/composition_snapshot.py",
        "quorune/copiable_program_source.py",
        "quorune/copiable_static_instance.py",
        "quorune/composition_storage.py",
        "quorune/meld_model.py",
        "quorune/melded_composition.py",
        "quorune/composition_departure.py",
        "quorune/composition_order_model.py",
        "quorune/untargeted_untap_model.py",
        "quorune/received_damage_model.py",
        "quorune/designation_event_model.py",
        "quorune/explore_action_model.py",
        "quorune/token_copy_value_model.py",
        "quorune/station_symbol_model.py",
        "quorune/cipher_model.py",
        "quorune/target_count_cost_model.py",
        "quorune/mana_symbol_counts.py",
        "quorune/public_zone_condition_model.py",
        "quorune/conditional_free_cast_model.py",
        "quorune/ability_line_normalization.py",
        "quorune/conditional_copy_model.py",
        "quorune/copy_value_types.py",
        "quorune/devour.py",
        "quorune/granted_activation_model.py",
        "quorune/phasing_model.py",
        "quorune/untap_restraint_model.py",
        "quorune/source_untap_rule_model.py",
        "quorune/qualified_attack_model.py",
        "quorune/attack_batch_model.py",
        "quorune/public_history_query_model.py",
        "quorune/spell_history_ordinal_model.py",
        "quorune/cast_event_amounts.py",
        "quorune/expend_model.py",
        "quorune/event_spell_copy_model.py",
        "quorune/enchanted_player_model.py",
        "quorune/bound_declaration_model.py",
        "quorune/type_subtype_vocabulary.py",
        "quorune/mana_restriction_model.py",
        "quorune/mana_spend_rules.py",
        "quorune/preparation_model.py",
        "quorune/targeted_spell_costs.py",
        "quorune/waterbend.py",
        "quorune/basic_land_types.py",
        "quorune/basic_type_addition_model.py",
        "quorune/basic_type_setting_model.py",
        "quorune/bloodthirst.py",
        "quorune/cast_cost_modifiers.py",
        "quorune/activation_cost_modifiers.py",
        "quorune/characteristic_fragments.py",
        "quorune/characteristic_fragment_models.py",
        "quorune/characteristic_quantity_spec.py",
        "quorune/public_zone_quantity_model.py",
        "quorune/all_colors.py",
        "quorune/off_battlefield_creatures.py",
        "quorune/counter_maximums.py",
        "quorune/counter_names.py",
        "quorune/counter_snapshot.py",
        "quorune/counter_placement_event_model.py",
        "quorune/damage_source.py",
        "quorune/damage_scope_facts.py",
        "quorune/damage_modifier_state.py",
        "quorune/prevention_recipient_sets.py",
        "quorune/death_return.py",
        "quorune/declaration_fragments.py",
        "quorune/deck_copy_limits.py",
        "quorune/designated_construction.py",
        "quorune/fixed_blocker_restrictions.py",
        "quorune/source_block_pair_model.py",
        "quorune/temporary_all_blocker_model.py",
        "quorune/blocking_requirement_model.py",
        "quorune/banding_model.py",
        "quorune/public_replacement_model.py",
        "quorune/land_entry_condition_model.py",
        "quorune/power_up_model.py",
        "quorune/as_unblocked.py",
        "quorune/public_characteristic_aggregate_model.py",
        "quorune/live_battlefield_quantity_model.py",
        "quorune/as_unblocked_rule.py",
        "quorune/toughness_assignment_model.py",
        "quorune/umbra_armor_model.py",
        "quorune/toughness_assignment_rule.py",
        "quorune/defender_permission.py",
        "quorune/block_capacity_model.py",
        "quorune/landwalk_permission_model.py",
        "quorune/external_entry_state_model.py",
        "quorune/qualified_entry_state_model.py",
        "quorune/target_cost_subject.py",
        "quorune/entry_type_scopes.py",
        "quorune/external_entry_counter_model.py",
        "quorune/landwalk_vocabulary.py",
        "quorune/qualified_hexproof.py",
        "quorune/protection_attachment_exceptions.py",
        "quorune/block_capacity_rule_model.py",
        "quorune/temporary_cast_rule_model.py",
        "quorune/damage_prevention_scope.py",
        "quorune/draw_redirect_model.py",
        "quorune/target_combat_damage_multiplier_model.py",
        "quorune/game_hand_size_model.py",
        "quorune/next_draw_replacement_model.py",
        "quorune/prototype_model.py",
        "quorune/enlist_model.py",
        "quorune/reflexive_trigger_model.py",
        "quorune/city_blessing_model.py",
        "quorune/commander_learn_model.py",
        "quorune/paid_entry_copy_model.py",
        "quorune/multikicker_model.py",
        "quorune/repeated_mana_costs.py",
        "quorune/replicate_model.py",
        "quorune/conspire_model.py",
        "quorune/casualty_model.py",
        "quorune/power_sacrifice_model.py",
        "quorune/sacrifice_union_model.py",
        "quorune/bargain_model.py",
        "quorune/forecast_model.py",
        "quorune/declared_cast_cost_model.py",
        "quorune/impending_model.py",
        "quorune/source_block_defender_model.py",
        "quorune/declared_cost_conditions.py",
        "quorune/declared_cost_reductions.py",
        "quorune/face_up_effect_model.py",
        "quorune/overload_model.py",
        "quorune/spell_text_variants.py",
        "quorune/cleave_model.py",
        "quorune/awaken_model.py",
        "quorune/target_clause_binding.py",
        "quorune/nonmana_morph_model.py",
        "quorune/stack_spell_copy_model.py",
        "quorune/fractional_quantity_model.py",
        "quorune/event_player_result_values.py",
        "quorune/exert_model.py",
        "quorune/entry_reveal.py",
        "quorune/fixed_mana_results.py",
        "quorune/declaration_rule_effects.py",
        "quorune/counter_bound_attack_model.py",
        "quorune/continuous_conditions.py",
        "quorune/resolution_conditions.py",
        "quorune/cast_origin_replacement.py",
        "quorune/graveyard_cast_reanimation_copy.py",
        "quorune/paid_sacrifice_conditions.py",
        "quorune/continuous_effect_model.py",
        "quorune/source_continuity.py",
        "quorune/soulbond_model.py",
        "quorune/ring_model.py",
        "quorune/creature_subtypes.py",
        "quorune/creature_power_damage_model.py",
        "quorune/enchant_spec.py",
        "quorune/entry_counter_model.py",
        "quorune/tribute_model.py",
        "quorune/entry_designations.py",
        "quorune/discard_effect_origin.py",
        "quorune/evolve.py",
        "quorune/increment_model.py",
        "quorune/fixed_keyword_entry_counters.py",
        "quorune/fixed_token_production.py",
        "quorune/day_night_model.py",
        "quorune/spell_history_transform_model.py",
        "quorune/static_component_scope.py",
        "quorune/leveler_bands.py",
        "quorune/library_search_model.py",
        "quorune/library_search_selectors.py",
        "quorune/library_search_variants.py",
        "quorune/modular.py",
        "quorune/renown.py",
        "quorune/card_printing.py",
        "quorune/entity_models.py",
        "quorune/model.py",
        "quorune/object_predicate.py",
        "quorune/target_forms.py",
        "quorune/target_cardinality.py",
        "quorune/target_numeric.py",
        "quorune/prevention_triggers.py",
        "quorune/query_effect_amount_model.py",
        "quorune/mana_spending_model.py",
        "quorune/scalar_effect_amount_model.py",
        "quorune/whole_hand_discard_model.py",
        "quorune/discard_result_model.py",
        "quorune/read_ahead.py",
        "quorune/replacement/immutable.py",
        "quorune/riot.py",
        "quorune/trigger_batches.py",
        "quorune/trigger_participation.py",
        "quorune/compensated_turn_control.py",
        "quorune/next_creature_cast_entry_model.py",
        "quorune/turn_priority_model.py",
        "quorune/unleash.py",
    }:
        return "domain"
    if relative in {
        "quorune/python_runtime.py",
        "quorune/util.py",
        "quorune/value_codec.py",
        "quorune/version.py",
    }:
        return "domain"
    if relative.startswith(
        (
            "quorune/card_programs/",
            "quorune/compiler/",
            "quorune/semantic_runtime/",
            "quorune/semantic_choices/",
            "quorune/effect_runtime/",
            "quorune/reusable_pieces/",
            "quorune/card_overrides/",
        )
    ) or relative in {
        "quorune/card_program_faces.py",
        "quorune/carddb_characteristics.py",
        "quorune/effect_contracts.py",
        "quorune/event_card_return.py",
        "quorune/oracle_ir.py",
        "quorune/semantics.py",
        "quorune/ability_fragment_host.py",
        "quorune/compiled_ability_fragments.py",
        "quorune/compiled_activated_abilities.py",
        "quorune/compiled_cast_costs.py",
        "quorune/compiled_cast_lifecycles.py",
        "quorune/compiled_public_alternative_costs.py",
        "quorune/compiled_madness.py",
        "quorune/compiled_cast_timing.py",
        "quorune/compiled_morph.py",
        "quorune/compiled_kicker.py",
        "quorune/compiled_bestow.py",
        "quorune/compiled_flashback.py",
    }:
        return "semantics"
    if relative in {
        "quorune/carddb.py",
        "quorune/deck.py",
        "quorune/deck_imports.py",
        "quorune/profiles.py",
    }:
        return "adapter"
    if relative in protected_rules_modules:
        return "rules"
    if relative.startswith(
        (
            "quorune/aura/",
            "quorune/drawing/",
            "quorune/replacement/",
            "quorune/rules/",
            "quorune/selection/",
        )
    ) or relative in {
        "quorune/static_component_participation.py",
        "quorune/activation_mana_cost.py",
        "quorune/target_controller_information.py",
        "quorune/designation_prevention.py",
        "quorune/attached_prevention_model.py",
        "quorune/attachment_information.py",
        "quorune/activation_x.py",
        "quorune/activation_x_discard.py",
        "quorune/whole_hand_discard.py",
        "quorune/random_discard.py",
        "quorune/public_quantity_mana_model.py",
        "quorune/resolution_mana_model.py",
        "quorune/chosen_color_mana_model.py",
        "quorune/land_play_mana_model.py",
        "quorune/artifact_hand_mana_model.py",
        "quorune/chosen_color_mana_abilities.py",
        "quorune/chosen_color_mana_runtime.py",
        "quorune/public_quantity_mana_abilities.py",
        "quorune/public_quantity_mana_runtime.py",
        "quorune/power_up.py",
        "quorune/toughness_assignment.py",
        "quorune/umbra_armor.py",
        "quorune/activation_usage.py",
        "quorune/boast.py",
        "quorune/activation_condition_model.py",
        "quorune/activation_cost_choice.py",
        "quorune/activation_restriction_composition.py",
        "quorune/abilities.py",
        "quorune/activation_mana_restriction_text.py",
        "quorune/source_maintenance.py",
        "quorune/cascade.py",
        "quorune/affected_permanents.py",
        "quorune/amass.py",
        "quorune/ability_fragments.py",
        "quorune/attachment_references.py",
        "quorune/attachments.py",
        "quorune/attack_transition_engine_adapter.py",
        "quorune/attack_transition_model.py",
        "quorune/attack_transition_resolution.py",
        "quorune/choice_forms.py",
        "quorune/class_levels.py",
        "quorune/maximum_hand_size.py",
        "quorune/combat.py",
        "quorune/block_transition_engine_adapter.py",
        "quorune/block_transitions.py",
        "quorune/combat_damage_assignment.py",
        "quorune/combat_damage_engine_adapter.py",
        "quorune/combat_damage_events.py",
        "quorune/combat_damage_projection.py",
        "quorune/combat_damage_sequence.py",
        "quorune/combat_damage_snapshot.py",
        "quorune/combat_damage_trample.py",
        "quorune/combat_damage_values.py",
        "quorune/combat_relationship_state.py",
        "quorune/combat_removal.py",
        "quorune/combat_entry_activations.py",
        "quorune/combat_constraints.py",
        "quorune/combat_evasion.py",
        "quorune/combat_evasion_engine_adapter.py",
        "quorune/commander.py",
        "quorune/commander_zones.py",
        "quorune/connive.py",
        "quorune/goad_instruction.py",
        "quorune/convoke.py",
        "quorune/cast_timing.py",
        "quorune/cast_lifecycles.py",
        "quorune/adventure.py",
        "quorune/omen.py",
        "quorune/spree_model.py",
        "quorune/entwine_model.py",
        "quorune/emerge_model.py",
        "quorune/disturb_model.py",
        "quorune/replicate.py",
        "quorune/conspire.py",
        "quorune/casualty.py",
        "quorune/self_graveyard_exile_model.py",
        "quorune/continuous_effects.py",
        "quorune/continuous_stat_operations.py",
        "quorune/continuous_type_dependencies.py",
        "quorune/zone_object_keyword_model.py",
        "quorune/zone_object_keyword_grants.py",
        "quorune/zone_object_subtype_grants.py",
        "quorune/counter_placement.py",
        "quorune/counter_permission_events.py",
        "quorune/counter_placement_events.py",
        "quorune/counter_transition_model.py",
        "quorune/counter_doubling.py",
        "quorune/counter_removal_events.py",
        "quorune/counter_placement_sets.py",
        "quorune/counter_snapshot.py",
        "quorune/keyword_counters.py",
        "quorune/counter_removal.py",
        "quorune/counter_state.py",
        "quorune/creature_subtypes.py",
        "quorune/cumulative_upkeep.py",
        "quorune/damage.py",
        "quorune/excess_damage.py",
        "quorune/damage_received_events.py",
        "quorune/damage_turn_history.py",
        "quorune/creature_power_damage.py",
        "quorune/reciprocal_power_damage.py",
        "quorune/conditional_target_preparation.py",
        "quorune/damage_prevention.py",
        "quorune/damage_transaction.py",
        "quorune/damage_values.py",
        "quorune/damage_results.py",
        "quorune/deathtouch.py",
        "quorune/defender.py",
        "quorune/declaration_costs.py",
        "quorune/declaration_requirements.py",
        "quorune/declaration_requirement_runtime.py",
        "quorune/declaration_restrictions.py",
        "quorune/delayed_triggers.py",
        "quorune/destruction.py",
        "quorune/destruction_sets.py",
        "quorune/destruction_replacement_options.py",
        "quorune/destruction_replacement_adapter.py",
        "quorune/destruction_replacement_planning.py",
        "quorune/state_based_replacement_coordination.py",
        "quorune/dynamic_characteristics.py",
        "quorune/public_zone_quantities.py",
        "quorune/public_characteristic_aggregates.py",
        "quorune/live_battlefield_quantities.py",
        "quorune/event_counter_reference.py",
        "quorune/devotion.py",
        "quorune/engine.py",
        "quorune/entry_counter_coordination.py",
        "quorune/entry_copy.py",
        "quorune/copied_aura_entry.py",
        "quorune/copied_token_aura_entry.py",
        "quorune/entry_counters.py",
        "quorune/entry_state_conditions.py",
        "quorune/entry_state_metrics.py",
        "quorune/entry_keyword_grants.py",
        "quorune/entry_results.py",
        "quorune/tribute_entry_results.py",
        "quorune/errors.py",
        "quorune/enchant_spec.py",
        "quorune/life_change.py",
        "quorune/life_state.py",
        "quorune/land_entry_coordination.py",
        "quorune/landwalk.py",
        "quorune/land_mana_potential.py",
        "quorune/mana_followup.py",
        "quorune/mana.py",
        "quorune/mana_planning.py",
        "quorune/mana_activation.py",
        "quorune/mana_provenance.py",
        "quorune/mana_restrictions.py",
        "quorune/color_set_mana_abilities.py",
        "quorune/fixed_mana_abilities.py",
        "quorune/fixed_mana_abilities_modes.py",
        "quorune/fixed_mana_abilities_spec.py",
        "quorune/fixed_mana_spend_templates.py",
        "quorune/intrinsic_basic_land_mana.py",
        "quorune/intrinsic_land_abilities.py",
        "quorune/mana_ability_runtime.py",
        "quorune/mana_source_discovery.py",
        "quorune/mana_undo.py",
        "quorune/mechanic_contracts.py",
        "quorune/menace.py",
        "quorune/milling.py",
        "quorune/mentor.py",
        "quorune/morph.py",
        "quorune/kicker.py",
        "quorune/paired_kicker.py",
        "quorune/nonmana_kicker.py",
        "quorune/bestow.py",
        "quorune/flashback.py",
        "quorune/casting_cost_host.py",
        "quorune/permanent_exile.py",
        "quorune/public_zone_moves.py",
        "quorune/public_zone_moves_resolution.py",
        "quorune/public_zone_moves_stack_exile.py",
        "quorune/linked_exile_return.py",
        "quorune/meld_entry.py",
        "quorune/meld_resolution.py",
        "quorune/scalar_effect_amounts.py",
        "quorune/multikicker_result_amounts.py",
        "quorune/mana_spent_amounts.py",
        "quorune/linked_exile_return_model.py",
        "quorune/champion_model.py",
        "quorune/champion_state.py",
        "quorune/linked_ability_exile_model.py",
        "quorune/linked_ability_exile_state.py",
        "quorune/public_tap_state_sets.py",
        "quorune/public_alternative_costs.py",
        "quorune/permanent_designations.py",
        "quorune/day_night.py",
        "quorune/permanent_transform.py",
        "quorune/spell_history_transform.py",
        "quorune/zone_object_state.py",
        "quorune/soulbond_state.py",
        "quorune/counter_prevention.py",
        "quorune/damage_aftermath_preparation.py",
        "quorune/entry_copy_predicates.py",
        "quorune/keyword_prohibition.py",
        "quorune/opening_hand.py",
        "quorune/opening_hand_model.py",
        "quorune/opening_reveal.py",
        "quorune/forecast.py",
        "quorune/opening_reveal_model.py",
        "quorune/preparation.py",
        "quorune/target_restrictions.py",
        "quorune/target_source.py",
        "quorune/untap_selection.py",
        "quorune/zone_devour.py",
        "quorune/zone_transition_journal.py",
        "quorune/zone_transition_model.py",
        "quorune/zone_transitions.py",
        "quorune/permissions.py",
        "quorune/protection.py",
        "quorune/replacement_decisions.py",
        "quorune/replacement_effects.py",
        "quorune/relative_power_target.py",
        "quorune/return_to_hand.py",
        "quorune/rule_conformance.py",
        "quorune/rules_corpus.py",
        "quorune/rules_scheduler.py",
        "quorune/work_selection.py",
        "quorune/work_selection_candidates.py",
        "quorune/work_selection_policy.py",
        "quorune/work_selection_bundles.py",
        "quorune/work_selection_common.py",
        "quorune/frontier_storage.py",
        "quorune/work_selection_evidence.py",
        "quorune/work_selection_history_metrics.py",
        "quorune/work_selection_measurement.py",
        "quorune/saga_lifecycle.py",
        "quorune/saga_progression.py",
        "quorune/self_zone_move.py",
        "quorune/hand_entry_queries.py",
        "quorune/hand_entry_move.py",
        "quorune/turn_counter_coordination.py",
        "quorune/turn_priority_owner.py",
        "quorune/turn_step_owner.py",
        "quorune/turn_skip_replacements.py",
        "quorune/phasing.py",
        "quorune/untap_step.py",
        "quorune/untap_step_coordination.py",
        "quorune/unearth.py",
        "quorune/card_overrides/shortcuts.py",
        "quorune/stack_counter.py",
        "quorune/stack_resolution.py",
        "quorune/state_based_actions.py",
        "quorune/state_based_execution.py",
        "quorune/state_planner.py",
        "quorune/standard_token_abilities.py",
        "quorune/tap_state.py",
        "quorune/target_protection.py",
        "quorune/target_protection_engine_adapter.py",
        "quorune/target_characteristics.py",
        "quorune/target_history.py",
        "quorune/target_predicates.py",
        "quorune/targets.py",
        "quorune/runtime_alias.py",
        "quorune/token_creation.py",
        "quorune/turn_history.py",
        "quorune/loyalty_usage.py",
        "quorune/loyalty_permission_history.py",
        "quorune/trigger_targeting.py",
        "quorune/trigger_processing.py",
        "quorune/object_query.py",
    }:
        return "rules"
    return "application"


def _owner(relative: str, layer: str) -> str:
    if relative == "quorune/shortcut_priority.py":
        return "turn_priority_and_decisions"
    if relative in {"quorune/sealed_journal.py", "quorune/transaction_snapshot.py"}:
        return "game_record"
    if relative in {"quorune/loyalty_usage.py", "quorune/loyalty_permission_history.py"}:
        return "activated_abilities"
    if relative in {"quorune/next_creature_cast_entry_model.py", "quorune/rules/next_creature_cast_entry.py"}:
        return "trigger_processing"
    if relative == "quorune/next_cast_library_model.py":
        return "casting_activation_and_costs"
    if relative == "quorune/turn_creature_cast_draw_model.py":
        return "trigger_processing"
    if relative == "quorune/declaration_condition_precedence.py":
        return "combat_declaration"
    if relative in {"quorune/harmonize.py", "quorune/escalate_mana_model.py", "quorune/paid_discard_model.py"}:
        return "casting_activation_and_costs"
    if relative == "quorune/recipient_counter_occurrences.py":
        return "counter_placement"
    if relative == "quorune/committed_land_search_model.py":
        return "library_search"
    if relative == "quorune/delayed_combat_draw_model.py":
        return "combat_damage"
    if relative in {'quorune/beheld_exile_state.py', 'quorune/opponent_library_exile.py'}:
        return 'zones_and_object_identity'
    if relative == 'quorune/resolving_library_exile.py':
        return 'stack_counter'
    if relative in {"quorune/escalate_tap_model.py", "quorune/kicked_modal.py", "quorune/pawprint_modes.py"}:
        return "casting_activation_and_costs"
    if relative in {"quorune/rad_counters.py", "quorune/rad_counter_model.py"}:
        return "counter_placement"
    if relative in {"quorune/cast_origin_replacement.py", "quorune/graveyard_cast_reanimation_copy.py"}:
        return "resolution_conditions"
    if relative in {
        "quorune/controller_creature_keyword_absence.py",
        "quorune/death_keyword_absence.py",
        "quorune/unattachment_triggers.py",
    }:
        return "trigger_processing"
    if relative in {
        "quorune/stack_spell_targeting.py",
        "quorune/stack_target_change_model.py",
    }:
        return "search_target_and_choice"
    if relative == "quorune/next_player_untap_model.py":
        return "untap_step"
    if relative == "quorune/spell_caster_sacrifice_payment.py":
        return "legacy_rules"
    if relative == 'quorune/colored_hand_reveal_model.py':return 'semantic_effect_execution'
    if relative == 'quorune/qualified_return_cost_model.py':return 'activated_abilities'
    if relative == 'quorune/cumulative_upkeep_specs.py':return 'semantic_effect_execution'
    if relative == 'quorune/cumulative_counter_upkeep.py':return 'semantic_effect_execution'
    if relative == 'quorune/cumulative_object_upkeep.py':return 'legacy_rules'
    if relative == 'quorune/cast_source_sacrifice_payment.py':return 'legacy_rules'
    if relative == 'quorune/upkeep_hand_difference_model.py':return 'semantic_effect_execution'
    if relative == 'quorune/block_as_though_model.py':return 'combat'
    if relative == 'quorune/event_damage_source_model.py':return 'damage'
    if relative == "quorune/attack_recipient_model.py":
        return "combat"
    if relative == "quorune/triggered_token_movement_model.py":
        return "zones_and_object_identity"
    if relative == 'quorune/fixed_hand_putback_model.py':return 'zones_and_object_identity'
    if relative == 'quorune/hand_library_redraw_model.py':return 'zones_and_object_identity'
    if relative == 'quorune/battlefield_mana_value_query.py':return 'object_query'
    if relative == 'quorune/attachment_destruction_model.py':return 'destruction'
    if relative in {'quorune/graveyard_exile_model.py','quorune/zone_object_qualifications.py'}:return 'zones_and_object_identity'
    if relative in {'quorune/search_allocation_model.py','quorune/search_allocation.py'}:return 'library_search'
    if relative in {
        "quorune/exiled_target_library_search.py",
        "quorune/rules/exiled_target_search.py",
        "quorune/rules/exiled_target_search_shapes.py",
    }:
        return "library_search"
    if relative == 'quorune/conditional_target_preparation_model.py':return 'damage'
    if relative in {'quorune/conditional_target_preparation.py','quorune/rules/conditional_target_preparation.py','quorune/semantic_choices/conditional_target_preparation.py'}:return 'damage'
    if relative == 'quorune/reciprocal_power_damage.py':return 'damage'
    if relative in {'quorune/conditional_search_model.py','quorune/conditional_search_placement.py'}:return 'library_search'
    if relative in {'quorune/player_maximum_model.py','quorune/player_maximum.py','quorune/rules/player_maximum_shapes.py'}:return 'targets_and_choices'
    if relative in {
        "quorune/recipient_control_model.py",
        "quorune/rules/recipient_control_shapes.py",
        "quorune/owner_control_model.py",
        "quorune/rules/owner_control_shapes.py",
        "quorune/control_exchange_model.py",
        "quorune/entry_control_exchange_model.py",
    }:
        return "continuous_effects"
    if relative in {
        "quorune/rules/library_bottom_results.py",
        "quorune/rules/temporary_copy_subject.py",
    }:
        return "zones_and_object_identity"
    if relative=='quorune/fixed_dual_damage_model.py':return 'damage'
    if relative=='quorune/graveyard_target_unions.py':return 'graveyard_actions'
    if relative in {'quorune/next_spell_cost_model.py','quorune/next_spell_costs.py'}:
        return 'casting_activation_and_costs'
    if relative in {
        "quorune/targeted_graveyard_cast_model.py",
        "quorune/bounded_hand_cast_model.py",
        "quorune/resolving_cast_budget_model.py",
        "quorune/rules/budgeted_resolving_cast.py",
        "quorune/semantic_choices/budgeted_resolving_cast.py",
    }:
        return "casting_activation_and_costs"
    if relative in {
        "quorune/shared_type_doors.py", "quorune/rules/room_unlock.py", "quorune/rules/room_copy_values.py",
    }:
        return "zones_and_object_identity"
    if relative in {'quorune/damage_death_exile_model.py', 'quorune/rules/damage_death_exile.py'}:
        return 'damage'
    if relative == 'quorune/linked_departure_exile_model.py':
        return 'zone_transitions'
    if relative in {'quorune/legend_rule_model.py', 'quorune/rules/legend_rule.py',
                    'quorune/state_based_legend_model.py', 'quorune/state_based_legend_choices.py'}:
        return 'state_based_actions'
    if relative in {'quorune/unblocked_attacker_model.py','quorune/rules/unblocked_attackers.py',
            'quorune/compiler/unblocked_attacker_bindings.py'}:return 'trigger_processing'
    if relative in {'quorune/block_characteristic_model.py','quorune/rules/block_characteristics.py',
            'quorune/compiler/qualified_block_pairs.py'}:return 'trigger_processing'
    if relative in {'quorune/damage_recipient_model.py','quorune/compiler/damage_permanent_event_bindings.py',
            'quorune/rules/damage_permanent_recipients.py'}:return 'trigger_processing'
    if relative in {'quorune/delayed_object_model.py','quorune/delayed_object_actions.py',
            'quorune/compiler/delayed_object_templates.py'}:return 'trigger_processing'
    if relative=='quorune/library_selection_knowledge_model.py':return 'search_target_and_choice'
    if relative in {'quorune/characteristic_query_boundary_model.py', 'quorune/resolution_characteristic_wire.py'}:
        return 'continuous_effects'
    if relative in {'quorune/rules/casting/mutate_costs.py','quorune/rules/mutate_resolution.py',
            'quorune/semantic_runtime/mutate_intent.py'}:return 'casting_activation_and_costs'
    if relative=='quorune/semantic_choices/mutate.py':return 'search_target_and_choice'
    if relative=='quorune/compiler/mutate_event_bindings.py':return 'trigger_processing'
    if relative in {'quorune/mutate_model.py','quorune/fixed_mana_model.py'}:return 'casting_activation_and_costs'
    if relative in {'quorune/trigger_participation_query_model.py','quorune/rules/trigger_participation_queries.py','quorune/rules/trigger_participation_runtime.py'}:return 'trigger_processing'
    if relative in {'quorune/library_selection_knowledge_model.py','quorune/reveal_until_library_selection_model.py','quorune/compiler/reveal_until_library_selection_templates.py','quorune/semantic_choices/reveal_until_library_selection.py','quorune/rules/reveal_until_library_selection_shapes.py','quorune/rules/reveal_until_reflexive.py'}:return 'search_target_and_choice'
    if relative == "quorune/public_library_piles_model.py":
        return "search_target_and_choice"
    if relative in {'quorune/rules/graveyard_return_choices.py', 'quorune/semantic_choices/graveyard_return.py'}:return 'search_target_and_choice'
    if relative == 'quorune/rules/chosen_color_events.py':return 'trigger_processing'
    if relative=='quorune/face_down_characteristics_model.py':return 'zones_and_object_identity'
    if relative=='quorune/commander_damage_identity_model.py':return 'commander_variant'
    if relative=='quorune/composition_commander_replacement_model.py':return 'commander_variant'
    if relative=='quorune/composition_zone_replacement_model.py':return 'zones_and_object_identity'
    if relative in {"quorune/life_total_setting_model.py", "quorune/life_payment_log_model.py"}:
        return "life_state"
    if relative in {'quorune/token_creation_batch_model.py','quorune/token_creation_events.py'}:return 'token_creation'
    if relative == "quorune/creature_token_definition_replacement.py": return "token_creation"
    if relative=='quorune/crime_model.py':return 'targeting'
    if relative=='quorune/composition_state_based_order.py':return 'state_based_actions'
    if relative in {'quorune/composition_batch_order_model.py','quorune/composition_departure_batch.py'}:return 'zones_and_object_identity'
    if relative=='quorune/face_down_copy.py':return 'token_creation'
    if relative in {'quorune/transform_order_model.py','quorune/transform_timestamp_order.py'}:return 'day_night_and_transform'
    if relative=='quorune/decision_completion.py':return 'turn_priority_and_decisions'
    if relative=='quorune/transform_timestamp_model.py':return 'day_night_and_transform'
    if relative=='quorune/face_status_timestamp_model.py':return 'zones_and_object_identity'
    if relative=='quorune/composition_face_changes.py':return 'zones_and_object_identity'
    if relative in {'quorune/declared_cost_reductions.py','quorune/rules/casting/declared_cost_reductions.py'}:
        return 'casting_activation_and_costs'
    if relative=='quorune/copiable_static_instance.py':return 'continuous_effects'
    if relative in {'quorune/composition_characteristics.py','quorune/copiable_program_source.py'}:return 'continuous_effects'
    if relative=='quorune/composition_replacements.py':return 'zones_and_object_identity'
    if relative in {'quorune/composition_order_model.py','quorune/composition_ordering.py'}:return 'zones_and_object_identity'
    if relative in {'quorune/composition_departure.py','quorune/composition_departure_commit.py'}:return 'zones_and_object_identity'
    if relative=='quorune/game_object_store.py':return 'zones_and_object_identity'
    if relative in {'quorune/composition_storage.py','quorune/rules/composition_merge.py','quorune/rules/composition_faces.py',
            'quorune/rules/composition_face_up.py'}:return 'zones_and_object_identity'
    if relative in {'quorune/composition_snapshot.py','quorune/rules/composition_capture.py'}:return 'zones_and_object_identity'
    if relative in {
        'quorune/permanent_composition.py','quorune/meld_model.py','quorune/melded_composition.py',
        'quorune/meld_entry.py','quorune/meld_resolution.py','quorune/rules/meld_pair_shapes.py',
    }:return 'zones_and_object_identity'
    if relative=='quorune/source_entry_cast_information.py':return 'casting_activation_and_costs'
    if relative=='quorune/rules/entry_cast_information.py':return 'casting_activation_and_costs'
    if relative in {'quorune/expend_model.py','quorune/rules/casting/spell_mana_payments.py',
            'quorune/rules/resolving_cast_payments.py',
            'quorune/rules/casting/mana_spend_entry.py'}:return 'casting_activation_and_costs'
    if relative == 'quorune/characteristic_read_frames.py':return 'card_characteristics'
    if relative == 'quorune/rules/granted_characteristic_shapes.py':return 'continuous_effects'
    if relative in {'quorune/damage_prevention_permission.py', 'quorune/source_prevention.py', 'quorune/combat_prevention_draw_model.py'}:return 'damage'
    if relative in {"quorune/rules/loyalty_damage.py", "quorune/target_combat_damage_multiplier_model.py"}:
        return "damage"
    if relative=="quorune/designation_prevention.py":return "damage"
    if relative=="quorune/attached_prevention_model.py":return "damage"
    if relative=="quorune/attachment_information.py":return "attachments"
    if relative=='quorune/kicked_target_model.py':return 'search_target_and_choice'
    if relative=='quorune/kicked_target_replacement_model.py':return 'search_target_and_choice'
    if relative == 'quorune/conditional_recipient_model.py':
        return 'continuous_effects'
    if relative == 'quorune/public_zone_condition_model.py':
        return 'continuous_effects'
    if relative == 'quorune/conditional_free_cast_model.py':
        return 'casting_activation_and_costs'
    if relative == 'quorune/static_player_restriction_model.py':
        return 'casting_activation_and_costs'
    if relative in {'quorune/activation_x.py','quorune/activation_x_discard.py','quorune/rules/activation/x_costs.py',
            'quorune/activation_cost_modifiers.py','quorune/rules/activation/cost_modifiers.py',
            'quorune/rules/activation/pricing.py'}:
        return 'casting_activation_and_costs'
    if relative == "quorune/ability_line_normalization.py":
        return "activated_abilities"
    if relative == "quorune/copy_value_types.py":
        return "card_characteristics"
    if relative in {"quorune/counter_prevention.py", "quorune/damage_aftermath_preparation.py"}:
        return "damage"
    if relative == "quorune/keyword_prohibition.py":
        return "continuous_effects"
    if relative in {"quorune/opening_hand.py", "quorune/opening_hand_model.py",
                    "quorune/opening_reveal.py", "quorune/opening_reveal_model.py"}:
        return "turn_priority_and_decisions"
    if relative == "quorune/preparation.py":
        return "permanent_designations"
    if relative in {"quorune/rules/casting/targeted_costs.py", "quorune/rules/casting/waterbend_costs.py",
                    "quorune/rules/casting/public_conditions.py",
                    "quorune/rules/self_cost_turn_counts.py",
                    "quorune/rules/self_cost_public_counters.py",
                    "quorune/rules/self_cost_numeric_counts.py",
                    "quorune/rules/public_value_costs.py",
                    "quorune/rules/self_graveyard_discard.py",
                    "quorune/rules/waterbend_payments.py"}:
        return "casting_activation_and_costs"
    if relative in {"quorune/target_restrictions.py", "quorune/target_source.py", "quorune/rules/spell_owner_targets.py"}:
        return "target_legality"
    if relative == "quorune/untap_selection.py":
        return "untap_step"
    if relative == "quorune/zone_devour.py":
        return "zones_and_object_identity"
    if relative == "quorune/copied_aura_entry.py":
        return "semantic_runtime"
    if relative == "quorune/copied_token_aura_entry.py":
        return "token_creation"
    if relative.startswith("server/"):
        return "server_transport"
    if relative.startswith("quorune/semantic_runtime/"):
        return "semantic_runtime"
    if relative == "quorune/query_effect_amount_model.py":
        return "semantic_runtime"
    if relative.startswith("quorune/semantic_choices/"):
        return "semantic_choices"
    if relative.startswith("quorune/selection/"):
        return "search_target_and_choice"
    if relative in {"quorune/library_search_model.py", "quorune/cast_x_search_model.py", "quorune/stack_spell_copy_model.py"}:
        return "search_target_and_choice"
    if relative.startswith("quorune/effect_runtime/"):
        return "effect_runtime"
    if relative.startswith("quorune/card_overrides/"):
        return (
            "game_record_compatibility"
            if relative.endswith(("/__init__.py", "/game_record_v3.py"))
            else "reviewed_card_overrides"
        )
    if relative == "quorune/effect_contracts.py":
        return "effect_runtime"
    if relative.startswith("quorune/card_programs/"):
        return "card_programs"
    if relative.startswith("quorune/reusable_pieces/"):
        return "reusable_piece_inventory"
    if relative.startswith("quorune/compiler/"):
        return "oracle_compiler"
    if relative == "quorune/maximum_hand_size.py":
        return "turn_priority_and_decisions"
    if relative == "quorune/rules/source_references.py":
        return "oracle_compiler"
    if relative in {
        "quorune/casting_cost_host.py",
        "quorune/cast_cost_modifiers.py",
        "quorune/cast_lifecycles.py",
        "quorune/adventure.py",
        "quorune/omen.py",
        "quorune/spree_model.py",
        "quorune/entwine_model.py",
        "quorune/emerge_model.py",
        "quorune/disturb_model.py",
        "quorune/replicate.py",
        "quorune/conspire.py",
        "quorune/repeated_mana_costs.py",
        "quorune/replicate_model.py",
        "quorune/conspire_model.py",
        "quorune/overload_model.py",
        "quorune/spell_text_variants.py",
        "quorune/cleave_model.py",
        "quorune/awaken_model.py",
        "quorune/target_clause_binding.py",
        "quorune/self_graveyard_exile_model.py",
        "quorune/combat_entry_activations.py",
        "quorune/compiled_cast_lifecycles.py",
        "quorune/self_cast_reductions.py",
        "quorune/casualty.py",
        "quorune/casualty_model.py",
        "quorune/power_sacrifice_model.py",
    }:
        return "casting_activation_and_costs"
    if relative in {
        "quorune/compiled_morph.py",
        "quorune/morph.py",
        "quorune/rules/morph_actions.py",
        "quorune/nonmana_morph_model.py",
        "quorune/rules/nonmana_morph_costs.py",
    }:
        return "face_down_cards"
    if relative in {
        "quorune/compiled_kicker.py",
        "quorune/kicker.py",
        "quorune/paired_kicker.py",
        "quorune/nonmana_kicker.py",
    }:
        return "casting_kicker"
    if relative in {
        "quorune/bestow.py",
        "quorune/compiled_bestow.py",
    } or relative in {
        "quorune/compiler/bestow_nodes.py",
        "quorune/semantic_runtime/bestow.py",
    }:
        return "casting_bestow"
    if relative in {
        "quorune/flashback.py",
        "quorune/compiled_flashback.py",
        "quorune/compiler/flashback_nodes.py",
        "quorune/semantic_runtime/flashback.py",
    }:
        return "casting_flashback"
    if relative in {"quorune/defender_permission.py", "quorune/rules/defender_permission_effect.py", "quorune/as_unblocked.py", "quorune/as_unblocked_rule.py", "quorune/rules/as_unblocked_effect.py", "quorune/toughness_assignment.py", "quorune/toughness_assignment_model.py", "quorune/toughness_assignment_rule.py", "quorune/rules/toughness_assignment_effect.py"}:
        return "combat_declaration"
    if relative in {'quorune/blocking_requirement_model.py','quorune/rules/blocking_requirements.py','quorune/rules/provoke_shapes.py',
            'quorune/temporary_all_blocker_model.py','quorune/rules/all_blocker_requirements.py','quorune/rules/temporary_all_blockers.py'}:
        return 'combat_declaration'
    if relative in {"quorune/power_up.py", "quorune/power_up_model.py"}:
        return "activated_abilities"
    if relative == 'quorune/rules/reconfigure.py':
        return 'attachments'
    if relative == 'quorune/attachment_duration.py':
        return 'continuous_effects'
    if relative == 'quorune/spell_mana_counts.py':
        return 'mana_rules'
    if relative == 'quorune/spell_mana_conditions.py':
        return 'semantic_choices'
    if relative in {'quorune/rules/paid_mana_resolution.py','quorune/target_controller_information.py','quorune/target_controller_reference.py',
            'quorune/rules/event_spell_copy.py','quorune/rules/event_spell_copy_source.py','quorune/event_spell_copy_model.py'}:
        return 'targets_and_choices'
    if relative == 'quorune/rules/paid_color_entry.py':
        return 'counter_placement'
    if relative.startswith("quorune/rules/"):
        return "rules_capabilities"
    if relative.startswith("quorune/aura/"):
        return "aura_rules"
    if relative in {
        "quorune/ability_fragment_host.py",
        "quorune/all_colors.py",
        "quorune/off_battlefield_creatures.py",
        "quorune/ability_fragments.py",
        "quorune/protection_attachment_exceptions.py",
        "quorune/characteristic_fragments.py",
        "quorune/characteristic_fragment_models.py",
        "quorune/characteristic_quantity_spec.py",
        "quorune/public_zone_quantity_model.py",
        "quorune/compiled_ability_fragments.py",
        "quorune/static_component_scope.py",
    }:
        return "ability_fragments"
    if relative in {
        "quorune/activation_condition_model.py",
        "quorune/activation_cost_choice.py",
        "quorune/activation_restriction_composition.py",
        "quorune/boast.py",
        "quorune/activated_ability_descriptor.py",
        "quorune/compiled_activated_abilities.py",
        "quorune/counter_keyword_abilities.py",
        "quorune/class_levels.py",
        "quorune/crew.py",
        "quorune/saddle.py",
        "quorune/cycling_abilities.py",
        "quorune/transmute.py",
        "quorune/station.py",
    }:
        return "activated_abilities"
    if relative == "quorune/unearth.py":
        return "graveyard_actions"
    if relative in {"quorune/self_zone_move.py", "quorune/emblems.py", "quorune/emblem_program_model.py", "quorune/emblem_programs.py"}:
        return "zones_and_object_identity"
    if relative == "quorune/connive.py":
        return "semantic_choices"
    if relative == "quorune/goad_instruction.py":
        return "combat_declaration"
    if relative in {"quorune/hand_entry_queries.py", "quorune/hand_entry_move.py"}:
        return "zones_and_object_identity"
    if relative in {"quorune/whole_hand_discard.py", "quorune/whole_hand_discard_model.py", "quorune/random_discard.py"}:
        return "zones_and_object_identity"
    if relative in {
        "quorune/hideaway_model.py",
        "quorune/impulse_access.py",
        "quorune/impulse_access_model.py",
        "quorune/private_opponent_library_cast_model.py",
        "quorune/rules/hideaway_library.py",
        "quorune/rules/hideaway_play.py",
        "quorune/semantic_choices/hideaway_play.py",
        "quorune/milling.py",
    }:
        return "zones_and_object_identity"
    if relative in {
        "quorune/entry_state_conditions.py",
        "quorune/entry_state_metrics.py",
    }:
        return "zones_and_object_identity"
    if relative in {
        "quorune/cast_timing.py",
        "quorune/compiled_cast_timing.py",
    }:
        return "cast_timing"
    if relative == "quorune/enchant_spec.py":
        return "aura_rules"
    if relative in {
        "quorune/bloodthirst.py",
        "quorune/day_night_model.py",
        "quorune/spell_history_transform_model.py",
        "quorune/read_ahead.py",
        "quorune/riot.py",
        "quorune/unleash.py",
    }:
        return "keyword_abilities"
    if relative == "quorune/protection.py":
        return "protection"
    if relative.startswith("quorune/drawing/"):
        return "drawing"
    if relative.startswith("quorune/replacement/"):
        return "replacement_effects"
    if relative in {
        "quorune/commander.py",
        "quorune/commander_pairing.py",
        "quorune/commander_pairing_model.py",
    }:
        return "commander_variant"
    if relative in {
        "quorune/attack_transition_engine_adapter.py",
        "quorune/attack_transition_model.py",
        "quorune/attack_transition_resolution.py",
        "quorune/block_transition_engine_adapter.py",
        "quorune/block_transitions.py",
        "quorune/mentor.py",
    }:
        return "combat_transitions"
    if relative in {
        "quorune/damage_modifier_state.py",
        "quorune/prevention_recipient_sets.py",
        "quorune/damage_source.py",
        "quorune/creature_power_damage_model.py",
        "quorune/prevention_triggers.py",
        "quorune/replacement/immutable.py",
    }:
        return "damage"
    if relative in {
        "quorune/counter_names.py",
        "quorune/counter_permission.py",
        "quorune/counter_permission_events.py",
        "quorune/counter_removal.py",
        "quorune/counter_state.py",
        "quorune/counter_removal_events.py",
    }:
        return "counter_state"
    if relative == "quorune/counter_maximums.py":
        return "state_based_actions"
    if relative in {
        "quorune/attachment_references.py",
        "quorune/attachments.py",
    }:
        return "attachments"
    if relative in {
        "quorune/life_change.py",
        "quorune/life_state.py",
        "quorune/life_gain_permission.py",
    }:
        return "life_state"
    if relative in {
        "quorune/delayed_triggers.py",
        "quorune/cascade.py",
        "quorune/player_result_events.py",
        "quorune/trigger_batches.py",
        "quorune/trigger_discovery.py",
        "quorune/trigger_participation.py",
        "quorune/trigger_processing.py",
        "quorune/trigger_targeting.py",
        "quorune/spell_copy_engine_adapter.py",
    }:
        return "trigger_processing"
    if relative in {"quorune/public_tap_state_sets.py", "quorune/tap_state.py"}:
        return "tap_state_effects"
    if relative in {
        "quorune/declaration_rule_effects.py",
        "quorune/counter_bound_attack_model.py",
        "quorune/dynamic_characteristics.py",
        "quorune/public_zone_quantities.py",
        "quorune/devotion.py",
        "quorune/characteristic_evaluation_host.py",
        "quorune/static_component_participation.py",
        "quorune/public_quantity_reductions.py",
        "quorune/recipient_modifier_model.py",
        "quorune/mana_symbol_counts.py",
        "quorune/shared_creature_type_model.py",
        "quorune/continuous_stat_operations.py",
        "quorune/public_characteristic_aggregates.py",
        "quorune/live_battlefield_quantities.py",
        "quorune/event_counter_reference.py",
        "quorune/control_effects.py",
        "quorune/source_continuity.py",
        "quorune/source_tap_effect.py",
        "quorune/source_untap_rule_model.py",
        "quorune/sacrifice_prohibition_model.py",
        "quorune/leveler_bands.py",
        "quorune/zone_object_keyword_model.py",
        "quorune/zone_object_keyword_grants.py",
        "quorune/zone_object_subtype_grants.py",
    }:
        return "continuous_effects"
    if relative == "quorune/creature_subtypes.py":
        return "card_characteristics"
    if relative in {
        "quorune/activation_mana_cost.py",
        "quorune/cost_payments.py",
        "quorune/mana_followup.py",
        "quorune/mana_spending_model.py",
        "quorune/land_mana_potential.py",
        "quorune/mana.py",
        "quorune/mana_planning.py",
        "quorune/mana_activation.py",
        "quorune/mana_provenance.py",
        "quorune/mana_restrictions.py",
        "quorune/mana_spend_rules.py",
        "quorune/color_set_mana_abilities.py",
        "quorune/fixed_mana_abilities.py",
        "quorune/fixed_mana_abilities_modes.py",
        "quorune/fixed_mana_abilities_spec.py",
        "quorune/fixed_mana_spend_templates.py",
        "quorune/intrinsic_basic_land_mana.py",
        "quorune/intrinsic_land_abilities.py",
        "quorune/public_quantity_mana_abilities.py",
        "quorune/public_quantity_mana_runtime.py",
        "quorune/public_quantity_mana_model.py",
        "quorune/resolution_mana_model.py",
        "quorune/chosen_color_mana_model.py",
        "quorune/land_play_mana_model.py",
        "quorune/artifact_hand_mana_model.py",
        "quorune/chosen_color_mana_abilities.py",
        "quorune/chosen_color_mana_runtime.py",
        "quorune/mana_ability_runtime.py",
        "quorune/mana_source_discovery.py",
        "quorune/mana_mode_effects.py",
        "quorune/mana_payment_continuations.py",
        "quorune/mana_undo.py",
        "quorune/triggered_mana.py",
        "quorune/triggered_mana_model.py",
        "quorune/semantic_runtime/color_set_mana_abilities.py",
    }:
        return "mana_rules"
    if relative in {
        "quorune/affected_permanents.py",
        "quorune/object_predicate.py",
        "quorune/object_query.py",
        "quorune/object_query_union.py",
    }:
        return "object_query"
    if relative == "quorune/state_planner.py":
        return "state_change_planning"
    if relative in {
        "quorune/saga_lifecycle.py",
        "quorune/state_based_actions.py",
    }:
        return "state_based_actions"
    if relative in {
        "quorune/amass.py",
        "quorune/counter_placement.py",
        "quorune/counter_placement_events.py",
        "quorune/counter_placement_event_model.py",
        "quorune/counter_transition_model.py",
        "quorune/counter_doubling.py",
        "quorune/counter_placement_sets.py",
        "quorune/keyword_counters.py",
        "quorune/entry_counter_coordination.py",
        "quorune/entry_counters.py",
        "quorune/entry_keyword_grants.py",
        "quorune/entry_results.py",
        "quorune/tribute_entry_results.py",
        "quorune/entry_counter_model.py",
        "quorune/tribute_model.py",
        "quorune/evolve.py",
        "quorune/fixed_keyword_entry_counters.py",
        "quorune/modular.py",
        "quorune/renown.py",
        "quorune/death_return.py",
        "quorune/saga_progression.py",
        "quorune/turn_counter_coordination.py",
    }:
        return "counter_placement"
    if relative == "quorune/cumulative_upkeep.py":
        return "cumulative_upkeep"
    if relative in {
        "quorune/control_history.py",
        "quorune/echo.py",
    }:
        return "echo"
    if relative in {
        "quorune/destruction.py",
        "quorune/destruction_sets.py",
        "quorune/state_based_execution.py",
        "quorune/destruction_replacement_options.py",
        "quorune/destruction_replacement_adapter.py",
        "quorune/destruction_replacement_planning.py",
        "quorune/state_based_replacement_coordination.py",
        "quorune/umbra_armor.py",
        "quorune/umbra_armor_model.py",
    }:
        return "destruction"
    if relative == "quorune/regeneration.py":
        return "regeneration"
    if relative in {
        "quorune/announced_damage.py",
        "quorune/damage.py",
        "quorune/excess_damage.py",
        "quorune/damage_received_events.py",
        "quorune/received_damage_model.py",
        "quorune/creature_power_damage.py",
        "quorune/damage_prevention.py",
        "quorune/damage_prevention_aftermath.py",
        "quorune/damage_prevention_creation.py",
        "quorune/rules/combat_prevention_tokens.py",
        "quorune/damage_transaction.py",
        "quorune/damage_values.py",
        "quorune/damage_results.py",
        "quorune/deathtouch.py",
    }:
        return "damage"
    if relative.startswith("quorune/combat_damage_") or relative in {
        "quorune/combat_relationship_state.py",
        "quorune/combat_removal.py",
    }:
        return "combat_damage"
    if relative in {
        "quorune/fixed_token_production.py",
        "quorune/created_token_counter_model.py",
        "quorune/standard_token_abilities.py",
        "quorune/token_copy_faces.py",
        "quorune/token_creation.py",
    }:
        return "token_creation"
    if relative == "quorune/return_to_hand.py":
        return "return_to_hand"
    if relative == "quorune/permanent_exile.py":
        return "permanent_exile"
    if relative in {
        "quorune/commander_zones.py",
        "quorune/public_zone_moves.py",
        "quorune/public_zone_moves_resolution.py",
        "quorune/public_zone_moves_stack_exile.py",
        "quorune/linked_exile_return.py",
        "quorune/conditional_exile_model.py",
        "quorune/conditional_exile_return.py",
        "quorune/linked_ability_exile_model.py",
        "quorune/linked_ability_exile_state.py",
    }:
        return "zones_and_object_identity"
    if relative in {"quorune/permanent_designations.py", "quorune/champion_model.py", "quorune/champion_state.py", "quorune/soulbond_model.py", "quorune/soulbond_state.py", "quorune/ring_model.py", "quorune/ring_state.py", "quorune/ring_effects.py", "quorune/ring_triggers.py", "quorune/ring_delays.py"}:
        return "permanent_designations"
    if relative in {
        "quorune/zone_object_state.py",
        "quorune/zone_transition_journal.py",
        "quorune/zone_transition_model.py",
        "quorune/zone_transitions.py",
    }:
        return "zones_and_object_identity"
    if relative in {
        "quorune/day_night.py",
        "quorune/permanent_transform.py",
        "quorune/spell_history_transform.py",
    }:
        return "day_night_and_transform"
    if relative in {
        "quorune/compensated_turn_control.py",
        "quorune/turn_priority_model.py",
        "quorune/turn_priority_owner.py",
        "quorune/turn_step_owner.py",
        "quorune/additional_end_step_model.py",
        "quorune/turn_skip_model.py",
        "quorune/extra_combat_model.py",
        "quorune/mandatory_loop_model.py",
        "quorune/turn_skip_replacements.py",
    }:
        return "turn_priority_and_decisions"
    if relative in {
        "quorune/phasing.py",
        "quorune/phasing_model.py",
        "quorune/untap_step.py",
        "quorune/untap_step_coordination.py",
    }:
        return "untap_step"
    if relative == "quorune/optional_untap.py":
        return "untap_step"
    if relative in {
        "quorune/stack_counter.py",
        "quorune/stack_resolution.py",
        "quorune/stack_resolution_inputs.py",
    }:
        return "stack_counter"
    if relative in {
        "quorune/relative_power_target.py",
        "quorune/target_protection.py",
        "quorune/target_protection_engine_adapter.py",
        "quorune/target_characteristics.py",
        "quorune/target_forms.py",
        "quorune/target_cardinality.py",
        "quorune/target_history.py",
        "quorune/target_numeric.py",
        "quorune/target_predicates.py",
        "quorune/targets.py",
        "quorune/qualified_hexproof.py",
    }:
        return "targeting"
    if relative == "quorune/replacement_decisions.py":
        return "replacement_effects"
    if relative in {
        "quorune/rules_scheduler.py",
        "quorune/work_selection.py",
        "quorune/work_selection_candidates.py",
        "quorune/work_selection_policy.py",
        "quorune/work_selection_bundles.py",
        "quorune/work_selection_common.py",
        "quorune/frontier_storage.py",
        "quorune/work_selection_evidence.py",
        "quorune/work_selection_history_metrics.py",
        "quorune/work_selection_measurement.py",
    }:
        return "rules_governance"
    if relative in {
        "quorune/record.py",
        "quorune/record_checkpoint.py",
        "quorune/record_privacy.py",
        "quorune/record_trust.py",
    }:
        return "game_record"
    return f"legacy_{layer}"


def build_classifications() -> dict[str, Any]:
    source, _paths, analyses = analyze_production()
    policy = read_json(POLICY)
    mutable = set(policy["game_state_access"]["mutable_owners"])
    readers = set(policy["game_state_access"]["read_only_consumers"])
    protected_rules_modules = set(policy["protected_rules_modules"])
    model = policy["game_state_access"]["model_definition"]
    modules = []
    for relative in sorted(analyses):
        layer = _layer(relative, protected_rules_modules)
        allowed_dependencies = list(ALLOWED_DEPENDENCIES[layer])
        if relative in {
            "quorune/commander.py",
            "quorune/commander_pairing.py",
            "quorune/engine.py",
            "quorune/mana.py",
            "quorune/rules_corpus.py",
        } and "adapter" not in allowed_dependencies:
            allowed_dependencies.append("adapter")
            allowed_dependencies.sort()
        # Scoped PR #616 (ADR 0180) integration layer allowances — retire as
        # callers decouple from carddb/rules/application helpers.
        _pr616_layer_allowances = {
            "quorune/battlefield_mana_value_query.py": ("rules",),
            "quorune/cast_cost_modifiers.py": ("rules",),
            "quorune/characteristic_evaluation_host.py": ("adapter",),
            "quorune/composition_batch_order_model.py": ("rules",),
            "quorune/composition_face_changes.py": ("adapter",),
            "quorune/continuous_effects.py": ("adapter",),
            "quorune/copy_value_types.py": ("rules",),
            "quorune/creature_power_damage_model.py": ("rules",),
            "quorune/damage_source.py": ("rules",),
            "quorune/declared_cost_conditions.py": ("rules",),
            "quorune/designated_construction.py": ("adapter", "rules", "semantics"),
            "quorune/dungeon_runtime.py": ("adapter",),
            "quorune/entity_models.py": ("rules",),
            "quorune/entry_designations.py": ("rules", "semantics"),
            "quorune/entry_x_amount_model.py": ("rules",),
            "quorune/evolve.py": ("rules", "semantics"),
            "quorune/extra_combat_model.py": ("rules",),
            "quorune/face_down_characteristics_model.py": ("rules",),
            "quorune/fractional_quantity_model.py": ("rules",),
            "quorune/library_search_control.py": ("rules", "semantics"),
            "quorune/library_search_model.py": ("adapter", "rules"),
            "quorune/library_search_selectors.py": ("adapter", "rules"),
            "quorune/life_total_setting_model.py": ("rules",),
            "quorune/mana_value_filter.py": ("rules",),
            "quorune/model.py": ("rules",),
            "quorune/modular.py": ("semantics",),
            "quorune/recipient_modifier_model.py": ("semantics",),
            "quorune/rules/action_catalog.py": ("adapter",),
            "quorune/rules/activated_companion.py": ("adapter",),
            "quorune/sacrifice_prohibition_model.py": ("semantics",),
            "quorune/rules/attractions.py": ("adapter",),
            "quorune/rules/composition_faces.py": ("adapter",),
            "quorune/rules/qualified_library_search.py": ("adapter",),
            "quorune/rules/variant_setup.py": ("adapter", "application"),
            "quorune/selection/mana_value_search.py": ("adapter",),
            "quorune/semantic_choices/clash.py": ("application",),
            "quorune/semantic_choices/scry.py": ("application",),
            "quorune/stack_spell_targeting.py": ("rules",),
            "quorune/stack_target_change_model.py": ("rules",),
            "quorune/third_quantity_model.py": ("rules",),
            "quorune/token_copy_faces.py": ("adapter",),
            "quorune/token_creation_identity.py": ("adapter",),
            "quorune/trigger_batches.py": ("rules",),
            "quorune/turn_counter_coordination.py": ("application",),
            "quorune/turn_history_model.py": ("rules",),
            "quorune/turn_priority_model.py": ("rules",),
            "quorune/turn_skip_model.py": ("rules",),
            "quorune/zone_object_state.py": ("adapter",),
        }
        extra_layers = _pr616_layer_allowances.get(relative, ())
        if extra_layers:
            allowed_dependencies = sorted(set(allowed_dependencies) | set(extra_layers))
        access = (
            "mutable_owner"
            if relative in mutable
            else "read_only"
            if relative in readers
            else "model_definition"
            if relative == model
            else "none"
        )
        modules.append(
            {
                "file": relative,
                "layer": layer,
                "owning_subsystem": _owner(relative, layer),
                "allowed_dependency_layers": allowed_dependencies,
                "game_state_access": access,
                "card_specificity_policy": (
                    "explicit_card_override"
                    if relative.startswith("quorune/card_overrides/")
                    else "generic_no_growth"
                ),
                "visibility_sensitivity": (
                    "principal_scoped"
                    if any(
                        marker in relative
                        for marker in (
                            "projection",
                            "match_hand_display",
                            "game_response_time",
                            "decision_bookmark_boundary",
                            "pilot",
                            "session",
                            "action_explanations",
                            "server/",
                        )
                    )
                    else "authoritative_internal"
                ),
                "replay_participation": (
                    "authoritative"
                    if any(
                        marker in relative
                        for marker in (
                            "commander_pairing_model.py",
                            "attachment_references.py",
                            "attachments.py",
                            "attack_transition",
                            "block_transition",
                            "spell_copy_engine_adapter.py",
                            "beheld_exile_state.py",
                            "event_spell_copy",
                            "turn_creature_cast_draw_model.py",
                            "compensated_turn_control.py",
                            "rules/next_creature_cast_entry.py",
                            "spell_mana_payments.py",
                            "copied_aura_entry.py",
                            "ability_fragment_host.py",
                            "ability_fragments.py",
                            "characteristic_fragments.py",
                            "characteristic_evaluation_host.py",
                            "ability_resolution_ordinal.py",
                            "other_spell_history_model.py",
                            "static_component_participation.py",
                            "aura/",
                            "engine.py",
                            "enchant_spec.py",
                            "target_forms.py",
                            "session.py",
                            "semantics.py",
                            "self_cast_reductions.py",
                            "cast_cost_modifiers.py",
                            "next_spell_cost_model.py",
                            "next_spell_costs.py",
                            "graveyard_target_unions.py",
                            "cast_lifecycles.py",
                            "cast_origin_replacement.py",
                            "compiled_cast_lifecycles.py",
                            "card_programs/",
                            "semantic_runtime/",
                            "semantic_choices/",
                            "effect_runtime/",
                            "card_overrides/",
                            "effect_contracts.py",
                            "counter_placement.py",
                            "counter_doubling.py",
                            "counter_placement_events.py",
                            "counter_removal_events.py",
                            "counter_placement_sets.py",
                            "counter_maximums.py",
                            "counter_names.py",
                            "counter_removal.py",
                            "counter_state.py",
                            "controller_public_counter_amount.py",
                            "rad_counter_model.py",
                            "rad_counters.py",
                            "cumulative_upkeep.py",
                            "entry_counter",
                            "commander.py",
                            "combat_damage_",
                            "combat_relationship_state.py",
                            "combat_removal.py",
                            "combat_entry_activations.py",
                            "damage.py",
                            "damage_modifier_state.py",
                            "damage_prevention",
                            "damage_transaction.py",
                            "damage_results.py",
                            "death_return.py",
                            "day_night.py",
                            "declaration_rule_effects.py",
                            "sacrifice_prohibition_model.py",
                            "delayed_triggers.py",
                            "reflexive_trigger_model.py",
                            "reflexive_triggers.py",
                            "drawing/",
                            "dynamic_characteristics.py",
                            "life_change.py",
                            "life_state.py",
                            "leveler_bands.py",
                            "library_search_model.py",
                            "land_mana_potential.py",
                            "quorune/compiler/land_mana_potential_nodes.py",
                            "permanent_transform.py",
                            "mana_activation.py",
                            "mana_provenance.py",
                            "mana_mode_effects.py",
                            "mana_payment_continuations.py",
                            "mana_undo.py",
                            "object_predicate.py",
                            "object_query.py",
                            "query_effect_amount_model.py",
                            "permanent_exile.py",
                            "replacement/",
                            "return_to_hand.py",
                            "stack_counter.py",
                            "stack_resolution.py",
                            "state_planner.py",
                            "tap_state.py",
                            "token_creation.py",
                            "replacement_decisions.py",
                            "prevention_triggers.py",
                            "protection.py",
                            "compiled_ability_fragments.py",
                            "compiled_activated_abilities.py",
                            "crew.py",
                            "cycling_abilities.py",
                            "transmute.py",
                            "fixed_mana_abilities.py",
                            "public_quantity_mana",
                            "chosen_color_mana",
                            "whole_hand_discard",
                            "random_discard.py",
                            "intrinsic_basic_land_mana.py",
                            "intrinsic_land_abilities.py",
                            "impulse_access_model.py",
                            "mana_ability_runtime.py",
                            "trigger_targeting.py",
                            "untap_step",
                            "optional_untap.py",
                            "control_effects.py",
                            "source_continuity.py",
                            "quorune/compiler/counter_prevention_templates.py",
                            "quorune/compiler/keyword_prohibition_templates.py",
                            "quorune/compiler/untap_selection_templates.py",
                            "quorune/counter_prevention.py",
                            "quorune/damage_aftermath_preparation.py",
                            "quorune/keyword_prohibition.py",
                            "quorune/opening_hand.py",
                            "quorune/opening_hand_model.py",
                            "quorune/opening_reveal.py",
                            "quorune/opening_reveal_model.py",
                            "quorune/preparation.py",
                            "quorune/rules/activation/payment_commit.py",
                            "quorune/target_source.py",
                            "quorune/attachment_information.py",
                            "quorune/untap_selection.py",
                            "quorune/zone_devour.py",
                            "quorune/soulbond_model.py",
                            "quorune/ring_model.py",
                            "quorune/ring_state.py",
                            "quorune/ring_effects.py",
                            "quorune/ring_triggers.py",
                            "quorune/ring_delays.py",
                            "quorune/champion_model.py",
                            "quorune/champion_state.py",
                            "quorune/linked_ability_exile_model.py",
                            "quorune/linked_ability_exile_state.py",
                            "quorune/soulbond_state.py",
                            "spell_history_transform.py",
                        )
                    )
                    or relative in {
                        "quorune/controller_creature_keyword_absence.py",
                        "quorune/death_keyword_absence.py",
                        "quorune/extra_combat_model.py",
                        "quorune/next_player_untap_model.py",
                        "quorune/record.py",
                        "quorune/record_checkpoint.py",
                        "quorune/record_trust.py",
                        "quorune/rules/multikicker_target_shapes.py",
                        "quorune/rules/token_creation_reflexive.py",
                        "quorune/rules/sacrifice_battlefield_return.py",
                        "quorune/unattachment_triggers.py",
                    }
                    else "none"
                ),
            }
        )
    payload = {
        "schema_version": 1,
        "classification_policy": "default_deny_exact_production_python_v1",
        "modules": modules,
    }
    payload["fingerprint"] = _hash(payload)
    return payload


def _text(value: dict[str, Any]) -> str:
    return json.dumps(value, indent=2, sort_keys=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    expected = _text(build_classifications())
    if args.write:
        OUTPUT.write_text(expected, encoding="utf-8", newline="\n")
        return 0
    actual = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
    if actual != expected:
        print(
            "platform/module-classifications.json is stale; run "
            "python scripts/update_module_classifications.py --write",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
