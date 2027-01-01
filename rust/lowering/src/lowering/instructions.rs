//! Unified table-driven Rust V6 instruction lowerer.
//!
//! Consolidates the eight Python lowering modules (`instructions.py`,
//! `ordered.py`, `recipients.py`, `target_followon.py`, `allocated_damage.py`,
//! `library.py`, `private_sequence.py`, `public_zone.py`) into one cohesive
//! dispatcher that constructs `_np_rules_native::game::artifacts::*` values directly with
//! zero mirror structs, zero card-name dispatch, and zero silent fallbacks.
//!
//! Primary entrypoint matches `lowering::mod`:
//! - `pub fn lower_instruction(ctx: &LoweringContext<'_>, effect: &Value, targets: &[TargetRequirement]) -> LoweringResult<Operation>`
//! Derivative-collecting entrypoint:
//! - `pub fn lower_instruction_with_derivatives(ctx: &LoweringContext<'_>, effect: &Value, targets: &[TargetRequirement], derivatives: &mut Vec<TokenDefinition>) -> LoweringResult<Operation>`



use serde_json::{Map, Value};
use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetRequirement};
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;
use super::context::{LoweringContext, LoweringResult, err, str_field};
pub use super::quantities::lower_counter_kind;

pub(crate) mod control_stack_turns;
pub(crate) mod counters_tokens;
pub(crate) mod damage_life;
pub(crate) mod give_control;
mod helpers;
pub(crate) mod library_hand;
pub(crate) mod modifiers_keywords;
pub(crate) mod permanent_state;
pub(crate) mod zone_moves;

use control_stack_turns::{
    lower_add_one_mana,
    lower_choose_objects_with_w7,
    lower_choose_option_with_w7,
    lower_conditional,
    lower_counter_stack_target,
    lower_counter_unless_pay,
    lower_echo,
    lower_extra_turn,
    lower_grant_cast_permission,
    lower_madness_cast_choice,
    lower_offer_draw,
    lower_offer_optional_effect,
    lower_offer_optional_payment_with_w7,
    lower_optional_mana_payment,
    lower_sequence,
    lower_skip_next_turn,
    lower_soulbond_choice,
};
use counters_tokens::{
    lower_create_token,
    lower_create_token_then_counters,
    lower_incubate,
    lower_investigate_sequential,
    lower_living_weapon,
    lower_place_counters,
    lower_place_counters_on_set,
    lower_place_player_counters,
    lower_populate,
    lower_remove_all_counters,
};
use damage_life::{
    lower_choose_damage_source,
    lower_creature_power_damage,
    lower_damage,
    lower_damage_batch,
    lower_damage_fixed_set,
    lower_drain_opponent,
    lower_draw,
    lower_draw_each_player,
    lower_life,
    lower_life_batch,
    lower_lose_life,
};
use library_hand::{
    lower_choose_cards_apnap,
    lower_discard_all,
    lower_discard_hands_w9_fallback,
    lower_discard_whole_hands_w9_fallback,
    lower_explore,
    lower_fixed_impulse_access,
    lower_fixed_library_selection,
    lower_mill,
    lower_order_library_top,
    lower_put_card_from_hand,
    lower_reveal_land_or_hand,
    lower_scry,
    lower_search,
    lower_shuffle_controller_library,
    lower_surveil,
};
use modifiers_keywords::{
    lower_add_types_until_end_of_turn_adapter,
    lower_selection_modifier,
    lower_source_modifier,
    lower_target_or_source_modifier,
    lower_transform,
};
use permanent_state::{
    lower_attach_source,
    lower_controlled_attachment_set,
    lower_declaration_restriction,
    lower_phase_out_permanent_with_w7,
    lower_prohibit_next_untap_with_w7,
    lower_regenerate,
    lower_tap,
    lower_unattach,
    lower_untap,
};
use zone_moves::{
    lower_bounce,
    lower_death_return_with_counter,
    lower_destroy,
    lower_destroy_all,
    lower_exile,
    lower_exile_permanent,
    lower_exile_public_graveyard_card,
    lower_exile_public_graveyard_card_result,
    lower_exile_public_graveyard_targets_with_w7,
    lower_linked_exile_return,
    lower_move_public_zone_set,
    lower_reanimate,
    lower_reanimate_targets,
    lower_return_graveyard_to_hand,
    lower_self_zone_move,
    lower_shuffle_into_library,
    lower_target_permanent_shuffle_reveal,
};

type Handler = fn(
    &LoweringContext<'_>,
    &Map<String, Value>,
    &[TargetRequirement],
    &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation>;

/// Exact opcode dispatch table — zero card-name dispatch, zero silent fallbacks.
const OPCODE_TABLE: &[(&str, Handler)] = &[
    // Damage & combat-power interaction
    ("damage", lower_damage),
    ("damage_each_opponent", lower_damage_batch),
    ("damage_fixed_set", lower_damage_fixed_set),
    ("creature_power_damage", lower_creature_power_damage),
    // Life & drain
    ("life", lower_life),
    ("lose_life", lower_lose_life),
    ("drain_each_opponent", lower_life_batch),
    ("drain_opponent", lower_drain_opponent),
    ("lose_life_each_opponent", lower_life_batch),
    ("life_loss_then_gain_actual", lower_life_batch),
    // Draw
    ("draw", lower_draw),
    ("draw_each_player", lower_draw_each_player),
    // Destroy / bounce / exile / reanimate / shuffle-target
    ("destroy", lower_destroy),
    ("destroy_all", lower_destroy_all),
    ("bounce", lower_bounce),
    (
        "return_graveyard_card_to_owner_hand",
        lower_return_graveyard_to_hand,
    ),
    (
        "return_graveyard_targets_to_owner_hand",
        crate::lowering::instructions::zone_moves::graveyard_return_gy_exact_ops::lower_return_graveyard_targets_to_owner_hand,
    ),
    (
        "put_graveyard_targets_in_library",
        crate::lowering::instructions::zone_moves::put_graveyard_targets_in_library::lower_put_graveyard_targets_in_library,
    ),
    (
        "choose_own_graveyard_return",
        crate::lowering::instructions::zone_moves::graveyard_return::lower_choose_own_graveyard_return,
    ),
    ("exile", lower_exile),
    ("exile_permanent", lower_exile_permanent),
    (
        "exile_public_graveyard_card",
        lower_exile_public_graveyard_card,
    ),
    (
        "exile_public_graveyard_targets",
        lower_exile_public_graveyard_targets_with_w7,
    ),
    (
        "exile_public_graveyard_card_result",
        lower_exile_public_graveyard_card_result,
    ),
    ("reanimate", lower_reanimate),
    (
        "cast_targeted_graveyard_spell",
        crate::lowering::cast_permissions::targeted_graveyard::lower_cast_targeted_graveyard_spell,
    ),
    ("reanimate_targets", lower_reanimate_targets),
    ("unearth", zone_moves::unearth::lower_unearth),
    ("self_zone_move", lower_self_zone_move),
    ("shuffle_into_library", lower_shuffle_into_library),
    (
        "target_permanent_shuffle_reveal",
        lower_target_permanent_shuffle_reveal,
    ),
    // Counters & Station
    ("place_counters", lower_place_counters),
    ("station", lower_station_instruction),
    ("place_counters_on_set", lower_place_counters_on_set),
    ("place_player_counters", lower_place_player_counters),
    ("remove_all_counters", lower_remove_all_counters),
    // Tokens & Living Weapon
    ("create_token", lower_create_token),
    ("create_token_then_attach_source", lower_living_weapon),
    // Continuous temporary modifiers
    (
        "modify_stats_until_end_of_turn",
        lower_target_or_source_modifier,
    ),
    (
        "grant_keyword_until_end_of_turn",
        lower_target_or_source_modifier,
    ),
    (
        "apply_source_characteristics_until_end_of_turn",
        lower_source_modifier,
    ),
    (
        "modify_all_matching_permanents_until_end_of_turn",
        lower_selection_modifier,
    ),
    // Tap / untap / regenerate / combat declaration restrictions
    ("tap", lower_tap),
    ("untap", lower_untap),
    ("untap_targets", permanent_state::untap::lower_untap_targets),
    ("regenerate", lower_regenerate),
    (
        "remove_from_combat",
        control_stack_turns::combat_steps::lower_remove_from_combat,
    ),
    (
        "grant_declaration_restriction_until_end_of_turn",
        lower_declaration_restriction,
    ),
    // Library & hand selection
    ("scry", lower_scry),
    ("surveil", lower_surveil),
    ("mill", lower_mill),
    ("explore", lower_explore),
    (
        "discover",
        crate::lowering::instructions::library_hand::selection::lower_discover,
    ),
    ("search", lower_search),
    ("order_library_top", lower_order_library_top),
    (
        "choose_owner_library_position",
        library_hand::top_order::lower_choose_owner_library_position,
    ),
    ("fixed_library_selection", lower_fixed_library_selection),
    (
        "variable_library_selection",
        library_hand::selection::lower_variable_library_selection,
    ),
    (
        "reveal_until_library_selection",
        library_hand::selection::lower_reveal_until,
    ),
    (
        "shuffle_controller_library",
        lower_shuffle_controller_library,
    ),
    ("fixed_impulse_access", lower_fixed_impulse_access),
    (
        "exile_fixed_library_tops_and_cast",
        library_hand::selection::lower_exile_fixed_library_tops_and_cast,
    ),
    (
        "reveal_controller_library_top_for_placement",
        lower_reveal_land_or_hand,
    ),
    (
        "look_top_shared_type_reveal",
        library_hand::kinship::lower_look_top_shared_type_reveal,
    ),
    ("choose_cards_apnap", lower_choose_cards_apnap),
    ("put_card_from_hand", lower_put_card_from_hand),
    ("discard_all", lower_discard_all),
    // Public zone sets / control flow / attachments / stack / turns / resources
    ("move_public_zone_set", lower_move_public_zone_set),
    ("offer_optional_effect", lower_offer_optional_effect),
    ("offer_draw", lower_offer_draw),
    ("sequence", lower_sequence),
    ("apply_if_public_condition", lower_conditional),
    ("offer_soulbond_pair", lower_soulbond_choice),
    (
        "choose_controlled_attachment_set",
        lower_controlled_attachment_set,
    ),
    ("attach", lower_attach_source),
    ("unattach", lower_unattach),
    ("counter_stack_target", lower_counter_stack_target),
    ("counter_unless_pay", lower_counter_unless_pay),
    ("echo_upkeep", lower_echo),
    ("extra_turn", lower_extra_turn),
    ("schedule_turn_skip", lower_skip_next_turn),
    ("grant_cast_permission", lower_grant_cast_permission),
    ("add_one_mana", lower_add_one_mana),
    // V6 lowered opcodes (fail closed on unsupported sub-shapes)
    ("linked_exile_return", lower_linked_exile_return),
    ("return_linked_exiled_objects", lower_linked_exile_return),
    ("transform", lower_transform),
    ("madness_cast_choice", lower_madness_cast_choice),
    ("offer_optional_mana_payment", lower_optional_mana_payment),
    // Wave 5 lowered opcodes
    (
        "create_damage_prevention_shield",
        super::prevention::lower_create_damage_prevention_shield,
    ),
    (
        "create_damage_redirection",
        super::prevention::lower_create_damage_redirection,
    ),
    ("gain_control", super::gain_control::lower_gain_control),
    (
        "set_public_tap_state",
        super::tap_state::lower_set_public_tap_state,
    ),
    ("choose_option", lower_choose_option_with_w7),
    ("choose_objects", lower_choose_objects_with_w7),
    (
        "delayed_trigger",
        super::delayed_trigger::lower_delayed_trigger,
    ),
    ("mana", super::mana_op::lower_mana),
    ("move", super::move_ops::lower_move),
    (
        "move_to_owner_library",
        super::move_ops::lower_move_to_owner_library,
    ),
    (
        "move_source_to_owner_zone",
        super::move_ops::lower_move_source_to_owner_zone,
    ),
    (
        "discard_whole_hand",
        super::move_ops::lower_discard_whole_hands,
    ),
    ("discard_whole_hands", lower_discard_whole_hands_w9_fallback),
    (
        "discard_random_hand",
        super::move_ops::lower_discard_random_cards,
    ),
    (
        "discard_random_cards",
        super::move_ops::lower_discard_random_cards,
    ),
    ("discard_hands", lower_discard_hands_w9_fallback),
    (
        "search_named_library_or_graveyard",
        super::move_ops::lower_search_named_library_or_graveyard,
    ),
    (
        "offer_optional_payment",
        lower_offer_optional_payment_with_w7,
    ),
    ("proliferate", super::batch_ops::lower_proliferate),
    ("exploit", super::batch_ops::lower_exploit),
    (
        "tempt_with_the_ring",
        super::batch_ops::lower_tempt_with_the_ring,
    ),
    (
        "cumulative_upkeep",
        super::batch_ops::lower_cumulative_upkeep,
    ),
    (
        "counter_stack_followup",
        super::batch_ops::lower_counter_stack_followup,
    ),
    (
        "resolve_stack_counter_followup",
        super::batch_ops::lower_counter_stack_followup,
    ),
    (
        "counter_spell",
        super::batch_ops::lower_counter_stack_followup,
    ),
    ("choose_mana", super::batch_ops::lower_choose_mana),
    // Wave 9 lowered opcodes (new registrations)
    ("become_monarch", crate::lowering::instructions::control_stack_turns::monarch_misc_tail::lower_become_monarch),
    ("endure", crate::lowering::instructions::counters_tokens::endure::lower_endure),
    ("prohibit_next_untap", lower_prohibit_next_untap_with_w7),
    (
        "etb_hand_exile_until_ltb_return",
        super::linked_exile::hand::lower_etb_hand_exile_until_ltb_return,
    ),
    ("exile_all", zone_moves::exile::lower_exile_all),
    (
        "return_to_hand",
        zone_moves::bounce::lower_return_to_hand,
    ),
    (
        "return_all",
        zone_moves::bounce::lower_return_all,
    ),
    ("sacrifice", zone_moves::sacrifice::lower_sacrifice),
    ("tuck", zone_moves::tuck::lower_tuck),
    (
        "return_from_graveyard",
        crate::lowering::instructions::zone_moves::graveyard_return_reanimate_gy::lower_return_from_graveyard,
    ),
    (
        "exile_graveyard",
        crate::lowering::instructions::zone_moves::exile_reanimate_gy::lower_exile_graveyard,
    ),
    (
        "exile_from_graveyard",
        crate::lowering::instructions::zone_moves::exile_reanimate_gy::lower_exile_from_graveyard,
    ),
    (
        "mill_and_return",
        crate::lowering::instructions::zone_moves::graveyard_return_reanimate_gy::lower_mill_and_return,
    ),
    (
        "modify_stats",
        modifiers_keywords::stat_changes::lower_source_or_target_stats_w9,
    ),
    (
        "modify_source",
        modifiers_keywords::stat_changes::lower_source_or_target_stats_w9,
    ),
    (
        "modify_selection",
        modifiers_keywords::stat_changes::lower_selection_modifier_w9,
    ),
    (
        "grant_keyword",
        modifiers_keywords::type_grants::lower_grant_keyword_w9,
    ),
    (
        "damage_each_creature",
        damage_life::scoped_damage::lower_damage_batch_w9,
    ),
    (
        "damage_batch",
        damage_life::scoped_damage::lower_damage_batch_w9,
    ),
    ("fixed_bolster", counters_tokens::bolster::lower_bolster),
    ("bolster", counters_tokens::bolster::lower_bolster),
    (
        "fixed_self_counter_keyword_action",
        counters_tokens::adapt::lower_adapt,
    ),
    ("adapt", counters_tokens::adapt::lower_adapt),
    (
        "place_counter_batch",
        counters_tokens::sets::lower_place_counter_batch,
    ),
    (
        "place_counters_on_targets",
        counters_tokens::sets::lower_place_counters_on_targets,
    ),
    (
        "create_token_batch",
        counters_tokens::token_batch::lower_create_token_batch,
    ),
    (
        "create_token_copy",
        super::tokens::copy_overrides::lower_create_token_copy,
    ),
    (
        "copy_stack_item",
        crate::lowering::instructions::control_stack_turns::copy::lower_copy_stack_item,
    ),
    ("phase_out_permanent", lower_phase_out_permanent_with_w7),
    (
        "create_distributed_tokens",
        counters_tokens::token_batch::lower_create_distributed_tokens,
    ),
    ("amass", counters_tokens::amass::lower_amass),
    (
        "remove_counters",
        counters_tokens::transfer::lower_remove_counters,
    ),
    (
        "move_counters",
        counters_tokens::transfer::lower_move_counters,
    ),
    (
        "move_fixed_counter",
        counters_tokens::transfer::lower_move_counters,
    ),
    (
        "double_counters",
        counters_tokens::transfer::lower_double_counters,
    ),
    (
        "double_counters_on_targets",
        counters_tokens::transfer::lower_double_counters,
    ),
    ("death_return_with_counter", lower_death_return_with_counter),
    ("populate", lower_populate),
    ("investigate_sequential", lower_investigate_sequential),
    ("incubate", lower_incubate),
    (
        "earthbend_land",
        crate::lowering::tokens::earthbend::lower_earthbend_land,
    ),
    ("create_token_then_counters", lower_create_token_then_counters),
    ("choose_damage_source", lower_choose_damage_source),
    (
        "copy_until_end_of_turn",
        crate::lowering::tokens::copy_source_copy_clone_phase::lower_become_copy,
    ),
    ("prepare_source", lower_prepare_source),
    ("become_saddled", lower_become_saddled),
    (
        "add_types_until_end_of_turn",
        lower_add_types_until_end_of_turn_adapter,
    ),
    // Wave 7O: register closed w9_combat_extra lowerers (CR 701.38/701.29/701.60/701.34)
    ("goad", permanent_state::goad::lower_goad),
    ("detain", permanent_state::detain::lower_detain),
    ("detain_permanents", permanent_state::detain::lower_detain),
    ("suspect", permanent_state::suspect::lower_suspect),
    ("suspect_permanent", permanent_state::suspect::lower_suspect),
    ("manifest", library_hand::manifest::lower_manifest),
    ("manifest_card", library_hand::manifest::lower_manifest),
    ("connive", library_hand::connive::lower_connive),
    // Wave 7I integrated handlers (new OPCODE_TABLE entries; zero duplicates)
    (
        "put_hand_cards_on_library_top",
        crate::lowering::instructions::library_hand::top_order_misc_tail::lower_put_hand_cards_on_library_top,
    ),
    ("fabricate", crate::lowering::instructions::counters_tokens::fabricate::lower_fabricate),
    (
        "move_if_in_zone",
        crate::lowering::instructions::zone_moves::conditional::lower_move_if_in_zone,
    ),
    ("tap_targets", crate::lowering::instructions::permanent_state::tap::lower_tap_targets),
    (
        "choose_untap_lands",
        crate::lowering::instructions::permanent_state::tap::lower_choose_untap_lands,
    ),
    (
        "opponent_choose_lone_blocker",
        crate::lowering::combat_restrictions::blocker_choice::lower_opponent_choose_lone_blocker,
    ),
    (
        "require_blocking_this_combat",
        lower_require_blocking_this_combat,
    ),
    (
        "temporary_protected_attack_payment",
        crate::lowering::combat_restrictions::attack_payments::lower_temporary_protected_attack_payment,
    ),
    (
        "offer_optional_counter_placement",
        crate::lowering::instructions::counters_tokens::placement_counters::lower_offer_optional_counter_placement,
    ),
    (
        "counter_all_subtype",
        crate::lowering::instructions::counters_tokens::placement_counters::lower_counter_all_subtype,
    ),
    (
        "exile_permanent_targets",
        crate::lowering::instructions::zone_moves::exile_exile_phase::lower_exile_permanent_targets,
    ),
    (
        "return_permanent_targets_to_owner_hand",
        crate::lowering::instructions::zone_moves::bounce_exile_phase::lower_return_permanent_targets_to_owner_hand,
    ),
    (
        "fixed_hand_inspection",
        crate::lowering::instructions::library_hand::inspection_draw_hand::lower_fixed_hand_inspection_delegate,
    ),
    (
        "inspect_target_library",
        crate::lowering::instructions::library_hand::selection_hand_inspection::lower_inspect_target_library,
    ),
    (
        "reveal_colored_hand_then_effect",
        crate::lowering::instructions::library_hand::selection_hand_inspection::lower_reveal_colored_hand_then_effect,
    ),
    (
        "choose_champion_exile",
        crate::lowering::linked_exile::hideaway::lower_choose_champion_exile,
    ),
    (
        "return_champion_exile",
        crate::lowering::linked_exile::hideaway::lower_return_champion_exile,
    ),
    (
        "hideaway_linked_play",
        crate::lowering::linked_exile::hideaway::lower_hideaway_linked_play,
    ),
    (
        "choose_target_player_graveyard_exile",
        crate::lowering::instructions::zone_moves::exile_exile_phase::lower_choose_target_player_graveyard_exile,
    ),
    (
        "exile_until_nonland_then_cast",
        crate::lowering::cast_permissions::impulse_exile_phase::lower_exile_until_nonland_then_cast,
    ),
    (
        "exile_until_instant_or_sorcery",
        crate::lowering::cast_permissions::impulse_exile_phase::lower_exile_until_instant_or_sorcery,
    ),
    (
        "exile_public_graveyard_card_branch",
        crate::lowering::instructions::zone_moves::exile_exile_phase::lower_exile_public_graveyard_card_branch,
    ),
    (
        "linked_borg_assimilation",
        crate::lowering::linked_exile::assimilation::lower_linked_borg_assimilation,
    ),
    (
        "exile_graveyard_cards_and_cast_copies",
        crate::lowering::instructions::zone_moves::exile_exile_phase::lower_exile_graveyard_cards_and_cast_copies,
    ),
    (
        "exile_opponents_graveyards_for_turn_cast",
        crate::lowering::instructions::zone_moves::exile_exile_phase::lower_exile_opponents_graveyards_for_turn_cast,
    ),
    (
        "destroy_targets",
        crate::lowering::instructions::zone_moves::destruction_removal_sac::lower_destroy_targets,
    ),
    (
        "give_control",
        give_control::lower_give_control,
    ),
    (
        "exchange_permanent_control",
        super::gain_control::transfer::lower_exchange_permanent_control,
    ),
    (
        "restore_owner_control",
        super::gain_control::transfer::lower_restore_owner_control,
    ),
    (
        "control_next_turn",
        control_stack_turns::turn_control::lower_control_next_turn,
    ),
    (
        "create_compiled_emblem",
        crate::lowering::instructions::control_stack_turns::emblems::lower_create_compiled_emblem,
    ),
    (
        "schedule_fixed_object_action",
        crate::lowering::delayed_trigger::scheduled_actions::lower_schedule_fixed_object_action,
    ),
    ("win_game", crate::lowering::instructions::control_stack_turns::outcome_misc_tail::lower_win_game),
    (
        "grant_next_spell_cost_reduction",
        crate::lowering::costs::reductions::lower_grant_next_spell_cost_reduction,
    ),
    (
        "time_travel",
        crate::lowering::instructions::counters_tokens::time_travel::lower_time_travel,
    ),
    (
        "grant_cast_cascade",
        crate::lowering::cast_permissions::next_spell::lower_grant_cast_cascade,
    ),
    (
        "grant_next_spell_payment",
        crate::lowering::cast_permissions::next_spell::lower_grant_next_spell_payment,
    ),
    (
        "set_life_total",
        crate::lowering::instructions::damage_life::life_changes_life::lower_set_life_total_gap_w7,
    ),
    (
        "gain_control_set",
        crate::lowering::gain_control::gain_control_set::lower_gain_control_set,
    ),
    (
        "exchange_two_life_totals",
        crate::lowering::instructions::damage_life::life_changes_life::lower_exchange_two_life_totals_w7,
    ),
    (
        "cumulative_upkeep_life",
        crate::lowering::instructions::control_stack_turns::outcome_life::lower_cumulative_upkeep_life_gap_w7,
    ),
    ("lose_game", crate::lowering::instructions::control_stack_turns::outcome_life::lower_lose_game_gap_w7),
    (
        "exchange_life_and_source_characteristic",
        crate::lowering::instructions::damage_life::life_changes_life::lower_exchange_life_and_source_characteristic_w7,
    ),
    (
        "tap_any_number_creatures_gain_life",
        crate::lowering::instructions::damage_life::life_changes_life::lower_tap_any_number_creatures_gain_life_gap_w7,
    ),
    (
        "choose_creature_type",
        crate::lowering::choose_option::designations::lower_choose_creature_type,
    ),
    (
        "choose_target_basic_land_type",
        crate::lowering::instructions::modifiers_keywords::type_grants::lower_choose_target_basic_land_type,
    ),
    (
        "choose_permanents_to_keep_by_type",
        super::choose_option::modes::lower_unsupported_modal_choice_opcode,
    ),
    (
        "retarget_stack_item",
        super::choose_option::modes::lower_unsupported_modal_choice_opcode,
    ),
    (
        "all_player_turn_rule",
        super::choose_option::modes::lower_unsupported_modal_choice_opcode,
    ),
    (
        "public_planar_vote",
        super::choose_option::modes::lower_unsupported_modal_choice_opcode,
    ),
    (
        "choose_control_recipient",
        super::choose_option::modes::lower_unsupported_modal_choice_opcode,
    ),
    (
        "choose_card_name",
        super::choose_option::modes::lower_unsupported_modal_choice_opcode,
    ),
    (
        "prohibit_casting_until_end_of_turn",
        crate::lowering::cast_permissions::restrictions::lower_prohibit_casting_until_end_of_turn_fail_closed,
    ),
    (
        "add_subtype",
        crate::lowering::instructions::modifiers_keywords::type_grants_modifiers_pump::lower_add_subtype_fail_closed,
    ),
    (
        "slaughter_the_strong_keep_power",
        crate::lowering::choose_option::keep_permanents::lower_slaughter_the_strong_fail_closed,
    ),
    (
        "exile_death_then_create_linked_copy",
        crate::lowering::linked_exile::death_copy::lower_exile_death_then_create_linked_copy,
    ),
    // Wave 8N: strictly lossless wheel discard-hands handler (reduction=none, offset=0)
    (
        "discard_hands_then_draw",
        crate::lowering::instructions::library_hand::discard_draw_hand::lower_discard_hands_then_draw_none,
    ),
    (
        "discard_draw_up_to",
        crate::lowering::instructions::library_hand::discard_draw_up_to::lower_discard_draw_up_to,
    ),
    (
        "offer_modular_counter_transfer",
        crate::lowering::instructions::counters_tokens::transfer_s01_keywords::lower_offer_modular_counter_transfer,
    ),
    (
        "offer_graft_counter_movement",
        crate::lowering::instructions::counters_tokens::sets::lower_offer_graft_counter_movement,
    ),
    (
        "choose_myriad_token_destinations",
        crate::lowering::tokens::myriad_s01_keywords::lower_choose_myriad_token_destinations,
    ),
    (
        "encore_tokens",
        crate::lowering::tokens::encore::lower_encore_tokens,
    ),
    (
        "choose_fixed_attacking_token_destinations",
        super::tokens::myriad::lower_choose_fixed_attacking_token_destinations,
    ),
    (
        "choose_attacking_token_destinations",
        super::tokens::myriad::lower_choose_attacking_token_destinations,
    ),
    ("extort", crate::lowering::triggers::spell_cast::extort::lower_extort),
    (
        "recycle_graveyards_into_libraries",
        crate::lowering::instructions::library_hand::recycle_gy_exact_ops::lower_recycle_graveyards_into_libraries,
    ),
    (
        "return_random_graveyard_cards",
        crate::lowering::instructions::zone_moves::graveyard_return_gy_exact_ops::lower_return_random_graveyard_cards,
    ),
    ("ninjutsu_entry", lower_ninjutsu_entry),
    (
        "exile_top_library_card",
        library_hand::selection::lower_exile_top,
    ),
    (
        "exile_each_opponent_library_top",
        library_hand::selection::lower_exile_each_opponent_library_top,
    ),
];

/// Lower a single source-bound effect JSON node into one canonical `Operation`.
///
/// Matches the exact signature called by `super::mod`. Callers that collect
/// derived `TokenDefinition`s should use [`lower_instruction_with_derivatives`].
pub fn lower_instruction(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let mut derivatives = Vec::new();
    lower_instruction_with_derivatives(ctx, effect, targets, &mut derivatives)
}

/// Lower a single source-bound effect JSON node into one canonical `Operation`,
/// registering any derived `TokenDefinition`s into `derivatives` via
/// `super::tokens::{lower_fixed_token, register_token}`.
pub fn lower_instruction_with_derivatives(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let map = effect
        .as_object()
        .ok_or_else(|| err("effect instruction must be a JSON object"))?;
    let op = map
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| err("effect instruction lacks a string `op` field"))?;

    let (_, handler) = OPCODE_TABLE
        .iter()
        .find(|(name, _)| *name == op)
        .ok_or_else(|| err(format!("unsupported effect instruction opcode `{op}`")))?;

    handler(ctx, map, targets, derivatives)
}

/// Lower a single source-bound effect JSON node into one canonical `Operation`,
/// passing the enclosing groups to handlers that consume a target set.
/// Positional damage and destruction can also use fixed, undivided groups.
///
/// When `target_groups` is empty or the opcode is not one of the group-aware
/// handlers, delegates identically to [`lower_instruction_with_derivatives`].
pub fn lower_instruction_with_groups(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    target_groups: &[TargetGroup],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !target_groups.is_empty() {
        let map = effect
            .as_object()
            .ok_or_else(|| err("effect instruction must be a JSON object"))?;
        let op = map
            .get("op")
            .and_then(Value::as_str)
            .ok_or_else(|| err("effect instruction lacks a string `op` field"))?;
        match op {
            "return_permanent_targets_to_owner_hand" => {
                return crate::lowering::instructions::zone_moves::bounce_bounce_multi::lower_return_permanent_targets_with_group(
                    ctx,
                    map,
                    targets,
                    target_groups,
                    derivatives,
                );
            }
            "apply_source_characteristics_until_end_of_turn"
                if str_field(map, "cards") == Some("$targets") =>
            {
                return crate::lowering::instructions::modifiers_keywords::stat_changes_modify_multi::lower_multi_target_modifier_with_group(
                    map,
                    targets,
                    target_groups,
                    ctx.schema_version,
                );
            }
            "place_counters_on_targets" => {
                return counters_tokens::sets::lower_place_counters_on_targets_with_group(
                    ctx,
                    map,
                    targets,
                    target_groups,
                    derivatives,
                );
            }
            "draw_each_player" => {
                return library_hand::draw::lower_draw_each_player_with_groups(
                    ctx,
                    map,
                    targets,
                    target_groups,
                    derivatives,
                );
            }
            "mill" if str_field(map, "players") == Some("$targets") => {
                return library_hand::mill::lower_mill_target_group(ctx, map, target_groups);
            }
            "apply_if_public_condition" => {
                return control_stack_turns::lower_conditional_with_groups(
                    ctx,
                    map,
                    targets,
                    target_groups,
                    derivatives,
                );
            }
            "damage" | "destroy" if targets.is_empty() => {
                let mut expanded = Vec::new();
                for group in target_groups {
                    let TargetCount::Fixed(count) = group.count else {
                        // Non-positional effects can still use the original handler.
                        return lower_instruction_with_derivatives(ctx, effect, targets, derivatives);
                    };
                    if count == 0
                        || group.division.is_some()
                        || group.division_spec.is_some()
                        || expanded.len() + usize::from(count) > usize::from(u8::MAX) + 1
                    {
                        return Err(err("positional targets require fixed, undivided u8 slots"));
                    }
                    expanded.extend(std::iter::repeat_n(
                        group.requirement.clone(),
                        usize::from(count),
                    ));
                }
                return lower_instruction_with_derivatives(ctx, effect, &expanded, derivatives);
            }
            _ => {}
        }
    }
    lower_instruction_with_derivatives(ctx, effect, targets, derivatives)
}

fn lower_station_instruction(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("station requires schema-v6"));
    }
    if !targets.is_empty() {
        return Err(err("station does not accept targets"));
    }
    crate::lowering::battles_vehicles::lower_station_op(&Value::Object(map.clone()))
}

fn lower_prepare_source(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !targets.is_empty() {
        return Err(err("prepare_source does not accept targets"));
    }
    let effect = Value::Object(map.clone());
    match super::layouts_extra::lower_prepare_source_operation(ctx, &effect)? {
        Some(op) => Ok(op),
        None => Err(err("prepare_source requires schema version 6+")),
    }
}

fn lower_become_saddled(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("become_saddled requires schema version 6+"));
    }
    if !targets.is_empty() {
        return Err(err("become_saddled does not accept targets"));
    }
    if map.len() != 2 || !map.contains_key("op") || !map.contains_key("card") {
        return Err(err("become_saddled requires exact keys: op, card"));
    }
    if str_field(map, "card") != Some("$source.zone_object") {
        return Err(err(
            "become_saddled requires card == \"$source.zone_object\"",
        ));
    }
    Ok(Operation::BecomeSaddled)
}

fn lower_require_blocking_this_combat(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "require_blocking_this_combat requires schema version 6+",
        ));
    }
    if map.len() != 4
        || !map.contains_key("op")
        || !map.contains_key("attacker")
        || !map.contains_key("blocker")
        || !map.contains_key("untap_blocker")
    {
        return Err(err(
            "require_blocking_this_combat requires exact keys: op, attacker, blocker, untap_blocker",
        ));
    }
    if str_field(map, "attacker") != Some("$source.zone_object") {
        return Err(err(
            "require_blocking_this_combat requires attacker == \"$source.zone_object\"",
        ));
    }
    if str_field(map, "blocker") != Some("$target.0") {
        return Err(err(
            "require_blocking_this_combat requires blocker == \"$target.0\"",
        ));
    }
    if targets.len() != 1 {
        return Err(err(
            "require_blocking_this_combat requires exactly 1 target",
        ));
    }
    let untap_blocker = map
        .get("untap_blocker")
        .and_then(Value::as_bool)
        .ok_or_else(|| err("require_blocking_this_combat requires boolean `untap_blocker`"))?;
    let op = Operation::RequireBlockingThisCombat {
        blocker: 0,
        untap_blocker,
    };
    op.validate()
        .map_err(|e| err(format!("require_blocking_this_combat invalid: {e}")))?;
    Ok(op)
}

fn lower_ninjutsu_entry(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("ninjutsu_entry requires artifact schema version 6"));
    }
    if !targets.is_empty() {
        return Err(err("ninjutsu_entry must not declare targets"));
    }
    if map.len() != 2
        || map.get("op").and_then(Value::as_str) != Some("ninjutsu_entry")
        || map.get("attack_target").and_then(Value::as_str) != Some("$context.fixed_combat_return")
    {
        return Err(err(
            "ninjutsu_entry requires closed {op, attack_target: \"$context.fixed_combat_return\"}",
        ));
    }
    Ok(Operation::NinjutsuEntry)
}

#[cfg(test)]
mod tests;
