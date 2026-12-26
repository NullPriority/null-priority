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


def _expand_exact_groups(groups: dict[str, tuple[str, ...]]) -> dict[str, str]:
    table: dict[str, str] = {}
    for value, paths in groups.items():
        for path in paths:
            table[path] = value
    return table


# Ordered _layer() rule tables (precedence: exact pre-protected -> early prefix
# -> protected_rules_modules -> rules prefix -> exact post-protected -> "application").
# Note: entries duplicated/shadowed in the legacy if-chain (e.g. ability_fragments.py,
# counter_snapshot.py, creature_subtypes.py, enchant_spec.py as "domain" and
# card_overrides/shortcuts.py as "semantics") are preserved at their winning rule.
_LAYER_PRE_PROTECTED_GROUPS: dict[str, tuple[str, ...]] = {
    "adapter": (
        "quorune/carddb.py", "quorune/decision_completion.py", "quorune/deck.py",
        "quorune/deck_imports.py", "quorune/profiles.py",
    ),
    "domain": (
        "quorune/ability_fragment_primitives.py", "quorune/ability_fragments.py",
        "quorune/ability_line_normalization.py", "quorune/ability_resolution_ordinal.py",
        "quorune/ability_source_information.py", "quorune/activated_ability_descriptor.py",
        "quorune/activation_cost_modifiers.py", "quorune/activation_paid_characteristic_model.py",
        "quorune/activation_target_values.py", "quorune/additional_beginning_model.py",
        "quorune/additional_cost_vocabulary.py", "quorune/additional_end_step_model.py",
        "quorune/all_colors.py", "quorune/all_player_turn_rule_model.py",
        "quorune/alternative_discard_model.py", "quorune/apnap_object_payment.py",
        "quorune/as_unblocked.py", "quorune/as_unblocked_rule.py", "quorune/attachment_duration.py",
        "quorune/attachment_source_return_model.py", "quorune/attack_batch_model.py",
        "quorune/attack_history_quantity.py", "quorune/attack_recipient_model.py",
        "quorune/attacking_opponent_model.py", "quorune/awaken_model.py",
        "quorune/banding_model.py", "quorune/bargain_model.py", "quorune/basic_land_types.py",
        "quorune/basic_type_addition_model.py", "quorune/basic_type_setting_model.py",
        "quorune/battle_cry_resolution_model.py", "quorune/battlefield_mana_value_query.py",
        "quorune/block_as_though_model.py", "quorune/block_capacity_model.py",
        "quorune/block_capacity_rule_model.py", "quorune/block_characteristic_model.py",
        "quorune/blocking_requirement_model.py", "quorune/bloodthirst.py",
        "quorune/bound_declaration_model.py", "quorune/card_printing.py",
        "quorune/cast_cost_modifiers.py", "quorune/cast_event_amounts.py",
        "quorune/cast_event_type_model.py", "quorune/cast_face_offers.py",
        "quorune/cast_origin_replacement.py", "quorune/cast_source_placement_model.py",
        "quorune/cast_x_search_model.py", "quorune/casualty_model.py",
        "quorune/characteristic_fragment_models.py", "quorune/characteristic_fragments.py",
        "quorune/characteristic_quantity_spec.py", "quorune/characteristic_query_boundary_model.py",
        "quorune/chosen_attack_turn_model.py", "quorune/chosen_counter_removal_model.py",
        "quorune/cipher_model.py", "quorune/city_blessing_model.py", "quorune/cleave_model.py",
        "quorune/colored_hand_reveal_model.py", "quorune/combat_damage_library_exile.py",
        "quorune/combat_prevention_draw_model.py", "quorune/commander_cast_count_model.py",
        "quorune/commander_damage_identity_model.py", "quorune/commander_learn_model.py",
        "quorune/commander_pairing_model.py", "quorune/committed_land_search_model.py",
        "quorune/compensated_turn_control.py", "quorune/composition_batch_order_model.py",
        "quorune/composition_commander_replacement_model.py", "quorune/composition_departure.py",
        "quorune/composition_order_model.py", "quorune/composition_snapshot.py",
        "quorune/composition_storage.py", "quorune/composition_zone_replacement_model.py",
        "quorune/conditional_copy_model.py", "quorune/conditional_free_cast_model.py",
        "quorune/conditional_recipient_model.py", "quorune/conditional_search_model.py",
        "quorune/conditional_target_preparation_model.py", "quorune/conspire_model.py",
        "quorune/continuous_conditions.py", "quorune/continuous_effect_model.py",
        "quorune/control_exchange_model.py", "quorune/controller_creature_keyword_absence.py",
        "quorune/copiable_program_source.py", "quorune/copiable_static_instance.py",
        "quorune/copy_value_types.py", "quorune/counter_bound_attack_model.py",
        "quorune/counter_maximums.py", "quorune/counter_names.py", "quorune/counter_permission.py",
        "quorune/counter_placement_event_model.py", "quorune/counter_snapshot.py",
        "quorune/created_token_cleanup_model.py", "quorune/creature_power_damage_model.py",
        "quorune/creature_subtypes.py", "quorune/crime_model.py",
        "quorune/cumulative_counter_upkeep.py", "quorune/cumulative_upkeep_specs.py",
        "quorune/current_life_effect_amount_model.py", "quorune/damage_death_exile_model.py",
        "quorune/damage_modifier_state.py", "quorune/damage_prevention_permission.py",
        "quorune/damage_prevention_scope.py", "quorune/damage_recipient_model.py",
        "quorune/damage_recipient_types.py", "quorune/damage_scope_facts.py",
        "quorune/damage_source.py", "quorune/day_night_model.py",
        "quorune/death_cast_permission_model.py", "quorune/death_history_name_model.py",
        "quorune/death_keyword_absence.py", "quorune/death_return.py",
        "quorune/deck_copy_limits.py", "quorune/declaration_fragments.py",
        "quorune/declaration_rule_effects.py", "quorune/declare_attack_cast_model.py",
        "quorune/declared_cast_cost_model.py", "quorune/declared_cost_conditions.py",
        "quorune/declared_cost_reductions.py", "quorune/defender_permission.py",
        "quorune/defending_player_library_exile.py", "quorune/delayed_combat_draw_model.py",
        "quorune/delayed_object_model.py", "quorune/departure_grant.py",
        "quorune/designated_construction.py", "quorune/designation_event_model.py",
        "quorune/devour.py", "quorune/discard_effect_origin.py", "quorune/discard_result_model.py",
        "quorune/draw_redirect_model.py", "quorune/dungeon_catalog.py",
        "quorune/dungeon_progress.py", "quorune/earthbend_model.py",
        "quorune/enchant_public_state_model.py", "quorune/enchant_spec.py",
        "quorune/enchanted_player_model.py", "quorune/end_combat_counterpart_model.py",
        "quorune/enlist_model.py", "quorune/entity_models.py",
        "quorune/entry_control_exchange_model.py", "quorune/entry_counter_model.py",
        "quorune/entry_designations.py", "quorune/entry_reveal.py", "quorune/entry_type_scopes.py",
        "quorune/entry_x_amount_model.py", "quorune/event_damage_source_model.py",
        "quorune/event_player_modifier_model.py", "quorune/event_player_result_values.py",
        "quorune/event_spell_copy_model.py", "quorune/evolve.py", "quorune/exert_model.py",
        "quorune/expend_model.py", "quorune/explore_action_model.py",
        "quorune/external_entry_counter_model.py", "quorune/external_entry_state_model.py",
        "quorune/extra_combat_model.py", "quorune/face_down_characteristics_model.py",
        "quorune/face_status_timestamp_model.py", "quorune/face_up_effect_model.py",
        "quorune/fixed_blocker_restrictions.py", "quorune/fixed_counter_movement_model.py",
        "quorune/fixed_damage_role_model.py", "quorune/fixed_dual_damage_model.py",
        "quorune/fixed_hand_putback_model.py", "quorune/fixed_keyword_entry_counters.py",
        "quorune/fixed_mana_model.py", "quorune/fixed_mana_results.py",
        "quorune/fixed_token_production.py", "quorune/forecast_model.py",
        "quorune/foretold_spell_condition_model.py", "quorune/fractional_life_payment_model.py",
        "quorune/fractional_quantity_model.py", "quorune/game_hand_size_model.py",
        "quorune/gift_card_model.py", "quorune/granted_activation_model.py",
        "quorune/graveyard_arrival_order_model.py", "quorune/graveyard_card_result_model.py",
        "quorune/graveyard_cast_reanimation_copy.py", "quorune/graveyard_exile_branches_model.py",
        "quorune/graveyard_exile_model.py", "quorune/graveyard_exile_result_model.py",
        "quorune/graveyard_recycling_model.py", "quorune/hand_library_redraw_model.py",
        "quorune/impending_model.py", "quorune/increment_model.py", "quorune/initiative_model.py",
        "quorune/keyword_capability_model.py", "quorune/keyword_sacrifice_cost_model.py",
        "quorune/kicked_target_model.py", "quorune/kicked_target_replacement_model.py",
        "quorune/land_entry_condition_model.py", "quorune/land_entry_library_exile_model.py",
        "quorune/land_exile_source_return_model.py", "quorune/landwalk_permission_model.py",
        "quorune/landwalk_vocabulary.py", "quorune/legend_rule_model.py",
        "quorune/leveler_bands.py", "quorune/library_bottom_result_model.py",
        "quorune/library_order_model.py", "quorune/library_search_control.py",
        "quorune/library_search_model.py", "quorune/library_search_selectors.py",
        "quorune/library_search_variants.py", "quorune/library_selection_knowledge_model.py",
        "quorune/life_gain_permission.py", "quorune/life_gain_watcher_model.py",
        "quorune/life_payment_log_model.py", "quorune/life_total_setting_model.py",
        "quorune/linked_departure_exile_model.py", "quorune/linked_exile_characteristic_model.py",
        "quorune/live_battlefield_quantity_model.py", "quorune/mana_restriction_model.py",
        "quorune/mana_source_counter_payment_model.py", "quorune/mana_spend_rules.py",
        "quorune/mana_spending_model.py", "quorune/mana_symbol_counts.py",
        "quorune/mana_value_filter.py", "quorune/mandatory_loop_model.py", "quorune/meld_model.py",
        "quorune/melded_composition.py", "quorune/model.py", "quorune/modular.py",
        "quorune/monarch_counter_doubling_condition.py", "quorune/multikicker_model.py",
        "quorune/mutate_model.py", "quorune/named_search_model.py", "quorune/native_rules.py",
        "quorune/next_cast_library_model.py", "quorune/next_creature_cast_entry_model.py",
        "quorune/next_draw_replacement_model.py", "quorune/next_player_untap_model.py",
        "quorune/next_spell_cost_model.py", "quorune/next_turn_attack_restriction_model.py",
        "quorune/next_turn_effect.py", "quorune/ninjutsu_reveal_version.py",
        "quorune/nonmana_morph_model.py", "quorune/object_predicate.py",
        "quorune/object_query_union.py", "quorune/off_battlefield_creatures.py",
        "quorune/offering_model.py", "quorune/opponent_library_exile_model.py",
        "quorune/opponent_library_top_model.py", "quorune/optional_sacrifice_stat_model.py",
        "quorune/optional_target_result_model.py", "quorune/ordered_incarnation_exclusion.py",
        "quorune/other_spell_history_model.py", "quorune/overload_model.py",
        "quorune/owner_control_model.py", "quorune/paid_activation_card_types.py",
        "quorune/paid_alternative_cast_model.py", "quorune/paid_discard_model.py",
        "quorune/paid_entry_copy_model.py", "quorune/paid_sacrifice_conditions.py",
        "quorune/paradigm_model.py", "quorune/per_player_query_life_spec.py",
        "quorune/permanent_composition.py", "quorune/permanent_event_state_model.py",
        "quorune/phasing_model.py", "quorune/player_maximum_model.py",
        "quorune/power_sacrifice_model.py", "quorune/power_up_model.py",
        "quorune/preparation_model.py", "quorune/prevention_recipient_sets.py",
        "quorune/prevention_triggers.py", "quorune/printed_mana_cost_model.py",
        "quorune/protected_attack_payment_model.py", "quorune/protection_attachment_exceptions.py",
        "quorune/prototype_model.py", "quorune/public_characteristic_aggregate_model.py",
        "quorune/public_history_query_model.py", "quorune/public_replacement_model.py",
        "quorune/public_zone_condition_model.py", "quorune/public_zone_quantity_model.py",
        "quorune/python_runtime.py", "quorune/qualified_attack_model.py",
        "quorune/qualified_entry_state_model.py", "quorune/qualified_hexproof.py",
        "quorune/qualified_library_search_model.py", "quorune/query_effect_amount_model.py",
        "quorune/rad_counter_model.py", "quorune/ravenous_model.py", "quorune/read_ahead.py",
        "quorune/received_damage_model.py", "quorune/recipient_control_model.py",
        "quorune/recipient_modifier_model.py", "quorune/reflexive_trigger_model.py",
        "quorune/renown.py", "quorune/repeated_mana_costs.py", "quorune/replacement/immutable.py",
        "quorune/replacement_shield_model.py", "quorune/replicate_model.py",
        "quorune/resolution_characteristic_wire.py", "quorune/resolution_conditions.py",
        "quorune/ring_model.py", "quorune/riot.py", "quorune/ripple_model.py",
        "quorune/rules/main_phase_combat_model.py", "quorune/sacrifice_prohibition_model.py",
        "quorune/sacrifice_union_model.py", "quorune/scalar_effect_amount_model.py",
        "quorune/sealed_journal.py", "quorune/search_allocation_model.py",
        "quorune/selected_graveyard_mill_count.py", "quorune/self_zone_move_followups.py",
        "quorune/shared_creature_type_model.py", "quorune/shared_type_doors.py",
        "quorune/soulbond_model.py", "quorune/source_block_defender_model.py",
        "quorune/source_block_pair_model.py", "quorune/source_continuity.py",
        "quorune/source_control_phase_in_model.py", "quorune/source_entry_cast_information.py",
        "quorune/source_self_entry_counter_model.py", "quorune/source_tap_effect.py",
        "quorune/source_untap_rule_model.py", "quorune/spell_cast_name_model.py",
        "quorune/spell_history_ordinal_model.py", "quorune/spell_history_transform_model.py",
        "quorune/spell_mana_conditions.py", "quorune/spell_mana_counts.py",
        "quorune/spell_resolution_name_codec.py", "quorune/spell_resolution_name_model.py",
        "quorune/spell_text_variants.py", "quorune/split_two_counter_target_amount.py",
        "quorune/stack_resolution_authority_model.py", "quorune/stack_resolution_inputs.py",
        "quorune/stack_spell_copy_model.py", "quorune/stack_spell_name_scan_model.py",
        "quorune/stack_spell_targeting.py", "quorune/stack_target_change_model.py",
        "quorune/state_based_legend_model.py", "quorune/state_trigger_model.py",
        "quorune/static_component_scope.py", "quorune/static_player_restriction_model.py",
        "quorune/station_symbol_model.py", "quorune/suspect_model.py",
        "quorune/target_cardinality.py", "quorune/target_clause_binding.py",
        "quorune/target_combat_damage_multiplier_model.py",
        "quorune/target_controller_reference.py", "quorune/target_cost_subject.py",
        "quorune/target_count_cost_model.py", "quorune/target_forms.py",
        "quorune/target_land_type_model.py", "quorune/target_library_inspection_model.py",
        "quorune/target_numeric.py", "quorune/target_player_query_amount_model.py",
        "quorune/target_replacement_model.py", "quorune/targeted_exile_land_entry.py",
        "quorune/targeted_graveyard_exile_model.py", "quorune/targeted_graveyard_outcome_model.py",
        "quorune/targeted_spell_costs.py", "quorune/temporary_all_blocker_model.py",
        "quorune/temporary_attack_requirement_model.py", "quorune/temporary_cast_rule_model.py",
        "quorune/third_quantity_model.py", "quorune/token_copy_recipient_model.py",
        "quorune/token_copy_value_model.py", "quorune/token_creation_batch_model.py",
        "quorune/toughness_assignment_model.py", "quorune/toughness_assignment_rule.py",
        "quorune/transaction_snapshot.py", "quorune/transform_timestamp_model.py",
        "quorune/tribute_model.py", "quorune/trigger_batches.py",
        "quorune/trigger_participation.py", "quorune/trigger_participation_query_model.py",
        "quorune/triggered_token_movement_model.py", "quorune/turn_creature_cast_draw_model.py",
        "quorune/turn_creature_target_prohibition_model.py", "quorune/turn_history_model.py",
        "quorune/turn_life_loss_amount_model.py", "quorune/turn_match_outcome_model.py",
        "quorune/turn_priority_model.py", "quorune/turn_skip_model.py",
        "quorune/type_subtype_vocabulary.py", "quorune/umbra_armor_model.py",
        "quorune/unblocked_attacker_model.py", "quorune/unleash.py",
        "quorune/untap_restraint_model.py", "quorune/untargeted_untap_model.py",
        "quorune/upkeep_hand_difference_model.py", "quorune/util.py", "quorune/value_codec.py",
        "quorune/version.py", "quorune/waterbend.py", "quorune/whole_hand_discard_model.py",
        "quorune/zone_object_qualifications.py",
    ),
    "rules": (
        "quorune/announced_counter_allocation.py", "quorune/announced_damage.py",
        "quorune/attached_defender.py", "quorune/attachment_destruction_model.py",
        "quorune/attachment_source_return.py", "quorune/attack_reselection.py",
        "quorune/battle_cry_resolution.py", "quorune/bounded_hand_cast_model.py",
        "quorune/cast_source_sacrifice_payment.py", "quorune/characteristic_read_frames.py",
        "quorune/command_sources.py", "quorune/commander_cast_copies.py",
        "quorune/commander_cast_counts.py", "quorune/composition_characteristics.py",
        "quorune/composition_departure_batch.py", "quorune/composition_departure_commit.py",
        "quorune/composition_face_changes.py", "quorune/composition_ordering.py",
        "quorune/composition_replacements.py", "quorune/composition_state_based_order.py",
        "quorune/conditional_search_placement.py", "quorune/continuous_native.py",
        "quorune/created_token_cleanup.py", "quorune/creature_token_definition_replacement.py",
        "quorune/cumulative_object_upkeep.py", "quorune/death_history_names.py",
        "quorune/declaration_condition_precedence.py",
        "quorune/declaration_restriction_block_rules.py",
        "quorune/declaration_restriction_evaluation.py", "quorune/dungeon_runtime.py",
        "quorune/earthbend.py", "quorune/escalate_mana_model.py", "quorune/escalate_tap_model.py",
        "quorune/exiled_target_library_search.py", "quorune/fixed_top_exile.py",
        "quorune/game_object_store.py", "quorune/graveyard_exile_token_model.py",
        "quorune/graveyard_target_unions.py", "quorune/hand_exile_evoke_model.py",
        "quorune/harmonize.py", "quorune/hideaway_model.py", "quorune/initiative_runtime.py",
        "quorune/kicked_modal.py", "quorune/linked_card_type.py",
        "quorune/linked_library_imprint_model.py", "quorune/mana_value_exile_model.py",
        "quorune/native_observer_interest.py", "quorune/next_spell_costs.py",
        "quorune/opponent_library_exile.py", "quorune/pawprint_modes.py",
        "quorune/per_player_life_damage_model.py", "quorune/per_player_query_damage_model.py",
        "quorune/per_player_query_life_model.py", "quorune/planar.py", "quorune/player_maximum.py",
        "quorune/private_hand_entry_model.py", "quorune/private_opponent_library_cast_model.py",
        "quorune/public_library_piles_model.py", "quorune/qualified_return_cost_model.py",
        "quorune/rad_counters.py", "quorune/recipient_counter_occurrences.py",
        "quorune/recover_model.py", "quorune/resolution_color_model.py",
        "quorune/resolving_cast_budget_model.py", "quorune/resolving_library_exile.py",
        "quorune/reveal_until_library_selection_model.py", "quorune/runtime_alias.py",
        "quorune/search_allocation.py", "quorune/shortcut_priority.py",
        "quorune/source_sacrifice_model.py", "quorune/spell_cast_names.py",
        "quorune/spell_caster_sacrifice_payment.py", "quorune/spell_resolution_names.py",
        "quorune/state_based_legend_choices.py", "quorune/target_permanent_shuffle_reveal_model.py",
        "quorune/targeted_graveyard_cast_model.py", "quorune/team.py",
        "quorune/temporary_graveyard_escape.py", "quorune/temporary_graveyard_flashback.py",
        "quorune/token_creation_events.py", "quorune/transform_order_model.py",
        "quorune/trigger_conditions.py", "quorune/triggered_mana.py",
        "quorune/triggered_mana_model.py", "quorune/unattachment_triggers.py",
        "quorune/variable_resolution_mana_model.py", "quorune/variant_setup.py",
        "quorune/zone_arrival_order.py",
    ),
    "semantics": (
        "quorune/ability_fragment_host.py", "quorune/card_program_faces.py",
        "quorune/carddb_characteristics.py", "quorune/compiled_ability_fragments.py",
        "quorune/compiled_activated_abilities.py", "quorune/compiled_bestow.py",
        "quorune/compiled_cast_costs.py", "quorune/compiled_cast_lifecycles.py",
        "quorune/compiled_cast_timing.py", "quorune/compiled_flashback.py",
        "quorune/compiled_kicker.py", "quorune/compiled_madness.py", "quorune/compiled_morph.py",
        "quorune/compiled_public_alternative_costs.py", "quorune/delayed_object_actions.py",
        "quorune/effect_contracts.py", "quorune/end_combat_counterpart_runtime.py",
        "quorune/event_card_return.py", "quorune/opponent_discard_entry_model.py",
        "quorune/oracle_ir.py", "quorune/reanimation_entry_counters.py", "quorune/semantics.py",
    ),
    "transport": (
        "simctl.py",
    ),
}
_LAYER_PRE_PROTECTED_EXACT = _expand_exact_groups(_LAYER_PRE_PROTECTED_GROUPS)

_LAYER_EARLY_PREFIXES: tuple[tuple[str, str], ...] = (
    ("server/", "transport"),
    ("quorune/card_programs/", "semantics"),
    ("quorune/compiler/", "semantics"),
    ("quorune/semantic_runtime/", "semantics"),
    ("quorune/semantic_choices/", "semantics"),
    ("quorune/effect_runtime/", "semantics"),
    ("quorune/reusable_pieces/", "semantics"),
    ("quorune/card_overrides/", "semantics"),
)

_LAYER_RULES_PREFIXES: tuple[str, ...] = (
    "quorune/aura/", "quorune/drawing/", "quorune/replacement/", "quorune/rules/",
    "quorune/selection/",
)

_LAYER_POST_PROTECTED_RULES: frozenset[str] = frozenset({
    "quorune/abilities.py", "quorune/activation_condition_model.py",
    "quorune/activation_cost_choice.py", "quorune/activation_mana_cost.py",
    "quorune/activation_mana_restriction_text.py", "quorune/activation_restriction_composition.py",
    "quorune/activation_usage.py", "quorune/activation_x.py", "quorune/activation_x_discard.py",
    "quorune/adventure.py", "quorune/affected_permanents.py", "quorune/amass.py",
    "quorune/artifact_hand_mana_model.py", "quorune/attached_prevention_model.py",
    "quorune/attachment_information.py", "quorune/attachment_references.py",
    "quorune/attachments.py", "quorune/attack_transition_engine_adapter.py",
    "quorune/attack_transition_model.py", "quorune/attack_transition_resolution.py",
    "quorune/bestow.py", "quorune/block_transition_engine_adapter.py",
    "quorune/block_transitions.py", "quorune/boast.py", "quorune/cascade.py",
    "quorune/cast_lifecycles.py", "quorune/cast_timing.py", "quorune/casting_cost_host.py",
    "quorune/casualty.py", "quorune/champion_model.py", "quorune/champion_state.py",
    "quorune/choice_forms.py", "quorune/chosen_color_mana_abilities.py",
    "quorune/chosen_color_mana_model.py", "quorune/chosen_color_mana_runtime.py",
    "quorune/class_levels.py", "quorune/color_set_mana_abilities.py", "quorune/combat.py",
    "quorune/combat_constraints.py", "quorune/combat_damage_assignment.py",
    "quorune/combat_damage_engine_adapter.py", "quorune/combat_damage_events.py",
    "quorune/combat_damage_projection.py", "quorune/combat_damage_sequence.py",
    "quorune/combat_damage_snapshot.py", "quorune/combat_damage_trample.py",
    "quorune/combat_damage_values.py", "quorune/combat_entry_activations.py",
    "quorune/combat_evasion.py", "quorune/combat_evasion_engine_adapter.py",
    "quorune/combat_relationship_state.py", "quorune/combat_removal.py", "quorune/commander.py",
    "quorune/commander_zones.py", "quorune/conditional_target_preparation.py", "quorune/connive.py",
    "quorune/conspire.py", "quorune/continuous_effects.py", "quorune/continuous_stat_operations.py",
    "quorune/continuous_type_dependencies.py", "quorune/convoke.py", "quorune/copied_aura_entry.py",
    "quorune/copied_token_aura_entry.py", "quorune/counter_doubling.py",
    "quorune/counter_permission_events.py", "quorune/counter_placement.py",
    "quorune/counter_placement_events.py", "quorune/counter_placement_sets.py",
    "quorune/counter_prevention.py", "quorune/counter_removal.py",
    "quorune/counter_removal_events.py", "quorune/counter_state.py",
    "quorune/counter_transition_model.py", "quorune/creature_power_damage.py",
    "quorune/cumulative_upkeep.py", "quorune/damage.py", "quorune/damage_aftermath_preparation.py",
    "quorune/damage_prevention.py", "quorune/damage_received_events.py",
    "quorune/damage_results.py", "quorune/damage_transaction.py", "quorune/damage_turn_history.py",
    "quorune/damage_values.py", "quorune/day_night.py", "quorune/deathtouch.py",
    "quorune/declaration_costs.py", "quorune/declaration_requirement_runtime.py",
    "quorune/declaration_requirements.py", "quorune/declaration_restrictions.py",
    "quorune/defender.py", "quorune/delayed_triggers.py", "quorune/designation_prevention.py",
    "quorune/destruction.py", "quorune/destruction_replacement_adapter.py",
    "quorune/destruction_replacement_options.py", "quorune/destruction_replacement_planning.py",
    "quorune/destruction_sets.py", "quorune/devotion.py", "quorune/disturb_model.py",
    "quorune/dynamic_characteristics.py", "quorune/emerge_model.py", "quorune/engine.py",
    "quorune/entry_copy.py", "quorune/entry_copy_predicates.py",
    "quorune/entry_counter_coordination.py", "quorune/entry_counters.py",
    "quorune/entry_keyword_grants.py", "quorune/entry_results.py",
    "quorune/entry_state_conditions.py", "quorune/entry_state_metrics.py",
    "quorune/entwine_model.py", "quorune/errors.py", "quorune/event_counter_reference.py",
    "quorune/excess_damage.py", "quorune/fixed_mana_abilities.py",
    "quorune/fixed_mana_abilities_modes.py", "quorune/fixed_mana_abilities_spec.py",
    "quorune/fixed_mana_spend_templates.py", "quorune/flashback.py", "quorune/forecast.py",
    "quorune/frontier_storage.py", "quorune/goad_instruction.py", "quorune/hand_entry_move.py",
    "quorune/hand_entry_queries.py", "quorune/intrinsic_basic_land_mana.py",
    "quorune/intrinsic_land_abilities.py", "quorune/keyword_counters.py",
    "quorune/keyword_prohibition.py", "quorune/kicker.py", "quorune/land_entry_coordination.py",
    "quorune/land_mana_potential.py", "quorune/land_play_mana_model.py", "quorune/landwalk.py",
    "quorune/life_change.py", "quorune/life_state.py", "quorune/linked_ability_exile_model.py",
    "quorune/linked_ability_exile_state.py", "quorune/linked_exile_return.py",
    "quorune/linked_exile_return_model.py", "quorune/live_battlefield_quantities.py",
    "quorune/loyalty_permission_history.py", "quorune/loyalty_usage.py", "quorune/mana.py",
    "quorune/mana_ability_runtime.py", "quorune/mana_activation.py", "quorune/mana_followup.py",
    "quorune/mana_planning.py", "quorune/mana_provenance.py", "quorune/mana_restrictions.py",
    "quorune/mana_source_discovery.py", "quorune/mana_spent_amounts.py", "quorune/mana_undo.py",
    "quorune/maximum_hand_size.py", "quorune/mechanic_contracts.py", "quorune/meld_entry.py",
    "quorune/meld_resolution.py", "quorune/menace.py", "quorune/mentor.py", "quorune/milling.py",
    "quorune/morph.py", "quorune/multikicker_result_amounts.py", "quorune/nonmana_kicker.py",
    "quorune/object_query.py", "quorune/omen.py", "quorune/opening_hand.py",
    "quorune/opening_hand_model.py", "quorune/opening_reveal.py", "quorune/opening_reveal_model.py",
    "quorune/paired_kicker.py", "quorune/permanent_designations.py", "quorune/permanent_exile.py",
    "quorune/permanent_transform.py", "quorune/permissions.py", "quorune/phasing.py",
    "quorune/power_up.py", "quorune/preparation.py", "quorune/protection.py",
    "quorune/public_alternative_costs.py", "quorune/public_characteristic_aggregates.py",
    "quorune/public_quantity_mana_abilities.py", "quorune/public_quantity_mana_model.py",
    "quorune/public_quantity_mana_runtime.py", "quorune/public_tap_state_sets.py",
    "quorune/public_zone_moves.py", "quorune/public_zone_moves_resolution.py",
    "quorune/public_zone_moves_stack_exile.py", "quorune/public_zone_quantities.py",
    "quorune/random_discard.py", "quorune/reciprocal_power_damage.py",
    "quorune/relative_power_target.py", "quorune/replacement_decisions.py",
    "quorune/replacement_effects.py", "quorune/replicate.py", "quorune/resolution_mana_model.py",
    "quorune/return_to_hand.py", "quorune/rule_conformance.py", "quorune/rules_corpus.py",
    "quorune/rules_scheduler.py", "quorune/saga_lifecycle.py", "quorune/saga_progression.py",
    "quorune/scalar_effect_amounts.py", "quorune/self_graveyard_exile_model.py",
    "quorune/self_zone_move.py", "quorune/soulbond_state.py", "quorune/source_maintenance.py",
    "quorune/spell_history_transform.py", "quorune/spree_model.py", "quorune/stack_counter.py",
    "quorune/stack_resolution.py", "quorune/standard_token_abilities.py",
    "quorune/state_based_actions.py", "quorune/state_based_execution.py",
    "quorune/state_based_replacement_coordination.py", "quorune/state_planner.py",
    "quorune/static_component_participation.py", "quorune/tap_state.py",
    "quorune/target_characteristics.py", "quorune/target_controller_information.py",
    "quorune/target_history.py", "quorune/target_predicates.py", "quorune/target_protection.py",
    "quorune/target_protection_engine_adapter.py", "quorune/target_restrictions.py",
    "quorune/target_source.py", "quorune/targets.py", "quorune/token_creation.py",
    "quorune/toughness_assignment.py", "quorune/tribute_entry_results.py",
    "quorune/trigger_processing.py", "quorune/trigger_targeting.py",
    "quorune/turn_counter_coordination.py", "quorune/turn_history.py",
    "quorune/turn_priority_owner.py", "quorune/turn_skip_replacements.py",
    "quorune/turn_step_owner.py", "quorune/umbra_armor.py", "quorune/unearth.py",
    "quorune/untap_selection.py", "quorune/untap_step.py", "quorune/untap_step_coordination.py",
    "quorune/whole_hand_discard.py", "quorune/work_selection.py",
    "quorune/work_selection_bundles.py", "quorune/work_selection_candidates.py",
    "quorune/work_selection_common.py", "quorune/work_selection_evidence.py",
    "quorune/work_selection_history_metrics.py", "quorune/work_selection_measurement.py",
    "quorune/work_selection_policy.py", "quorune/zone_devour.py",
    "quorune/zone_object_keyword_grants.py", "quorune/zone_object_keyword_model.py",
    "quorune/zone_object_state.py", "quorune/zone_object_subtype_grants.py",
    "quorune/zone_transition_journal.py", "quorune/zone_transition_model.py",
    "quorune/zone_transitions.py",
})


def _layer(relative: str, protected_rules_modules: set[str]) -> str:
    layer = _LAYER_PRE_PROTECTED_EXACT.get(relative)
    if layer is not None:
        return layer
    for prefix, candidate in _LAYER_EARLY_PREFIXES:
        if relative.startswith(prefix):
            return candidate
    if relative in protected_rules_modules:
        return "rules"
    if relative.startswith(_LAYER_RULES_PREFIXES) or relative in _LAYER_POST_PROTECTED_RULES:
        return "rules"
    return "application"


# Ordered _owner() rule tables (precedence: exact -> prefix -> f"legacy_{layer}").
# Note: exact paths shadowed by an earlier prefix rule (e.g. bestow/flashback/hideaway
# compiler/semantic/rules modules, replacement/immutable.py, combat_prevention_tokens.py)
# are omitted so the winning prefix rule applies directly.
_OWNER_EXACT_GROUPS: dict[str, tuple[str, ...]] = {
    "ability_fragments": (
        "quorune/ability_fragment_host.py", "quorune/ability_fragments.py", "quorune/all_colors.py",
        "quorune/characteristic_fragment_models.py", "quorune/characteristic_fragments.py",
        "quorune/characteristic_quantity_spec.py", "quorune/compiled_ability_fragments.py",
        "quorune/off_battlefield_creatures.py", "quorune/protection_attachment_exceptions.py",
        "quorune/public_zone_quantity_model.py", "quorune/static_component_scope.py",
    ),
    "activated_abilities": (
        "quorune/ability_line_normalization.py", "quorune/activated_ability_descriptor.py",
        "quorune/activation_condition_model.py", "quorune/activation_cost_choice.py",
        "quorune/activation_restriction_composition.py", "quorune/boast.py",
        "quorune/class_levels.py", "quorune/compiled_activated_abilities.py",
        "quorune/counter_keyword_abilities.py", "quorune/crew.py", "quorune/cycling_abilities.py",
        "quorune/loyalty_permission_history.py", "quorune/loyalty_usage.py", "quorune/power_up.py",
        "quorune/power_up_model.py", "quorune/qualified_return_cost_model.py", "quorune/saddle.py",
        "quorune/station.py", "quorune/transmute.py",
    ),
    "attachments": (
        "quorune/attachment_information.py", "quorune/attachment_references.py",
        "quorune/attachments.py", "quorune/rules/reconfigure.py",
    ),
    "aura_rules": (
        "quorune/enchant_spec.py",
    ),
    "card_characteristics": (
        "quorune/characteristic_read_frames.py", "quorune/copy_value_types.py",
        "quorune/creature_subtypes.py",
    ),
    "cast_timing": (
        "quorune/cast_timing.py", "quorune/compiled_cast_timing.py",
    ),
    "casting_activation_and_costs": (
        "quorune/activation_cost_modifiers.py", "quorune/activation_x.py",
        "quorune/activation_x_discard.py", "quorune/adventure.py", "quorune/awaken_model.py",
        "quorune/bounded_hand_cast_model.py", "quorune/cast_cost_modifiers.py",
        "quorune/cast_lifecycles.py", "quorune/casting_cost_host.py", "quorune/casualty.py",
        "quorune/casualty_model.py", "quorune/cleave_model.py",
        "quorune/combat_entry_activations.py", "quorune/compiled_cast_lifecycles.py",
        "quorune/conditional_free_cast_model.py", "quorune/conspire.py",
        "quorune/conspire_model.py", "quorune/declared_cost_reductions.py",
        "quorune/disturb_model.py", "quorune/emerge_model.py", "quorune/entwine_model.py",
        "quorune/escalate_mana_model.py", "quorune/escalate_tap_model.py",
        "quorune/expend_model.py", "quorune/fixed_mana_model.py", "quorune/harmonize.py",
        "quorune/kicked_modal.py", "quorune/mutate_model.py", "quorune/next_cast_library_model.py",
        "quorune/next_spell_cost_model.py", "quorune/next_spell_costs.py", "quorune/omen.py",
        "quorune/overload_model.py", "quorune/paid_discard_model.py", "quorune/pawprint_modes.py",
        "quorune/power_sacrifice_model.py", "quorune/repeated_mana_costs.py",
        "quorune/replicate.py", "quorune/replicate_model.py",
        "quorune/resolving_cast_budget_model.py", "quorune/rules/activation/cost_modifiers.py",
        "quorune/rules/activation/pricing.py", "quorune/rules/activation/x_costs.py",
        "quorune/rules/budgeted_resolving_cast.py",
        "quorune/rules/casting/declared_cost_reductions.py",
        "quorune/rules/casting/mana_spend_entry.py", "quorune/rules/casting/mutate_costs.py",
        "quorune/rules/casting/public_conditions.py",
        "quorune/rules/casting/spell_mana_payments.py", "quorune/rules/casting/targeted_costs.py",
        "quorune/rules/casting/waterbend_costs.py", "quorune/rules/entry_cast_information.py",
        "quorune/rules/mutate_resolution.py", "quorune/rules/public_value_costs.py",
        "quorune/rules/resolving_cast_payments.py", "quorune/rules/self_cost_numeric_counts.py",
        "quorune/rules/self_cost_public_counters.py", "quorune/rules/self_cost_turn_counts.py",
        "quorune/rules/self_graveyard_discard.py", "quorune/rules/waterbend_payments.py",
        "quorune/self_cast_reductions.py", "quorune/self_graveyard_exile_model.py",
        "quorune/semantic_choices/budgeted_resolving_cast.py",
        "quorune/semantic_runtime/mutate_intent.py", "quorune/source_entry_cast_information.py",
        "quorune/spell_text_variants.py", "quorune/spree_model.py",
        "quorune/static_player_restriction_model.py", "quorune/target_clause_binding.py",
        "quorune/targeted_graveyard_cast_model.py",
    ),
    "casting_bestow": (
        "quorune/bestow.py", "quorune/compiled_bestow.py",
    ),
    "casting_flashback": (
        "quorune/compiled_flashback.py", "quorune/flashback.py",
    ),
    "casting_kicker": (
        "quorune/compiled_kicker.py", "quorune/kicker.py", "quorune/nonmana_kicker.py",
        "quorune/paired_kicker.py",
    ),
    "combat": (
        "quorune/attack_recipient_model.py", "quorune/block_as_though_model.py",
    ),
    "combat_damage": (
        "quorune/combat_relationship_state.py", "quorune/combat_removal.py",
        "quorune/delayed_combat_draw_model.py",
    ),
    "combat_declaration": (
        "quorune/as_unblocked.py", "quorune/as_unblocked_rule.py",
        "quorune/blocking_requirement_model.py", "quorune/declaration_condition_precedence.py",
        "quorune/defender_permission.py", "quorune/goad_instruction.py",
        "quorune/rules/all_blocker_requirements.py", "quorune/rules/as_unblocked_effect.py",
        "quorune/rules/blocking_requirements.py", "quorune/rules/defender_permission_effect.py",
        "quorune/rules/provoke_shapes.py", "quorune/rules/temporary_all_blockers.py",
        "quorune/rules/toughness_assignment_effect.py", "quorune/temporary_all_blocker_model.py",
        "quorune/toughness_assignment.py", "quorune/toughness_assignment_model.py",
        "quorune/toughness_assignment_rule.py",
    ),
    "combat_transitions": (
        "quorune/attack_transition_engine_adapter.py", "quorune/attack_transition_model.py",
        "quorune/attack_transition_resolution.py", "quorune/block_transition_engine_adapter.py",
        "quorune/block_transitions.py", "quorune/mentor.py",
    ),
    "commander_variant": (
        "quorune/commander.py", "quorune/commander_damage_identity_model.py",
        "quorune/commander_pairing.py", "quorune/commander_pairing_model.py",
        "quorune/composition_commander_replacement_model.py",
    ),
    "continuous_effects": (
        "quorune/attachment_duration.py", "quorune/characteristic_evaluation_host.py",
        "quorune/characteristic_query_boundary_model.py", "quorune/composition_characteristics.py",
        "quorune/conditional_recipient_model.py", "quorune/continuous_stat_operations.py",
        "quorune/control_effects.py", "quorune/control_exchange_model.py",
        "quorune/copiable_program_source.py", "quorune/copiable_static_instance.py",
        "quorune/counter_bound_attack_model.py", "quorune/declaration_rule_effects.py",
        "quorune/devotion.py", "quorune/dynamic_characteristics.py",
        "quorune/entry_control_exchange_model.py", "quorune/event_counter_reference.py",
        "quorune/keyword_prohibition.py", "quorune/leveler_bands.py",
        "quorune/live_battlefield_quantities.py", "quorune/mana_symbol_counts.py",
        "quorune/owner_control_model.py", "quorune/public_characteristic_aggregates.py",
        "quorune/public_quantity_reductions.py", "quorune/public_zone_condition_model.py",
        "quorune/public_zone_quantities.py", "quorune/recipient_control_model.py",
        "quorune/recipient_modifier_model.py", "quorune/resolution_characteristic_wire.py",
        "quorune/rules/granted_characteristic_shapes.py", "quorune/rules/owner_control_shapes.py",
        "quorune/rules/recipient_control_shapes.py", "quorune/sacrifice_prohibition_model.py",
        "quorune/shared_creature_type_model.py", "quorune/source_continuity.py",
        "quorune/source_tap_effect.py", "quorune/source_untap_rule_model.py",
        "quorune/static_component_participation.py", "quorune/zone_object_keyword_grants.py",
        "quorune/zone_object_keyword_model.py", "quorune/zone_object_subtype_grants.py",
    ),
    "counter_placement": (
        "quorune/amass.py", "quorune/counter_doubling.py", "quorune/counter_placement.py",
        "quorune/counter_placement_event_model.py", "quorune/counter_placement_events.py",
        "quorune/counter_placement_sets.py", "quorune/counter_transition_model.py",
        "quorune/death_return.py", "quorune/entry_counter_coordination.py",
        "quorune/entry_counter_model.py", "quorune/entry_counters.py",
        "quorune/entry_keyword_grants.py", "quorune/entry_results.py", "quorune/evolve.py",
        "quorune/fixed_keyword_entry_counters.py", "quorune/keyword_counters.py",
        "quorune/modular.py", "quorune/rad_counter_model.py", "quorune/rad_counters.py",
        "quorune/recipient_counter_occurrences.py", "quorune/renown.py",
        "quorune/rules/paid_color_entry.py", "quorune/saga_progression.py",
        "quorune/tribute_entry_results.py", "quorune/tribute_model.py",
        "quorune/turn_counter_coordination.py",
    ),
    "counter_state": (
        "quorune/counter_names.py", "quorune/counter_permission.py",
        "quorune/counter_permission_events.py", "quorune/counter_removal.py",
        "quorune/counter_removal_events.py", "quorune/counter_state.py",
    ),
    "cumulative_upkeep": (
        "quorune/cumulative_upkeep.py",
    ),
    "damage": (
        "quorune/announced_damage.py", "quorune/attached_prevention_model.py",
        "quorune/combat_prevention_draw_model.py", "quorune/conditional_target_preparation.py",
        "quorune/conditional_target_preparation_model.py", "quorune/counter_prevention.py",
        "quorune/creature_power_damage.py", "quorune/creature_power_damage_model.py",
        "quorune/damage.py", "quorune/damage_aftermath_preparation.py",
        "quorune/damage_death_exile_model.py", "quorune/damage_modifier_state.py",
        "quorune/damage_prevention.py", "quorune/damage_prevention_aftermath.py",
        "quorune/damage_prevention_creation.py", "quorune/damage_prevention_permission.py",
        "quorune/damage_received_events.py", "quorune/damage_results.py",
        "quorune/damage_source.py", "quorune/damage_transaction.py", "quorune/damage_values.py",
        "quorune/deathtouch.py", "quorune/designation_prevention.py",
        "quorune/event_damage_source_model.py", "quorune/excess_damage.py",
        "quorune/fixed_dual_damage_model.py", "quorune/prevention_recipient_sets.py",
        "quorune/prevention_triggers.py", "quorune/received_damage_model.py",
        "quorune/reciprocal_power_damage.py", "quorune/rules/conditional_target_preparation.py",
        "quorune/rules/damage_death_exile.py", "quorune/rules/loyalty_damage.py",
        "quorune/semantic_choices/conditional_target_preparation.py",
        "quorune/source_prevention.py", "quorune/target_combat_damage_multiplier_model.py",
    ),
    "day_night_and_transform": (
        "quorune/day_night.py", "quorune/permanent_transform.py",
        "quorune/spell_history_transform.py", "quorune/transform_order_model.py",
        "quorune/transform_timestamp_model.py", "quorune/transform_timestamp_order.py",
    ),
    "destruction": (
        "quorune/attachment_destruction_model.py", "quorune/destruction.py",
        "quorune/destruction_replacement_adapter.py", "quorune/destruction_replacement_options.py",
        "quorune/destruction_replacement_planning.py", "quorune/destruction_sets.py",
        "quorune/state_based_execution.py", "quorune/state_based_replacement_coordination.py",
        "quorune/umbra_armor.py", "quorune/umbra_armor_model.py",
    ),
    "echo": (
        "quorune/control_history.py", "quorune/echo.py",
    ),
    "effect_runtime": (
        "quorune/effect_contracts.py",
    ),
    "face_down_cards": (
        "quorune/compiled_morph.py", "quorune/morph.py", "quorune/nonmana_morph_model.py",
        "quorune/rules/morph_actions.py", "quorune/rules/nonmana_morph_costs.py",
    ),
    "game_record": (
        "quorune/record.py", "quorune/record_checkpoint.py", "quorune/record_privacy.py",
        "quorune/record_trust.py", "quorune/sealed_journal.py", "quorune/transaction_snapshot.py",
    ),
    "graveyard_actions": (
        "quorune/graveyard_target_unions.py", "quorune/unearth.py",
    ),
    "keyword_abilities": (
        "quorune/bloodthirst.py", "quorune/day_night_model.py", "quorune/read_ahead.py",
        "quorune/riot.py", "quorune/spell_history_transform_model.py", "quorune/unleash.py",
    ),
    "legacy_rules": (
        "quorune/cast_source_sacrifice_payment.py", "quorune/cumulative_object_upkeep.py",
        "quorune/spell_caster_sacrifice_payment.py",
    ),
    "library_search": (
        "quorune/committed_land_search_model.py", "quorune/conditional_search_model.py",
        "quorune/conditional_search_placement.py", "quorune/exiled_target_library_search.py",
        "quorune/rules/exiled_target_search.py", "quorune/rules/exiled_target_search_shapes.py",
        "quorune/search_allocation.py", "quorune/search_allocation_model.py",
    ),
    "life_state": (
        "quorune/life_change.py", "quorune/life_gain_permission.py",
        "quorune/life_payment_log_model.py", "quorune/life_state.py",
        "quorune/life_total_setting_model.py",
    ),
    "mana_rules": (
        "quorune/activation_mana_cost.py", "quorune/artifact_hand_mana_model.py",
        "quorune/chosen_color_mana_abilities.py", "quorune/chosen_color_mana_model.py",
        "quorune/chosen_color_mana_runtime.py", "quorune/color_set_mana_abilities.py",
        "quorune/cost_payments.py", "quorune/fixed_mana_abilities.py",
        "quorune/fixed_mana_abilities_modes.py", "quorune/fixed_mana_abilities_spec.py",
        "quorune/fixed_mana_spend_templates.py", "quorune/intrinsic_basic_land_mana.py",
        "quorune/intrinsic_land_abilities.py", "quorune/land_mana_potential.py",
        "quorune/land_play_mana_model.py", "quorune/mana.py", "quorune/mana_ability_runtime.py",
        "quorune/mana_activation.py", "quorune/mana_followup.py", "quorune/mana_mode_effects.py",
        "quorune/mana_payment_continuations.py", "quorune/mana_planning.py",
        "quorune/mana_provenance.py", "quorune/mana_restrictions.py",
        "quorune/mana_source_discovery.py", "quorune/mana_spend_rules.py",
        "quorune/mana_spending_model.py", "quorune/mana_undo.py",
        "quorune/public_quantity_mana_abilities.py", "quorune/public_quantity_mana_model.py",
        "quorune/public_quantity_mana_runtime.py", "quorune/resolution_mana_model.py",
        "quorune/spell_mana_counts.py", "quorune/triggered_mana.py",
        "quorune/triggered_mana_model.py",
    ),
    "object_query": (
        "quorune/affected_permanents.py", "quorune/battlefield_mana_value_query.py",
        "quorune/object_predicate.py", "quorune/object_query.py", "quorune/object_query_union.py",
    ),
    "oracle_compiler": (
        "quorune/rules/source_references.py",
    ),
    "permanent_designations": (
        "quorune/champion_model.py", "quorune/champion_state.py",
        "quorune/permanent_designations.py", "quorune/preparation.py", "quorune/ring_delays.py",
        "quorune/ring_effects.py", "quorune/ring_model.py", "quorune/ring_state.py",
        "quorune/ring_triggers.py", "quorune/soulbond_model.py", "quorune/soulbond_state.py",
    ),
    "permanent_exile": (
        "quorune/permanent_exile.py",
    ),
    "protection": (
        "quorune/protection.py",
    ),
    "regeneration": (
        "quorune/regeneration.py",
    ),
    "replacement_effects": (
        "quorune/replacement_decisions.py",
    ),
    "resolution_conditions": (
        "quorune/cast_origin_replacement.py", "quorune/graveyard_cast_reanimation_copy.py",
    ),
    "return_to_hand": (
        "quorune/return_to_hand.py",
    ),
    "rules_governance": (
        "quorune/frontier_storage.py", "quorune/rules_scheduler.py", "quorune/work_selection.py",
        "quorune/work_selection_bundles.py", "quorune/work_selection_candidates.py",
        "quorune/work_selection_common.py", "quorune/work_selection_evidence.py",
        "quorune/work_selection_history_metrics.py", "quorune/work_selection_measurement.py",
        "quorune/work_selection_policy.py",
    ),
    "search_target_and_choice": (
        "quorune/cast_x_search_model.py",
        "quorune/compiler/reveal_until_library_selection_templates.py",
        "quorune/kicked_target_model.py", "quorune/kicked_target_replacement_model.py",
        "quorune/library_search_model.py", "quorune/library_selection_knowledge_model.py",
        "quorune/public_library_piles_model.py", "quorune/reveal_until_library_selection_model.py",
        "quorune/rules/graveyard_return_choices.py",
        "quorune/rules/reveal_until_library_selection_shapes.py",
        "quorune/rules/reveal_until_reflexive.py", "quorune/semantic_choices/graveyard_return.py",
        "quorune/semantic_choices/mutate.py",
        "quorune/semantic_choices/reveal_until_library_selection.py",
        "quorune/stack_spell_copy_model.py", "quorune/stack_spell_targeting.py",
        "quorune/stack_target_change_model.py",
    ),
    "semantic_choices": (
        "quorune/connive.py", "quorune/spell_mana_conditions.py",
    ),
    "semantic_effect_execution": (
        "quorune/colored_hand_reveal_model.py", "quorune/cumulative_counter_upkeep.py",
        "quorune/cumulative_upkeep_specs.py", "quorune/upkeep_hand_difference_model.py",
    ),
    "semantic_runtime": (
        "quorune/copied_aura_entry.py", "quorune/query_effect_amount_model.py",
    ),
    "stack_counter": (
        "quorune/resolving_library_exile.py", "quorune/stack_counter.py",
        "quorune/stack_resolution.py", "quorune/stack_resolution_inputs.py",
    ),
    "state_based_actions": (
        "quorune/composition_state_based_order.py", "quorune/counter_maximums.py",
        "quorune/legend_rule_model.py", "quorune/rules/legend_rule.py", "quorune/saga_lifecycle.py",
        "quorune/state_based_actions.py", "quorune/state_based_legend_choices.py",
        "quorune/state_based_legend_model.py",
    ),
    "state_change_planning": (
        "quorune/state_planner.py",
    ),
    "tap_state_effects": (
        "quorune/public_tap_state_sets.py", "quorune/tap_state.py",
    ),
    "target_legality": (
        "quorune/rules/spell_owner_targets.py", "quorune/target_restrictions.py",
        "quorune/target_source.py",
    ),
    "targeting": (
        "quorune/crime_model.py", "quorune/qualified_hexproof.py",
        "quorune/relative_power_target.py", "quorune/target_cardinality.py",
        "quorune/target_characteristics.py", "quorune/target_forms.py", "quorune/target_history.py",
        "quorune/target_numeric.py", "quorune/target_predicates.py", "quorune/target_protection.py",
        "quorune/target_protection_engine_adapter.py", "quorune/targets.py",
    ),
    "targets_and_choices": (
        "quorune/event_spell_copy_model.py", "quorune/player_maximum.py",
        "quorune/player_maximum_model.py", "quorune/rules/event_spell_copy.py",
        "quorune/rules/event_spell_copy_source.py", "quorune/rules/paid_mana_resolution.py",
        "quorune/rules/player_maximum_shapes.py", "quorune/target_controller_information.py",
        "quorune/target_controller_reference.py",
    ),
    "token_creation": (
        "quorune/copied_token_aura_entry.py", "quorune/created_token_counter_model.py",
        "quorune/creature_token_definition_replacement.py", "quorune/face_down_copy.py",
        "quorune/fixed_token_production.py", "quorune/standard_token_abilities.py",
        "quorune/token_copy_faces.py", "quorune/token_creation.py",
        "quorune/token_creation_batch_model.py", "quorune/token_creation_events.py",
    ),
    "trigger_processing": (
        "quorune/block_characteristic_model.py", "quorune/cascade.py",
        "quorune/compiler/damage_permanent_event_bindings.py",
        "quorune/compiler/delayed_object_templates.py", "quorune/compiler/mutate_event_bindings.py",
        "quorune/compiler/qualified_block_pairs.py",
        "quorune/compiler/unblocked_attacker_bindings.py",
        "quorune/controller_creature_keyword_absence.py", "quorune/damage_recipient_model.py",
        "quorune/death_keyword_absence.py", "quorune/delayed_object_actions.py",
        "quorune/delayed_object_model.py", "quorune/delayed_triggers.py",
        "quorune/next_creature_cast_entry_model.py", "quorune/player_result_events.py",
        "quorune/rules/block_characteristics.py", "quorune/rules/chosen_color_events.py",
        "quorune/rules/damage_permanent_recipients.py", "quorune/rules/next_creature_cast_entry.py",
        "quorune/rules/trigger_participation_queries.py",
        "quorune/rules/trigger_participation_runtime.py", "quorune/rules/unblocked_attackers.py",
        "quorune/spell_copy_engine_adapter.py", "quorune/trigger_batches.py",
        "quorune/trigger_discovery.py", "quorune/trigger_participation.py",
        "quorune/trigger_participation_query_model.py", "quorune/trigger_processing.py",
        "quorune/trigger_targeting.py", "quorune/turn_creature_cast_draw_model.py",
        "quorune/unattachment_triggers.py", "quorune/unblocked_attacker_model.py",
    ),
    "turn_priority_and_decisions": (
        "quorune/additional_end_step_model.py", "quorune/compensated_turn_control.py",
        "quorune/decision_completion.py", "quorune/extra_combat_model.py",
        "quorune/mandatory_loop_model.py", "quorune/maximum_hand_size.py",
        "quorune/opening_hand.py", "quorune/opening_hand_model.py", "quorune/opening_reveal.py",
        "quorune/opening_reveal_model.py", "quorune/shortcut_priority.py",
        "quorune/turn_priority_model.py", "quorune/turn_priority_owner.py",
        "quorune/turn_skip_model.py", "quorune/turn_skip_replacements.py",
        "quorune/turn_step_owner.py",
    ),
    "untap_step": (
        "quorune/next_player_untap_model.py", "quorune/optional_untap.py", "quorune/phasing.py",
        "quorune/phasing_model.py", "quorune/untap_selection.py", "quorune/untap_step.py",
        "quorune/untap_step_coordination.py",
    ),
    "zone_transitions": (
        "quorune/linked_departure_exile_model.py",
    ),
    "zones_and_object_identity": (
        "quorune/beheld_exile_state.py", "quorune/commander_zones.py",
        "quorune/composition_batch_order_model.py", "quorune/composition_departure.py",
        "quorune/composition_departure_batch.py", "quorune/composition_departure_commit.py",
        "quorune/composition_face_changes.py", "quorune/composition_order_model.py",
        "quorune/composition_ordering.py", "quorune/composition_replacements.py",
        "quorune/composition_snapshot.py", "quorune/composition_storage.py",
        "quorune/composition_zone_replacement_model.py", "quorune/conditional_exile_model.py",
        "quorune/conditional_exile_return.py", "quorune/emblem_program_model.py",
        "quorune/emblem_programs.py", "quorune/emblems.py", "quorune/entry_state_conditions.py",
        "quorune/entry_state_metrics.py", "quorune/face_down_characteristics_model.py",
        "quorune/face_status_timestamp_model.py", "quorune/fixed_hand_putback_model.py",
        "quorune/game_object_store.py", "quorune/graveyard_exile_model.py",
        "quorune/hand_entry_move.py", "quorune/hand_entry_queries.py",
        "quorune/hand_library_redraw_model.py", "quorune/hideaway_model.py",
        "quorune/impulse_access.py", "quorune/impulse_access_model.py",
        "quorune/linked_ability_exile_model.py", "quorune/linked_ability_exile_state.py",
        "quorune/linked_exile_return.py", "quorune/meld_entry.py", "quorune/meld_model.py",
        "quorune/meld_resolution.py", "quorune/melded_composition.py", "quorune/milling.py",
        "quorune/opponent_library_exile.py", "quorune/permanent_composition.py",
        "quorune/private_opponent_library_cast_model.py", "quorune/public_zone_moves.py",
        "quorune/public_zone_moves_resolution.py", "quorune/public_zone_moves_stack_exile.py",
        "quorune/random_discard.py", "quorune/rules/composition_capture.py",
        "quorune/rules/composition_face_up.py", "quorune/rules/composition_faces.py",
        "quorune/rules/composition_merge.py", "quorune/rules/library_bottom_results.py",
        "quorune/rules/meld_pair_shapes.py", "quorune/rules/room_copy_values.py",
        "quorune/rules/room_unlock.py", "quorune/rules/temporary_copy_subject.py",
        "quorune/self_zone_move.py", "quorune/shared_type_doors.py",
        "quorune/triggered_token_movement_model.py", "quorune/whole_hand_discard.py",
        "quorune/whole_hand_discard_model.py", "quorune/zone_devour.py",
        "quorune/zone_object_qualifications.py", "quorune/zone_object_state.py",
        "quorune/zone_transition_journal.py", "quorune/zone_transition_model.py",
        "quorune/zone_transitions.py",
    ),
}
_OWNER_EXACT = _expand_exact_groups(_OWNER_EXACT_GROUPS)

_OWNER_PREFIXES: tuple[tuple[str, str | None], ...] = (
    ("server/", "server_transport"),
    ("quorune/semantic_runtime/", "semantic_runtime"),
    ("quorune/semantic_choices/", "semantic_choices"),
    ("quorune/selection/", "search_target_and_choice"),
    ("quorune/effect_runtime/", "effect_runtime"),
    ("quorune/card_overrides/", None),  # game_record_compatibility or reviewed_card_overrides
    ("quorune/card_programs/", "card_programs"),
    ("quorune/reusable_pieces/", "reusable_piece_inventory"),
    ("quorune/compiler/", "oracle_compiler"),
    ("quorune/rules/", "rules_capabilities"),
    ("quorune/aura/", "aura_rules"),
    ("quorune/drawing/", "drawing"),
    ("quorune/replacement/", "replacement_effects"),
    ("quorune/combat_damage_", "combat_damage"),
)


def _owner(relative: str, layer: str) -> str:
    owner = _OWNER_EXACT.get(relative)
    if owner is not None:
        return owner
    for prefix, candidate in _OWNER_PREFIXES:
        if relative.startswith(prefix):
            if candidate is None:
                return (
                    "game_record_compatibility"
                    if relative.endswith(("/__init__.py", "/game_record_v3.py"))
                    else "reviewed_card_overrides"
                )
            return candidate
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
