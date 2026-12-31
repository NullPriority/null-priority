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
use _np_rules_native::game::artifacts::action_targets::{TargetGroup, TargetRequirement};
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;
use super::context::{LoweringContext, LoweringResult, err, str_field};
pub use super::quantities::lower_counter_kind;

mod control_stack_turns;
mod counters_tokens;
mod damage_life;
mod helpers;
mod library_hand;
mod modifiers_keywords;
mod permanent_state;
mod zone_moves;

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
        super::w9_gy_exact_ops::lower_return_graveyard_targets_to_owner_hand,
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
    ("reanimate_targets", lower_reanimate_targets),
    ("unearth", super::w7_inst_graveyard_mill::lower_unearth),
    ("self_zone_move", lower_self_zone_move),
    ("shuffle_into_library", lower_shuffle_into_library),
    (
        "target_permanent_shuffle_reveal",
        lower_target_permanent_shuffle_reveal,
    ),
    // Counters
    ("place_counters", lower_place_counters),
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
    ("untap_targets", super::w9_combat_extra::lower_untap_targets),
    ("regenerate", lower_regenerate),
    (
        "grant_declaration_restriction_until_end_of_turn",
        lower_declaration_restriction,
    ),
    // Library & hand selection
    ("scry", lower_scry),
    ("surveil", lower_surveil),
    ("mill", lower_mill),
    ("explore", lower_explore),
    ("search", lower_search),
    ("order_library_top", lower_order_library_top),
    ("fixed_library_selection", lower_fixed_library_selection),
    (
        "shuffle_controller_library",
        lower_shuffle_controller_library,
    ),
    ("fixed_impulse_access", lower_fixed_impulse_access),
    (
        "reveal_controller_library_top_for_placement",
        lower_reveal_land_or_hand,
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
    ("become_monarch", super::w9_misc_tail::lower_become_monarch),
    ("endure", super::w9_misc_tail::lower_endure),
    ("prohibit_next_untap", lower_prohibit_next_untap_with_w7),
    (
        "etb_hand_exile_until_ltb_return",
        super::w9_hand_inspection::lower_etb_hand_exile_until_ltb_return,
    ),
    ("exile_all", super::w9_bounce_exile_destroy::lower_exile_all),
    (
        "return_to_hand",
        super::w9_bounce_exile_destroy::lower_return_to_hand,
    ),
    (
        "return_all",
        super::w9_bounce_exile_destroy::lower_return_all,
    ),
    ("sacrifice", super::w9_bounce_exile_destroy::lower_sacrifice),
    ("tuck", super::w9_bounce_exile_destroy::lower_tuck),
    (
        "return_from_graveyard",
        super::w9_reanimate_gy::lower_return_from_graveyard,
    ),
    (
        "exile_graveyard",
        super::w9_reanimate_gy::lower_exile_graveyard,
    ),
    (
        "exile_from_graveyard",
        super::w9_reanimate_gy::lower_exile_from_graveyard,
    ),
    (
        "mill_and_return",
        super::w9_reanimate_gy::lower_mill_and_return,
    ),
    (
        "modify_stats",
        super::w9_damage_modifiers::lower_source_or_target_stats_w9,
    ),
    (
        "modify_source",
        super::w9_damage_modifiers::lower_source_or_target_stats_w9,
    ),
    (
        "modify_selection",
        super::w9_damage_modifiers::lower_selection_modifier_w9,
    ),
    (
        "grant_keyword",
        super::w9_damage_modifiers::lower_grant_keyword_w9,
    ),
    (
        "damage_each_creature",
        super::w9_damage_modifiers::lower_damage_batch_w9,
    ),
    (
        "damage_batch",
        super::w9_damage_modifiers::lower_damage_batch_w9,
    ),
    ("fixed_bolster", super::w9_counters_sets::lower_bolster),
    ("bolster", super::w9_counters_sets::lower_bolster),
    (
        "fixed_self_counter_keyword_action",
        super::w9_counters_sets::lower_adapt,
    ),
    ("adapt", super::w9_counters_sets::lower_adapt),
    (
        "place_counter_batch",
        super::w9_counters_sets::lower_place_counter_batch,
    ),
    (
        "place_counters_on_targets",
        super::w9_counters_sets::lower_place_counters_on_targets,
    ),
    (
        "create_token_batch",
        super::w9_tokens_batch::lower_create_token_batch,
    ),
    (
        "create_token_copy",
        super::w9_tokens_batch::lower_create_token_copy,
    ),
    (
        "copy_stack_item",
        super::w9_exact_copy_phase_ops::lower_copy_stack_item,
    ),
    ("phase_out_permanent", lower_phase_out_permanent_with_w7),
    (
        "create_distributed_tokens",
        super::w9_tokens_batch::lower_create_distributed_tokens,
    ),
    ("amass", super::w9_counters_sets::lower_amass),
    (
        "remove_counters",
        super::w9_counters_sets::lower_remove_counters,
    ),
    (
        "move_counters",
        super::w9_counters_sets::lower_move_counters,
    ),
    (
        "move_fixed_counter",
        super::w9_counters_sets::lower_move_counters,
    ),
    (
        "double_counters",
        super::w9_counters_sets::lower_double_counters,
    ),
    (
        "double_counters_on_targets",
        super::w9_counters_sets::lower_double_counters,
    ),
    ("death_return_with_counter", lower_death_return_with_counter),
    ("populate", lower_populate),
    ("incubate", lower_incubate),
    ("create_token_then_counters", lower_create_token_then_counters),
    ("choose_damage_source", lower_choose_damage_source),
    (
        "copy_until_end_of_turn",
        super::w9_copy_clone_phase::lower_become_copy,
    ),
    ("prepare_source", lower_prepare_source),
    (
        "add_types_until_end_of_turn",
        lower_add_types_until_end_of_turn_adapter,
    ),
    // Wave 7O: register closed w9_combat_extra lowerers (CR 701.38/701.29/701.60/701.34)
    ("goad", super::w9_combat_extra::lower_goad),
    ("detain", super::w9_combat_extra::lower_detain),
    ("detain_permanents", super::w9_combat_extra::lower_detain),
    ("suspect", super::w9_combat_extra::lower_suspect),
    ("suspect_permanent", super::w9_combat_extra::lower_suspect),
    ("manifest", super::w9_combat_extra::lower_manifest),
    ("manifest_card", super::w9_combat_extra::lower_manifest),
    ("connive", super::w9_combat_extra::lower_connive),
    // Wave 7I integrated handlers (new OPCODE_TABLE entries; zero duplicates)
    (
        "put_hand_cards_on_library_top",
        super::w9_misc_tail::lower_put_hand_cards_on_library_top,
    ),
    ("fabricate", super::w7_inst_misc_tail::lower_fabricate),
    (
        "move_if_in_zone",
        super::w7_inst_misc_tail::lower_move_if_in_zone,
    ),
    ("tap_targets", super::w7_inst_combat_tap::lower_tap_targets),
    (
        "choose_untap_lands",
        super::w7_inst_combat_tap::lower_choose_untap_lands,
    ),
    (
        "opponent_choose_lone_blocker",
        super::w7_inst_combat_tap::lower_opponent_choose_lone_blocker,
    ),
    (
        "require_blocking_this_combat",
        lower_require_blocking_this_combat,
    ),
    (
        "temporary_protected_attack_payment",
        super::w7_inst_combat_tap::lower_temporary_protected_attack_payment,
    ),
    (
        "offer_optional_counter_placement",
        super::w7_inst_counters::lower_offer_optional_counter_placement,
    ),
    (
        "counter_all_subtype",
        super::w7_inst_counters::lower_counter_all_subtype,
    ),
    (
        "exile_permanent_targets",
        super::w7_inst_exile_phase::lower_exile_permanent_targets,
    ),
    (
        "return_permanent_targets_to_owner_hand",
        super::w7_inst_exile_phase::lower_return_permanent_targets_to_owner_hand,
    ),
    (
        "fixed_hand_inspection",
        super::w7_inst_draw_hand::lower_fixed_hand_inspection_delegate,
    ),
    (
        "choose_champion_exile",
        super::w7_inst_exile_phase::lower_choose_champion_exile,
    ),
    (
        "return_champion_exile",
        super::w7_inst_exile_phase::lower_return_champion_exile,
    ),
    (
        "hideaway_linked_play",
        super::w7_inst_exile_phase::lower_hideaway_linked_play,
    ),
    (
        "choose_target_player_graveyard_exile",
        super::w7_inst_exile_phase::lower_choose_target_player_graveyard_exile,
    ),
    (
        "exile_until_nonland_then_cast",
        super::w7_inst_exile_phase::lower_exile_until_nonland_then_cast,
    ),
    (
        "exile_until_instant_or_sorcery",
        super::w7_inst_exile_phase::lower_exile_until_instant_or_sorcery,
    ),
    (
        "exile_public_graveyard_card_branch",
        super::w7_inst_exile_phase::lower_exile_public_graveyard_card_branch,
    ),
    (
        "linked_borg_assimilation",
        super::w7_inst_exile_phase::lower_linked_borg_assimilation,
    ),
    (
        "exile_graveyard_cards_and_cast_copies",
        super::w7_inst_exile_phase::lower_exile_graveyard_cards_and_cast_copies,
    ),
    (
        "exile_opponents_graveyards_for_turn_cast",
        super::w7_inst_exile_phase::lower_exile_opponents_graveyards_for_turn_cast,
    ),
    (
        "destroy_targets",
        super::w7_inst_removal_sac::lower_destroy_targets,
    ),
    (
        "give_control",
        super::w7_inst_control_attach::lower_give_control,
    ),
    (
        "exchange_permanent_control",
        super::w7_inst_control_attach::lower_exchange_permanent_control,
    ),
    (
        "restore_owner_control",
        super::w7_inst_control_attach::lower_restore_owner_control,
    ),
    (
        "control_next_turn",
        super::w7_inst_control_attach::lower_control_next_turn,
    ),
    (
        "create_compiled_emblem",
        super::w7_inst_flow_special::lower_create_compiled_emblem,
    ),
    (
        "schedule_fixed_object_action",
        super::w7_inst_flow_special::lower_schedule_fixed_object_action,
    ),
    ("win_game", super::w9_misc_tail::lower_win_game),
    (
        "grant_next_spell_cost_reduction",
        super::w7_inst_flow_special::lower_grant_next_spell_cost_reduction,
    ),
    (
        "time_travel",
        super::w7_inst_flow_special::lower_time_travel,
    ),
    (
        "grant_cast_cascade",
        super::w7_inst_flow_special::lower_grant_cast_cascade,
    ),
    (
        "grant_next_spell_payment",
        super::w7_inst_flow_special::lower_grant_next_spell_payment,
    ),
    (
        "set_life_total",
        super::w7_inst_life::lower_set_life_total_gap_w7,
    ),
    (
        "gain_control_set",
        super::w7_inst_life::lower_gain_control_set_gap_w7,
    ),
    (
        "exchange_two_life_totals",
        super::w7_inst_life::lower_exchange_two_life_totals_gap_w7,
    ),
    (
        "cumulative_upkeep_life",
        super::w7_inst_life::lower_cumulative_upkeep_life_gap_w7,
    ),
    ("lose_game", super::w7_inst_life::lower_lose_game_gap_w7),
    (
        "exchange_life_and_source_characteristic",
        super::w7_inst_life::lower_exchange_life_and_source_characteristic_gap_w7,
    ),
    (
        "tap_any_number_creatures_gain_life",
        super::w7_inst_life::lower_tap_any_number_creatures_gain_life_gap_w7,
    ),
    (
        "choose_creature_type",
        super::w8_inst_emblems_choice::lower_choose_creature_type,
    ),
    (
        "choose_target_basic_land_type",
        super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode,
    ),
    (
        "choose_permanents_to_keep_by_type",
        super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode,
    ),
    (
        "retarget_stack_item",
        super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode,
    ),
    (
        "all_player_turn_rule",
        super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode,
    ),
    (
        "public_planar_vote",
        super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode,
    ),
    (
        "choose_control_recipient",
        super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode,
    ),
    (
        "choose_card_name",
        super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode,
    ),
    (
        "prohibit_casting_until_end_of_turn",
        super::w7_inst_modifiers_pump::lower_prohibit_casting_until_end_of_turn_fail_closed,
    ),
    (
        "add_subtype",
        super::w7_inst_modifiers_pump::lower_add_subtype_fail_closed,
    ),
    (
        "slaughter_the_strong_keep_power",
        super::w7_inst_modifiers_pump::lower_slaughter_the_strong_fail_closed,
    ),
    (
        "exile_death_then_create_linked_copy",
        super::w7_inst_tokens_transform::lower_exile_death_then_create_linked_copy,
    ),
    // Wave 8N: strictly lossless wheel discard-hands handler (reduction=none, offset=0)
    (
        "discard_hands_then_draw",
        super::w7_inst_draw_hand::lower_discard_hands_then_draw_none,
    ),
    (
        "offer_modular_counter_transfer",
        super::w8_s01_keywords::lower_offer_modular_counter_transfer,
    ),
    (
        "choose_myriad_token_destinations",
        super::w8_s01_keywords::lower_choose_myriad_token_destinations,
    ),
    (
        "choose_fixed_attacking_token_destinations",
        super::w9_tokens_batch::lower_choose_fixed_attacking_token_destinations,
    ),
    (
        "choose_attacking_token_destinations",
        super::w9_tokens_batch::lower_choose_attacking_token_destinations,
    ),
    ("extort", super::w8_s01_keywords::lower_extort),
    (
        "recycle_graveyards_into_libraries",
        super::w9_gy_exact_ops::lower_recycle_graveyards_into_libraries,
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
/// passing through enclosing `target_groups` for V6+ ranged multi-target ops
/// (`return_permanent_targets_to_owner_hand`,
/// `apply_source_characteristics_until_end_of_turn`, and
/// `place_counters_on_targets`).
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
                return super::w8_bounce_multi::lower_return_permanent_targets_with_group(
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
                return super::w8_inst_modify_multi::lower_multi_target_modifier_with_group(
                    map,
                    targets,
                    target_groups,
                    ctx.schema_version,
                );
            }
            "place_counters_on_targets" => {
                return super::w9_counters_sets::lower_place_counters_on_targets_with_group(
                    ctx,
                    map,
                    targets,
                    target_groups,
                    derivatives,
                );
            }
            _ => {}
        }
    }
    lower_instruction_with_derivatives(ctx, effect, targets, derivatives)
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

#[cfg(test)]
mod tests;
