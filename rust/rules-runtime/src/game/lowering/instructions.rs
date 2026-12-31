//! Unified table-driven Rust V6 instruction lowerer.
//!
//! Consolidates the eight Python lowering modules (`instructions.py`,
//! `ordered.py`, `recipients.py`, `target_followon.py`, `allocated_damage.py`,
//! `library.py`, `private_sequence.py`, `public_zone.py`) into one cohesive
//! dispatcher that constructs `crate::game::artifacts::*` values directly with
//! zero mirror structs, zero card-name dispatch, and zero silent fallbacks.
//!
//! Primary entrypoint matches `lowering::mod`:
//! - `pub fn lower_instruction(ctx: &LoweringContext<'_>, effect: &Value, targets: &[TargetRequirement]) -> LoweringResult<Operation>`
//! Derivative-collecting entrypoint:
//! - `pub fn lower_instruction_with_derivatives(ctx: &LoweringContext<'_>, effect: &Value, targets: &[TargetRequirement], derivatives: &mut Vec<TokenDefinition>) -> LoweringResult<Operation>`

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::{TargetGroupId, TargetRequirement};
use crate::game::artifacts::allocated_damage::AllocatedDamage;
use crate::game::artifacts::cost::CostSlotId;
use crate::game::artifacts::instruction::{
    EntryCounterOperand, LinkedReturnDestination, Operation, PublicZoneSelection, RecipientRef,
    TokenCleanup,
};
use crate::game::artifacts::instruction_path::{
    EffectCondition, InstructionBranch, MAX_CHILD_DEPTH,
};
use crate::game::artifacts::library::{
    BasicLandDestination, ImpulseDuration, LibraryInstruction, MillPlayer,
};
use crate::game::artifacts::object_predicate::{
    ControllerRelation, MAX_ANY_OF_BRANCHES, ObjectPredicate,
};
use crate::game::artifacts::private_selection::{
    ApnapAction, ApnapSelection, ApnapZone, HandSelection, LandPlacement, LandSearch, LandSelector,
    LibraryRestDestination, LibrarySelection,
};
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef, EffectiveStat};
use crate::game::artifacts::recipient::{
    CompanionGain, DamageBatch, DestructionBatch, LifeBatch, OptionalControlled,
    RegenerationPolicy,
};
use crate::game::artifacts::{CardType, Keyword, ManaCost, TokenDefinition};
use crate::game::combat::creature_damage::CreatureDamageMode;
use crate::game::layers::Modifier;
use crate::game::state::{ExileLinkLifetime, PlayerCounterName, Zone};

use super::combat_restrictions;
use super::context::{LoweringContext, LoweringError, LoweringResult, keyword_from_name};
use super::input::AbilityIR;
use super::predicates::{
    lower_mana_value_filter, lower_object_predicate, lower_object_predicate_ext, parse_card_type,
};
pub use super::quantities::lower_counter_kind;
use super::quantities::{
    amount_binding_id, lower_amount_with_bindings, lower_modifier_keywords,
    lower_paired_stat_aggregate, lower_public_condition,
};
use super::targets::{is_creature_target_list, is_permanent_target_list};
use super::tokens::{
    extract_token_creation_options, is_token_copy_effect, lower_fixed_token, register_token,
    validate_token_copy_effect,
};
use super::w9_copy_spec_mishra::{
    CopySpecOrigin, merge_copy_spec_cleanup, parse_extended_copy_spec,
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
    ("return_graveyard_card_to_owner_hand", lower_return_graveyard_to_hand),
    ("return_graveyard_targets_to_owner_hand", super::w9_gy_exact_ops::lower_return_graveyard_targets_to_owner_hand),
    ("exile", lower_exile),
    ("exile_permanent", lower_exile_permanent),
    ("exile_public_graveyard_card", lower_exile_public_graveyard_card),
    ("exile_public_graveyard_targets", lower_exile_public_graveyard_targets_with_w7),
    ("exile_public_graveyard_card_result", lower_exile_public_graveyard_card_result),
    ("reanimate", lower_reanimate),
    ("reanimate_targets", lower_reanimate_targets),
    ("self_zone_move", lower_self_zone_move),
    ("shuffle_into_library", lower_shuffle_into_library),
    ("target_permanent_shuffle_reveal", lower_target_permanent_shuffle_reveal),
    // Counters
    ("place_counters", lower_place_counters),
    ("place_counters_on_set", lower_place_counters_on_set),
    ("place_player_counters", lower_place_player_counters),
    ("remove_all_counters", lower_remove_all_counters),
    // Tokens & Living Weapon
    ("create_token", lower_create_token),
    ("create_token_then_attach_source", lower_living_weapon),
    // Continuous temporary modifiers
    ("modify_stats_until_end_of_turn", lower_target_or_source_modifier),
    ("grant_keyword_until_end_of_turn", lower_target_or_source_modifier),
    ("apply_source_characteristics_until_end_of_turn", lower_source_modifier),
    ("modify_all_matching_permanents_until_end_of_turn", lower_selection_modifier),
    // Tap / untap / regenerate / combat declaration restrictions
    ("tap", lower_tap),
    ("untap", lower_untap),
    ("untap_targets", super::w9_combat_extra::lower_untap_targets),
    ("regenerate", lower_regenerate),
    ("grant_declaration_restriction_until_end_of_turn", lower_declaration_restriction),
    // Library & hand selection
    ("scry", lower_scry),
    ("surveil", lower_surveil),
    ("mill", lower_mill),
    ("explore", lower_explore),
    ("search", lower_search),
    ("order_library_top", lower_order_library_top),
    ("fixed_library_selection", lower_fixed_library_selection),
    ("shuffle_controller_library", lower_shuffle_controller_library),
    ("fixed_impulse_access", lower_fixed_impulse_access),
    ("reveal_controller_library_top_for_placement", lower_reveal_land_or_hand),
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
    ("choose_controlled_attachment_set", lower_controlled_attachment_set),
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
    ("create_damage_prevention_shield", super::prevention::lower_create_damage_prevention_shield),
    ("gain_control", super::gain_control::lower_gain_control),
    ("set_public_tap_state", super::tap_state::lower_set_public_tap_state),
    ("choose_option", lower_choose_option_with_w7),
    ("choose_objects", lower_choose_objects_with_w7),
    ("delayed_trigger", super::delayed_trigger::lower_delayed_trigger),
    ("mana", super::mana_op::lower_mana),
    ("move", super::move_ops::lower_move),
    ("move_to_owner_library", super::move_ops::lower_move_to_owner_library),
    ("move_source_to_owner_zone", super::move_ops::lower_move_source_to_owner_zone),
    ("discard_whole_hand", super::move_ops::lower_discard_whole_hands),
    ("discard_whole_hands", lower_discard_whole_hands_w9_fallback),
    ("discard_random_hand", super::move_ops::lower_discard_random_cards),
    ("discard_random_cards", super::move_ops::lower_discard_random_cards),
    ("discard_hands", lower_discard_hands_w9_fallback),
    ("search_named_library_or_graveyard", super::move_ops::lower_search_named_library_or_graveyard),
    ("offer_optional_payment", lower_offer_optional_payment_with_w7),
    ("proliferate", super::batch_ops::lower_proliferate),
    ("exploit", super::batch_ops::lower_exploit),
    ("tempt_with_the_ring", super::batch_ops::lower_tempt_with_the_ring),
    ("cumulative_upkeep", super::batch_ops::lower_cumulative_upkeep),
    ("counter_stack_followup", super::batch_ops::lower_counter_stack_followup),
    ("resolve_stack_counter_followup", super::batch_ops::lower_counter_stack_followup),
    ("counter_spell", super::batch_ops::lower_counter_stack_followup),
    ("choose_mana", super::batch_ops::lower_choose_mana),
    // Wave 9 lowered opcodes (new registrations)
    ("become_monarch", super::w9_misc_tail::lower_become_monarch),
    ("endure", super::w9_misc_tail::lower_endure),
    ("prohibit_next_untap", lower_prohibit_next_untap_with_w7),
    ("etb_hand_exile_until_ltb_return", super::w9_hand_inspection::lower_etb_hand_exile_until_ltb_return),
    ("exile_all", super::w9_bounce_exile_destroy::lower_exile_all),
    ("return_to_hand", super::w9_bounce_exile_destroy::lower_return_to_hand),
    ("return_all", super::w9_bounce_exile_destroy::lower_return_all),
    ("sacrifice", super::w9_bounce_exile_destroy::lower_sacrifice),
    ("tuck", super::w9_bounce_exile_destroy::lower_tuck),
    ("return_from_graveyard", super::w9_reanimate_gy::lower_return_from_graveyard),
    ("exile_graveyard", super::w9_reanimate_gy::lower_exile_graveyard),
    ("exile_from_graveyard", super::w9_reanimate_gy::lower_exile_from_graveyard),
    ("mill_and_return", super::w9_reanimate_gy::lower_mill_and_return),
    ("modify_stats", super::w9_damage_modifiers::lower_source_or_target_stats_w9),
    ("modify_source", super::w9_damage_modifiers::lower_source_or_target_stats_w9),
    ("modify_selection", super::w9_damage_modifiers::lower_selection_modifier_w9),
    ("grant_keyword", super::w9_damage_modifiers::lower_grant_keyword_w9),
    ("damage_each_creature", super::w9_damage_modifiers::lower_damage_batch_w9),
    ("damage_batch", super::w9_damage_modifiers::lower_damage_batch_w9),
    ("fixed_bolster", super::w9_counters_sets::lower_bolster),
    ("bolster", super::w9_counters_sets::lower_bolster),
    ("fixed_self_counter_keyword_action", super::w9_counters_sets::lower_adapt),
    ("adapt", super::w9_counters_sets::lower_adapt),
    ("place_counter_batch", super::w9_counters_sets::lower_place_counter_batch),
    ("place_counters_on_targets", super::w9_counters_sets::lower_place_counters_on_targets),
    ("create_token_batch", super::w9_tokens_batch::lower_create_token_batch),
    ("create_token_copy", super::w9_tokens_batch::lower_create_token_copy),
    ("copy_stack_item", super::w9_exact_copy_phase_ops::lower_copy_stack_item),
    ("phase_out_permanent", lower_phase_out_permanent_with_w7),
    ("create_distributed_tokens", super::w9_tokens_batch::lower_create_distributed_tokens),
    ("amass", super::w9_counters_sets::lower_amass),
    ("death_return_with_counter", lower_death_return_with_counter),
    ("populate", lower_populate),
    ("add_types_until_end_of_turn", lower_add_types_until_end_of_turn_adapter),
    // Wave 7O: register closed w9_combat_extra lowerers (CR 701.38/701.29/701.60/701.34)
    ("goad", super::w9_combat_extra::lower_goad),
    ("detain", super::w9_combat_extra::lower_detain),
    ("detain_permanents", super::w9_combat_extra::lower_detain),
    ("suspect", super::w9_combat_extra::lower_suspect),
    ("suspect_permanent", super::w9_combat_extra::lower_suspect),
    ("manifest", super::w9_combat_extra::lower_manifest),
    ("manifest_card", super::w9_combat_extra::lower_manifest),
    // Wave 7I integrated handlers (new OPCODE_TABLE entries; zero duplicates)
    ("put_hand_cards_on_library_top", super::w9_misc_tail::lower_put_hand_cards_on_library_top),
    ("fabricate", super::w7_inst_misc_tail::lower_fabricate),
    ("move_if_in_zone", super::w7_inst_misc_tail::lower_move_if_in_zone),
    ("tap_targets", super::w7_inst_combat_tap::lower_tap_targets),
    ("choose_untap_lands", super::w7_inst_combat_tap::lower_choose_untap_lands),
    ("opponent_choose_lone_blocker", super::w7_inst_combat_tap::lower_opponent_choose_lone_blocker),
    ("temporary_protected_attack_payment", super::w7_inst_combat_tap::lower_temporary_protected_attack_payment),
    ("offer_optional_counter_placement", super::w7_inst_counters::lower_offer_optional_counter_placement),
    ("counter_all_subtype", super::w7_inst_counters::lower_counter_all_subtype),
    ("exile_permanent_targets", super::w7_inst_exile_phase::lower_exile_permanent_targets),
    ("return_permanent_targets_to_owner_hand", super::w7_inst_exile_phase::lower_return_permanent_targets_to_owner_hand),
    ("fixed_hand_inspection", super::w7_inst_draw_hand::lower_fixed_hand_inspection_delegate),
    ("choose_champion_exile", super::w7_inst_exile_phase::lower_choose_champion_exile),
    ("return_champion_exile", super::w7_inst_exile_phase::lower_return_champion_exile),
    ("hideaway_linked_play", super::w7_inst_exile_phase::lower_hideaway_linked_play),
    ("choose_target_player_graveyard_exile", super::w7_inst_exile_phase::lower_choose_target_player_graveyard_exile),
    ("exile_until_nonland_then_cast", super::w7_inst_exile_phase::lower_exile_until_nonland_then_cast),
    ("exile_until_instant_or_sorcery", super::w7_inst_exile_phase::lower_exile_until_instant_or_sorcery),
    ("exile_public_graveyard_card_branch", super::w7_inst_exile_phase::lower_exile_public_graveyard_card_branch),
    ("linked_borg_assimilation", super::w7_inst_exile_phase::lower_linked_borg_assimilation),
    ("exile_graveyard_cards_and_cast_copies", super::w7_inst_exile_phase::lower_exile_graveyard_cards_and_cast_copies),
    ("exile_opponents_graveyards_for_turn_cast", super::w7_inst_exile_phase::lower_exile_opponents_graveyards_for_turn_cast),
    ("destroy_targets", super::w7_inst_removal_sac::lower_destroy_targets),
    ("give_control", super::w7_inst_control_attach::lower_give_control),
    ("exchange_permanent_control", super::w7_inst_control_attach::lower_exchange_permanent_control),
    ("restore_owner_control", super::w7_inst_control_attach::lower_restore_owner_control),
    ("control_next_turn", super::w7_inst_control_attach::lower_control_next_turn),
    ("create_compiled_emblem", super::w7_inst_flow_special::lower_create_compiled_emblem),
    ("schedule_fixed_object_action", super::w7_inst_flow_special::lower_schedule_fixed_object_action),
    ("win_game", super::w7_inst_flow_special::lower_win_game),
    ("grant_next_spell_cost_reduction", super::w7_inst_flow_special::lower_grant_next_spell_cost_reduction),
    ("time_travel", super::w7_inst_flow_special::lower_time_travel),
    ("grant_cast_cascade", super::w7_inst_flow_special::lower_grant_cast_cascade),
    ("grant_next_spell_payment", super::w7_inst_flow_special::lower_grant_next_spell_payment),
    ("set_life_total", super::w7_inst_life::lower_set_life_total_gap_w7),
    ("gain_control_set", super::w7_inst_life::lower_gain_control_set_gap_w7),
    ("exchange_two_life_totals", super::w7_inst_life::lower_exchange_two_life_totals_gap_w7),
    ("cumulative_upkeep_life", super::w7_inst_life::lower_cumulative_upkeep_life_gap_w7),
    ("lose_game", super::w7_inst_life::lower_lose_game_gap_w7),
    ("exchange_life_and_source_characteristic", super::w7_inst_life::lower_exchange_life_and_source_characteristic_gap_w7),
    ("tap_any_number_creatures_gain_life", super::w7_inst_life::lower_tap_any_number_creatures_gain_life_gap_w7),
    ("choose_creature_type", super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode),
    ("choose_target_basic_land_type", super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode),
    ("choose_permanents_to_keep_by_type", super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode),
    ("retarget_stack_item", super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode),
    ("all_player_turn_rule", super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode),
    ("public_planar_vote", super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode),
    ("choose_control_recipient", super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode),
    ("choose_card_name", super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode),
    ("prohibit_casting_until_end_of_turn", super::w7_inst_modifiers_pump::lower_prohibit_casting_until_end_of_turn_fail_closed),
    ("add_subtype", super::w7_inst_modifiers_pump::lower_add_subtype_fail_closed),
    ("slaughter_the_strong_keep_power", super::w7_inst_modifiers_pump::lower_slaughter_the_strong_fail_closed),
    ("exile_death_then_create_linked_copy", super::w7_inst_tokens_transform::lower_exile_death_then_create_linked_copy),
    // Wave 8N: strictly lossless wheel discard-hands handler (reduction=none, offset=0)
    ("discard_hands_then_draw", super::w7_inst_draw_hand::lower_discard_hands_then_draw_none),
];

fn lower_death_return_with_counter(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use crate::game::artifacts::instruction::CounterKind;

    if ctx.schema_version < 6 {
        return Err(err("death_return_with_counter requires schema version 6+"));
    }
    if !targets.is_empty() {
        return Err(err("death_return_with_counter does not accept targets"));
    }
    require_exact_keys(
        map,
        &[
            "op",
            "card",
            "departure_counters",
            "entry_counter",
            "expected_zone_change_counter",
            "player",
            "prohibited_counter",
            "rule_id",
            "source",
        ],
    )?;
    if str_field(map, "card") != Some("$source")
        || str_field(map, "departure_counters") != Some("$context.death_return_counter_snapshot")
        || str_field(map, "expected_zone_change_counter")
            != Some("$context.card_zone_change_counter")
        || str_field(map, "player") != Some("$controller")
        || str_field(map, "source") != Some("$stack")
    {
        return Err(err(
            "death_return_with_counter requires exact source, snapshot, zone-change counter, player, and stack bindings",
        ));
    }
    let entry_counter_str = str_field(map, "entry_counter")
        .ok_or_else(|| err("death_return_with_counter `entry_counter` must be a string"))?;
    let prohibited_counter_str = str_field(map, "prohibited_counter")
        .ok_or_else(|| err("death_return_with_counter `prohibited_counter` must be a string"))?;
    if entry_counter_str != prohibited_counter_str {
        return Err(err(
            "death_return_with_counter requires `entry_counter` to match `prohibited_counter`",
        ));
    }
    let rule_id = str_field(map, "rule_id")
        .ok_or_else(|| err("death_return_with_counter `rule_id` must be a string"))?;
    let entry_counter = match (rule_id, entry_counter_str) {
        ("702.79a", "-1/-1") => CounterKind::MinusOneMinusOne,
        ("702.93a", "+1/+1") => CounterKind::PlusOnePlusOne,
        _ => {
            return Err(err(format!(
                "death_return_with_counter unsupported rule_id/counter pair `{rule_id}` / `{entry_counter_str}`"
            )));
        }
    };
    Ok(Operation::DeathReturnWithCounter { entry_counter })
}

fn lower_populate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("populate requires schema version 6+"));
    }
    require_exact_keys(map, &["op"])?;
    Ok(Operation::Populate)
}

fn lower_discard_whole_hands_w9_fallback(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match super::move_ops::lower_discard_whole_hands(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => super::w9_life_discard_draw::lower_discard_whole_hands_w9(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

fn lower_discard_hands_w9_fallback(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match super::move_ops::lower_discard_hands(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => super::w9_life_discard_draw::lower_discard_whole_hands_w9(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

fn lower_exile_public_graveyard_targets_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match super::w9_gy_exact_ops::lower_exile_public_graveyard_targets(
        ctx,
        map,
        targets,
        derivatives,
    ) {
        Ok(op) => Ok(op),
        Err(existing_err) => super::w7_inst_exile_phase::lower_exile_public_graveyard_targets(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

fn lower_phase_out_permanent_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match super::w9_exact_copy_phase_ops::lower_phase_out_permanent(ctx, map, targets, derivatives)
    {
        Ok(op) => Ok(op),
        Err(existing_err) => super::w7_inst_exile_phase::lower_phase_out_permanent_v6(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

fn lower_choose_option_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match super::choose_option::lower_choose_option(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w7_inst_graveyard_mill::lower_entry_return_payment(
                ctx,
                map,
                targets,
                derivatives,
            )
            .or_else(|_| {
                super::w7_inst_combat_tap::lower_reselect_attack_batch(
                    ctx,
                    map,
                    targets,
                    derivatives,
                )
            })
            .or_else(|_| {
                super::w7_inst_combat_tap::lower_attacking_card_entry(
                    ctx,
                    map,
                    targets,
                    derivatives,
                )
            })
            .or_else(|_| {
                super::w7_inst_modal_choice::lower_choose_option_w7(
                    ctx,
                    map,
                    targets,
                    derivatives,
                )
            })
            .map_err(|_| existing_err)
        }
    }
}

fn lower_choose_objects_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match super::choose_option::lower_controlled_return(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => super::w7_inst_tokens_transform::lower_choose_objects_copy_source(
            ctx,
            map,
            targets,
            derivatives,
        )
        .or_else(|_| {
            super::w7_inst_modal_choice::lower_choose_objects_w7(ctx, map, targets, derivatives)
        })
        .map_err(|_| existing_err),
    }
}

fn lower_offer_optional_payment_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match super::batch_ops::lower_offer_optional_payment(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => super::w7_inst_removal_sac::lower_offer_optional_source_sacrifice(
            ctx,
            map,
            targets,
            derivatives,
        )
        .or_else(|_| {
            super::w7_inst_modal_choice::lower_offer_optional_payment_w7(
                ctx,
                map,
                targets,
                derivatives,
            )
        })
        .map_err(|_| existing_err),
    }
}

fn lower_prohibit_next_untap_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match super::w9_copy_clone_phase::lower_prohibit_next_untap(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => super::w7_inst_combat_tap::lower_prohibit_next_untap_player_scope(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

fn lower_add_types_until_end_of_turn_adapter(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let allow_self_entry_object = matches!(
        ctx.current_ability,
        Some(ability) if ability.event == "permanent.enter.self"
    );
    let effect = Value::Object(map.clone());
    super::battles_vehicles::lower_add_source_types_until_end_of_turn(
        &effect,
        allow_self_entry_object,
    )
}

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

// ============================================================================
// Constants & modifier helpers
// ============================================================================

const COLOR_KEYS: [&str; 6] = ["W", "U", "B", "R", "G", "C"];

const SOURCE_COUNTER_EVENTS: &[(&str, &str)] = &[
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("permanent.enter", "battlefield"),
    ("creature.enter", "battlefield"),
    ("artifact.enter", "battlefield"),
    ("land.enter", "battlefield"),
    ("creature.dies", "battlefield"),
    ("creature.dies.self", "battlefield"),
    ("permanent.leave", "battlefield"),
    ("permanent.leave.self", "battlefield"),
    ("permanent.tap", "battlefield"),
    ("permanent.sacrificed", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("creature.blocks", "battlefield"),
    ("combat.damage.received", "battlefield"),
    ("damage.received", "battlefield"),
    ("damage.dealt", "battlefield"),
    ("damage.dealt.self", "battlefield"),
    ("step.begin", "battlefield"),
    ("spell.cast", "battlefield"),
    ("spell.cast_or_copy", "battlefield"),
    ("card.drawn", "battlefield"),
    ("card.second_draw", "battlefield"),
    ("card.discarded", "battlefield"),
    ("card.leave_graveyard", "battlefield"),
    ("permanent.turned_face_up", "battlefield"),
    ("life.gained", "battlefield"),
    ("life.lost", "battlefield"),
    ("life.change", "battlefield"),
    ("life.first_gain", "battlefield"),
    ("counter.placed", "battlefield"),
    ("counter.added", "battlefield"),
];

const TARGET_COUNTER_EVENTS: &[(&str, &str)] = &[
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("permanent.enter", "battlefield"),
    ("creature.enter", "battlefield"),
    ("artifact.enter", "battlefield"),
    ("land.enter", "battlefield"),
    ("creature.dies", "battlefield"),
    ("creature.dies.self", "battlefield"),
    ("permanent.leave", "battlefield"),
    ("permanent.leave.self", "battlefield"),
    ("permanent.tap", "battlefield"),
    ("permanent.sacrificed", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("creature.blocks", "battlefield"),
    ("combat.damage.received", "battlefield"),
    ("damage.received", "battlefield"),
    ("damage.dealt", "battlefield"),
    ("damage.dealt.self", "battlefield"),
    ("step.begin", "battlefield"),
    ("spell.cast", "battlefield"),
    ("spell.cast_or_copy", "battlefield"),
    ("card.drawn", "battlefield"),
    ("card.second_draw", "battlefield"),
    ("card.discarded", "battlefield"),
    ("card.leave_graveyard", "battlefield"),
    ("permanent.turned_face_up", "battlefield"),
    ("life.gained", "battlefield"),
    ("life.lost", "battlefield"),
    ("life.change", "battlefield"),
    ("life.first_gain", "battlefield"),
    ("counter.placed", "battlefield"),
    ("counter.added", "battlefield"),
    ("resolve", "stack"),
];

const ATTACH_TOKEN_CAPABILITIES: &[&str] = &[
    "trigger.keyword.living_weapon",
    "trigger.keyword.for_mirrodin",
    "trigger.keyword.job_select",
];

const LIBRARY_ACTION_EVENTS: &[(&str, &str)] = &[
    ("resolve", "stack"),
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("creature.dies.self", "battlefield"),
];

const LIBRARY_SPLIT_EVENTS: &[(&str, &str)] = &[
    ("resolve", "stack"),
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("creature.attacks", "battlefield"),
];

fn parse_single_keyword(name: &str, schema_version: u16) -> LoweringResult<Keyword> {
    let kw = keyword_from_name(name)
        .ok_or_else(|| err(format!("unsupported keyword `{name}`")))?;
    if kw == Keyword::Shroud && schema_version < 4 {
        return Err(err("shroud keyword requires schema version 4+"));
    }
    if kw.requires_v6() && schema_version < 6 {
        return Err(err(format!("keyword `{name}` requires schema version 6+")));
    }
    Ok(kw)
}

fn build_modifier(power: i32, toughness: i32, keywords: Vec<Keyword>) -> LoweringResult<Modifier> {
    let modifier = Modifier {
        power,
        toughness,
        keywords,
    };
    if !modifier.is_valid() {
        return Err(err("modifier must change stats or grant unique keywords"));
    }
    Ok(modifier)
}

// ============================================================================
// Damage & creature-power interaction
// ============================================================================

fn lower_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_damage_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w9_damage_modifiers::lower_damage_w9(ctx, map, targets, derivatives)
                .or_else(|_| {
                    super::w7_inst_damage_combat::lower_paid_damage_w7(
                        ctx,
                        map,
                        targets,
                        derivatives,
                    )
                })
                .or_else(|_| {
                    super::w7_inst_damage_combat::lower_targeted_damage_w7(
                        ctx,
                        map,
                        targets,
                        derivatives,
                    )
                })
                .map_err(|_| existing_err)
        }
    }
}

fn lower_damage_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "source") != Some("$source") {
        return Err(err("damage instruction requires `$source` binding"));
    }

    // Declared attacker recipient damage (V1: version 1, V3+: versions 1..=3).
    if let Some(version_val) = map.get("declared_attacker_recipient_damage") {
        require_exact_keys(
            map,
            &["op", "source", "target", "amount", "declared_attacker_recipient_damage"],
        )?;
        let declared_version = as_u16(version_val)
            .ok_or_else(|| err("declared_attacker_recipient_damage must be an integer"))?;
        let allowed = if ctx.schema_version >= 3 {
            matches!(declared_version, 1..=3)
        } else {
            declared_version == 1
        };
        if !allowed
            || !targets.is_empty()
            || str_field(map, "target") != Some("$context.defender")
            || !ctx.has_capability("trigger.event.qualified_attack_singular")
        {
            return Err(err("declared attacker recipient damage lacks its exact scope"));
        }
        let amount = req_positive_u32(map, "amount")?;
        return Ok(Operation::DamageTo {
            amount,
            recipient: RecipientRef::DeclaredAttack,
        });
    }

    require_exact_keys(map, &["op", "source", "target", "amount"])?;
    let target_ref = req_str(map, "target")?;

    // Controller self-tap damage.
    if target_ref == "$controller" {
        if ctx.schema_version < 4 || !targets.is_empty() {
            return Err(err("controller damage requires schema version 4+ and no targets"));
        }
        let ability = require_ability(ctx)?;
        if ability.event != "permanent.tap"
            || ability.target_schema.is_some()
            || !has_all_caps(
                ctx,
                &[
                    "damage.amount.positive",
                    "damage.result.player_life",
                    "damage.source.stack_current_or_lki",
                ],
            )
        {
            return Err(err("controller damage needs the exact committed self-tap subscription"));
        }
        let amount = req_positive_u32(map, "amount")?;
        return Ok(Operation::DamageTo {
            amount,
            recipient: RecipientRef::Controller,
        });
    }

    // Targeted damage ($target.0).
    if target_ref != "$target.0" || targets.len() != 1 {
        return Err(err("targeted damage requires `$target.0` and one target slot"));
    }
    if !is_admitted_targeted_damage_source(ctx) {
        return Err(err("targeted damage requires a spell or admitted source ability"));
    }
    let amount_val = req_field(map, "amount")?;
    if let Some(amount) = as_positive_i32_as_u32(amount_val) {
        return Ok(Operation::Damage { amount, target: 0 });
    }
    if ctx.schema_version >= 3
        && is_spell_source(ctx)
        && amount_val
            .as_object()
            .and_then(|obj| str_field(obj, "origin"))
            == Some("paid_sacrifice_creature_stat")
    {
        require_single_sacrifice_cost(ctx)?;
        let amount = lower_amount_with_bindings(
            amount_val,
            Some(CostSlotId(0)),
            None,
            ctx.schema_version,
        )?;
        return Ok(Operation::DamageAmount { amount, target: 0 });
    }
    if ctx.schema_version >= 6 && amount_val.is_object() {
        let amount = lower_amount_with_bindings(amount_val, None, None, ctx.schema_version)?;
        match &amount {
            AmountExpr::Captured(BoundAmountRef::AnnouncedX) => {
                if !is_spell_source(ctx) {
                    return Err(err("announced X targeted damage requires a resolving spell"));
                }
                require_announced_x(ctx)?;
            }
            AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue) => {
                return Err(err(
                    "targeted damage does not admit committed cast mana value operand",
                ));
            }
            AmountExpr::Fixed(v) if *v <= 0 => {
                return Err(err("targeted damage amount must be positive"));
            }
            _ => {}
        }
        return Ok(Operation::DamageAmount { amount, target: 0 });
    }
    Err(err("targeted damage has an unsupported amount operand"))
}

fn lower_damage_batch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_damage_batch_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w9_damage_modifiers::lower_damage_batch_w9(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_damage_batch_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("scoped damage batch requires schema version 3+"));
    }
    let v6 = ctx.schema_version >= 6;
    require_resolving_source(ctx, v6, v6)?;
    if !targets.is_empty()
        || str_field(map, "source") != Some("$source")
        || !ctx.has_capability("damage.source.stack_current_or_lki")
    {
        return Err(err("scoped damage lacks its checked source or has extra targets"));
    }
    let op = req_str(map, "op")?;
    let recipients = match op {
        "damage_each_opponent" => {
            require_exact_keys(map, &["op", "source", "amount"])?;
            vec![RecipientRef::Opponents]
        }
        "damage_fixed_set" => {
            require_exact_keys(map, &["op", "source", "amount", "groups"])?;
            let groups = req_array(map, "groups")?;
            match groups.as_slice() {
                [only] if is_all_players_group(only) => {
                    if !v6 {
                        return Err(err(
                            "damage_fixed_set all-players group requires schema version 6+",
                        ));
                    }
                    vec![RecipientRef::AllPlayers]
                }
                [only] => vec![lower_battlefield_group(only, false, ctx.schema_version)?],
                [first, second] if is_opponents_player_group(first) => vec![
                    RecipientRef::Opponents,
                    lower_battlefield_group(second, false, ctx.schema_version)?,
                ],
                [first, second] if is_all_players_group(first) => {
                    if !v6 {
                        return Err(err(
                            "damage_fixed_set all-players group requires schema version 6+",
                        ));
                    }
                    vec![
                        RecipientRef::AllPlayers,
                        lower_battlefield_group(second, false, ctx.schema_version)?,
                    ]
                }
                [first, second] if is_all_players_group(second) => {
                    if !v6 {
                        return Err(err(
                            "damage_fixed_set all-players group requires schema version 6+",
                        ));
                    }
                    vec![
                        lower_battlefield_group(first, false, ctx.schema_version)?,
                        RecipientRef::AllPlayers,
                    ]
                }
                _ => {
                    return Err(err(
                        "damage_fixed_set requires one permanent set, all players, or opponents/all players plus one permanent set",
                    ));
                }
            }
        }
        _ => return Err(err("unexpected damage batch opcode")),
    };
    let amount = lower_batch_amount(ctx, req_field(map, "amount")?, "amount")?;
    Ok(Operation::DamageBatch {
        batch: DamageBatch { amount, recipients },
    })
}

fn lower_damage_fixed_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("announced_allocation") || map.contains_key("multikicker_target_spell_version") {
        return lower_allocated_damage(ctx, map);
    }
    lower_damage_batch(ctx, map, targets, derivatives)
}

fn lower_allocated_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    match lower_allocated_damage_base(ctx, map) {
        Ok(op) => Ok(op),
        Err(existing_err) if map.contains_key("announced_allocation") => {
            super::w7_inst_damage_combat::lower_allocated_damage_w7(ctx, map)
                .map_err(|_| existing_err)
        }
        Err(existing_err) => Err(existing_err),
    }
}

fn lower_allocated_damage_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("allocated damage requires schema version 6+"));
    }
    let ability = require_ability(ctx)?;
    if !is_spell_source(ctx) || ability.effects.len() != 1 {
        return Err(err("allocated damage needs its exact single resolving spell body"));
    }
    if map.get("announced_allocation").and_then(Value::as_bool) == Some(true) {
        require_exact_keys(map, &["op", "source", "amount", "announced_allocation"])?;
        if str_field(map, "source") != Some("$source")
            || !ctx.has_capability("damage.batch.announced_allocation")
        {
            return Err(err("divided damage lacks its source or capability"));
        }
        let total = req_positive_u32(map, "amount")?;
        let schema = ability
            .target_schema
            .as_ref()
            .ok_or_else(|| err("divided damage requires a target schema"))?
            .as_object()
            .ok_or_else(|| err("divided damage target schema must be an object"))?;
        require_exact_keys(schema, &["damage_allocation", "groups"])?;
        let alloc = schema["damage_allocation"]
            .as_object()
            .ok_or_else(|| err("damage_allocation must be an object"))?;
        if as_u16(&alloc["schema_version"]) != Some(1)
            || as_positive_i32_as_u32(&alloc["total"]) != Some(total)
        {
            return Err(err("damage_allocation does not match declared fixed total"));
        }
        let groups = req_array(schema, "groups")?;
        if groups.len() != 1 {
            return Err(err("divided damage requires exactly one damageable group"));
        }
        let group = groups[0]
            .as_object()
            .ok_or_else(|| err("divided damage group must be an object"))?;
        if !is_damageable_group(group)
            || as_u16(&group["min"]) != Some(1)
            || as_positive_i32_as_u32(&group["max"]) != Some(total)
        {
            return Err(err("divided damage group bounds do not match fixed total"));
        }
        return Ok(Operation::AllocatedDamage {
            allocation: AllocatedDamage::Split {
                group: TargetGroupId(0),
                total,
            },
        });
    }

    // Multikicker each-target damage.
    require_exact_keys(map, &["op", "source", "multikicker_target_spell_version"])?;
    if str_field(map, "source") != Some("$source")
        || as_u16(&map["multikicker_target_spell_version"]) != Some(1)
        || !has_all_caps(
            ctx,
            &[
                "casting.multikicker.fixed_mana",
                "target.cardinality.multikicker_distinct",
            ],
        )
    {
        return Err(err("multikicker damage lacks its authored X and distinct target cohort"));
    }
    let schema = ability
        .target_schema
        .as_ref()
        .ok_or_else(|| err("multikicker damage requires a target schema"))?
        .as_object()
        .ok_or_else(|| err("multikicker damage target schema must be an object"))?;
    let cost = schema
        .get("multikicker_target_cost")
        .and_then(Value::as_object)
        .ok_or_else(|| err("multikicker damage requires multikicker_target_cost"))?;
    require_exact_keys(cost, &["instance_id", "requirements", "schema_version"])?;
    let instance_id = req_str(cost, "instance_id")?;
    if instance_id.is_empty() || as_u16(&cost["schema_version"]) != Some(1) {
        return Err(err("multikicker target cost has invalid identity or version"));
    }
    let reqs = cost["requirements"]
        .as_object()
        .ok_or_else(|| err("multikicker requirements must be an object"))?;
    let price = parse_mana_cost_map(reqs)?;
    if price.generic != 1 || price.colored != [0; 6] {
        return Err(err("multikicker target cost must be {GENERIC: 1}"));
    }
    if !ctx.record.mana_cost.as_deref().is_some_and(|m| m.starts_with("{X}")) {
        return Err(err("multikicker damage requires an {X} printed mana cost"));
    }
    let slot = resolve_addon_slot(ability, instance_id)?;
    Ok(Operation::AllocatedDamage {
        allocation: AllocatedDamage::MultiKickerEach {
            group: TargetGroupId(0),
            kicker_slot: CostSlotId(slot),
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
        },
    })
}

fn lower_creature_power_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 || !is_spell_source(ctx) {
        return Err(err("creature_power_damage requires a V4+ resolving spell with two target roles"));
    }
    let kind = req_str(map, "kind")?;
    if targets.len() == 1 {
        if ctx.schema_version >= 6 && kind == "bite" {
            require_exact_keys(
                map,
                &["op", "kind", "source", "source_lki", "target", "target_must_be_creature"],
            )?;
            if str_field(map, "source") == Some("$target.0")
                && map["source_lki"].is_null()
                && str_field(map, "target") == Some("$target.0")
                && map["target_must_be_creature"].as_bool() == Some(true)
                && is_creature_target_list(targets)
            {
                return Ok(Operation::CreaturePowerDamage {
                    source: 0,
                    recipient: 0,
                    mode: CreatureDamageMode::OneSided,
                });
            }
            return Err(err("bite creature_power_damage has invalid operands"));
        }
        return Err(err("creature_power_damage requires a V4+ resolving spell with two target roles"));
    }
    if targets.len() != 2 {
        return Err(err("creature_power_damage requires a V4+ resolving spell with two target roles"));
    }
    let mode = match kind {
        "bite" => {
            require_exact_keys(
                map,
                &["op", "kind", "source", "source_lki", "target", "target_must_be_creature"],
            )?;
            let target_flag_ok = match map["target_must_be_creature"].as_bool() {
                Some(false) => true,
                Some(true) => is_creature_target_list(std::slice::from_ref(&targets[1])),
                None => false,
            };
            if str_field(map, "source") != Some("$target.0")
                || !map["source_lki"].is_null()
                || str_field(map, "target") != Some("$target.1")
                || !target_flag_ok
            {
                return Err(err("bite creature_power_damage has invalid operands"));
            }
            CreatureDamageMode::OneSided
        }
        "fight" => {
            require_exact_keys(
                map,
                &["op", "kind", "source", "source_lki", "target", "target_must_be_creature"],
            )?;
            if str_field(map, "source") != Some("$target.0")
                || !map["source_lki"].is_null()
                || str_field(map, "target") != Some("$target.1")
                || map["target_must_be_creature"].as_bool() != Some(true)
                || !has_all_caps(
                    ctx,
                    &[
                        "damage.creature_power.fixed_interaction",
                        "target.revalidate_resolution",
                    ],
                )
            {
                return Err(err("fight creature_power_damage lacks exact roles or capabilities"));
            }
            CreatureDamageMode::Fight
        }
        "target_creature_power_trample_excess" => {
            if str_field(map, "source") != Some("$target.0")
                || str_field(map, "target") != Some("$target.1")
                || !has_all_caps(
                    ctx,
                    &[
                        "damage.creature_power.fixed_interaction",
                        "target.revalidate_resolution",
                    ],
                )
            {
                return Err(err("trample-excess damage lacks exact roles or capabilities"));
            }
            CreatureDamageMode::TrampleExcess
        }
        other => {
            return Err(err(format!(
                "unsupported creature_power_damage kind `{other}`"
            )));
        }
    };
    Ok(Operation::CreaturePowerDamage {
        source: 0,
        recipient: 1,
        mode,
    })
}

// ============================================================================
// Life & drain
// ============================================================================

fn lower_life(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_life_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w9_life_discard_draw::lower_life_w9(ctx, map, targets, derivatives)
                .or_else(|_| super::w7_inst_life::lower_life_op_w8(ctx, map, targets, derivatives))
                .map_err(|_| existing_err)
        }
    }
}

fn lower_life_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    // Retained target-owner fixed life gain following destroy on $target.0 (V6+, e.g., Misfortune's Gain / Path of Peace).
    if let Some(player_obj) = map.get("player").and_then(Value::as_object)
        && ctx.schema_version >= 6
        && is_spell_source(ctx)
        && is_creature_target_list(targets)
        && ctx.current_instruction_index == Some(1)
        && is_target_info_ref(player_obj, "target_owner_information")
        && has_all_caps(
            ctx,
            &[
                "permanent.destroy.effect",
                "life.change.effect",
                "resolution.target_owner_information",
                "target.revalidate_resolution",
            ],
        )
        && require_ability(ctx).is_ok_and(|ab| {
            ab.effects.len() == 2
                && ab.effects[0].as_object().is_some_and(|e0| {
                    e0.len() == 2
                        && str_field(e0, "op") == Some("destroy")
                        && str_field(e0, "card") == Some("$target.0")
                })
        })
        && let Some(delta) = map.get("delta").and_then(Value::as_u64)
        && let Ok(amount) = i32::try_from(delta)
        && amount > 0
        && map.len() == 3
    {
        return Ok(Operation::GainLifeAmount {
            amount: AmountExpr::Fixed(amount),
            recipient: RecipientRef::TargetOwner { slot: 0 },
        });
    }
    // Retained target-controller life gain following exile (V4+).
    if let Some(player_obj) = map.get("player").and_then(Value::as_object) {
        if ctx.schema_version < 4
            || !is_spell_source(ctx)
            || !is_creature_target_list(targets)
            || ctx.current_instruction_index != Some(1)
            || !is_target_info_ref(player_obj, "target_controller_information")
            || !has_all_caps(
                ctx,
                &[
                    "permanent.exile.effect",
                    "life.change.effect",
                    "resolution.target_controller_information",
                    "quantity_expression.scalar_effect_amount",
                    "target.revalidate_resolution",
                ],
            )
        {
            return Err(err("target-controller life needs the exact preceding exile and power"));
        }
        let ability = require_ability(ctx)?;
        if ability.effects.len() != 2 || !is_exile_permanent_target0(&ability.effects[0]) {
            return Err(err("target-controller life requires preceding exile_permanent on $target.0"));
        }
        let delta = map
            .get("delta")
            .and_then(Value::as_object)
            .ok_or_else(|| err("target-controller life delta must be an object"))?;
        if str_field(delta, "kind") != Some("scalar_effect_amount")
            || str_field(delta, "origin") != Some("target_characteristic")
            || str_field(delta, "characteristic") != Some("power")
            || as_u16(&delta["coefficient"]) != Some(1)
            || as_u16(&delta["schema_version"]) != Some(1)
        {
            return Err(err("target-controller life requires scalar target power characteristic"));
        }
        return Ok(Operation::GainLifeAmount {
            amount: AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
                slot: 0,
                characteristic: EffectiveStat::Power,
            }),
            recipient: RecipientRef::TargetController { slot: 0 },
        });
    }

    require_exact_keys(map, &["op", "player", "delta"])?;
    let bounded = if ctx.schema_version == 1 {
        targets.is_empty()
    } else {
        targets.len() <= 1
    };
    if str_field(map, "player") != Some("$controller") || !bounded {
        return Err(err("life gain requires `$controller` and bounded target scope"));
    }
    let delta = req_field(map, "delta")?;
    if delta.is_object() {
        if ctx.schema_version < 6 {
            return Err(err("dynamic life gain requires schema version 6+"));
        }
        let amount = lower_unbound_positive_amount(ctx, delta, "life gain")?;
        return Ok(Operation::GainLifeAmount {
            amount,
            recipient: RecipientRef::Controller,
        });
    }
    let amount = req_positive_u32(map, "delta")?;
    Ok(Operation::GainLife { amount })
}

fn lower_lose_life(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_lose_life_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w9_life_discard_draw::lower_lose_life_w9(ctx, map, targets, derivatives)
                .or_else(|_| {
                    super::w7_inst_life::lower_lose_life_w7(ctx, map, targets, derivatives)
                })
                .map_err(|_| existing_err)
        }
    }
}

fn lower_lose_life_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("lose_life requires schema version 6+"));
    }
    let _ = require_ability(ctx)?;

    // Each-opponent scope.
    if map.contains_key("scope") {
        require_exact_keys(map, &["op", "scope", "amount"])?;
        if str_field(map, "scope") != Some("each_opponent") || !targets.is_empty() {
            return Err(err("each-opponent lose_life cannot bind additional targets"));
        }
        require_resolving_source(ctx, true, true)?;
        let amount = lower_batch_amount(ctx, req_field(map, "amount")?, "amount")?;
        return Ok(Operation::LifeBatch {
            batch: LifeBatch {
                amount,
                losers: RecipientRef::Opponents,
                gain: CompanionGain::None,
            },
        });
    }

    require_exact_keys(map, &["op", "player", "amount"])?;
    let amount = lower_life_amount(ctx, req_field(map, "amount")?)?;
    let losers = match req_str(map, "player")? {
        "$controller" => {
            if targets.len() > 1 {
                return Err(err("controller lose_life supports at most one parent target slot"));
            }
            RecipientRef::Controller
        }
        "$target.0" => {
            if !matches!(
                targets,
                [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
            ) {
                return Err(err("targeted lose_life requires one announced player target"));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        other => {
            return Err(err(format!(
                "lose_life requires `$controller` or `$target.0`, got `{other}`"
            )));
        }
    };
    Ok(Operation::LifeBatch {
        batch: LifeBatch {
            amount,
            losers,
            gain: CompanionGain::None,
        },
    })
}

fn lower_life_batch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_life_batch_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) if str_field(map, "op") == Some("drain_each_opponent") => {
            super::w9_life_discard_draw::lower_drain_each_opponent_w9(
                ctx,
                map,
                targets,
                derivatives,
            )
            .or_else(|_| super::w7_inst_life::lower_life_batch_w7(ctx, map, targets, derivatives))
            .map_err(|_| existing_err)
        }
        Err(existing_err) => {
            super::w7_inst_life::lower_life_batch_w7(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_life_batch_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("opponents life batch requires schema version 3+"));
    }
    require_resolving_source(ctx, ctx.schema_version >= 6, ctx.schema_version >= 6)?;
    if !targets.is_empty() {
        return Err(err("opponents life batch cannot bind additional targets"));
    }
    let op = req_str(map, "op")?;
    let gain = match op {
        "life_loss_then_gain_actual" => {
            require_exact_keys(map, &["op", "player", "amount", "schema_version"])?;
            if str_field(map, "player") != Some("$controller")
                || as_u16(&map["schema_version"]) != Some(1)
            {
                return Err(err("actual-loss gain requires checked controller and version 1"));
            }
            CompanionGain::CommittedLoss {
                recipient: RecipientRef::Controller,
            }
        }
        "lose_life_each_opponent" => {
            require_exact_keys(map, &["op", "amount"])?;
            CompanionGain::None
        }
        "drain_each_opponent" => {
            require_exact_keys(map, &["op", "amount"])?;
            let fixed = req_positive_u32(map, "amount")? as i32;
            CompanionGain::Simultaneous {
                amount: AmountExpr::Fixed(fixed),
                recipient: RecipientRef::Controller,
            }
        }
        _ => return Err(err("unexpected life batch opcode")),
    };
    let amount = lower_batch_amount(ctx, req_field(map, "amount")?, "amount")?;
    Ok(Operation::LifeBatch {
        batch: LifeBatch {
            amount,
            losers: RecipientRef::Opponents,
            gain,
        },
    })
}

fn lower_drain_opponent(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_drain_opponent_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            if !map.get("amount").is_some_and(Value::is_object) {
                return Err(existing_err);
            }
            require_resolving_source(ctx, true, true)?;
            super::w9_life_discard_draw::lower_drain_opponent_w9(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_drain_opponent_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("drain_opponent requires schema version 6+"));
    }
    require_resolving_source(ctx, true, true)?;
    require_exact_keys(map, &["op", "target", "amount"])?;
    if str_field(map, "target") != Some("$target.0") {
        return Err(err("drain_opponent requires `target: \"$target.0\"`"));
    }
    if !matches!(
        targets,
        [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
    ) {
        return Err(err(
            "drain_opponent requires one announced player or opponent target",
        ));
    }
    let fixed = req_positive_u32(map, "amount")? as i32;
    Ok(Operation::LifeBatch {
        batch: LifeBatch {
            amount: AmountExpr::Fixed(fixed),
            losers: RecipientRef::AnnouncedTarget { slot: 0 },
            gain: CompanionGain::Simultaneous {
                amount: AmountExpr::Fixed(fixed),
                recipient: RecipientRef::Controller,
            },
        },
    })
}

// ============================================================================
// Draw
// ============================================================================

fn lower_draw(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_draw_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w9_life_discard_draw::lower_draw_w9(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_draw_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "player", "count", "private"])?;
    if map["private"].as_bool() != Some(true) {
        return Err(err("draw instruction requires `private: true`"));
    }

    // Target-controller draw following nonland permanent exile (V5+).
    if let Some(player_obj) = map.get("player").and_then(Value::as_object) {
        if ctx.schema_version < 5
            || !is_spell_source(ctx)
            || !is_target_info_ref(player_obj, "target_controller_information")
            || req_positive_u32(map, "count")? != 1
            || targets.len() != 1
            || ctx.current_instruction_index != Some(1)
            || !has_all_caps(
                ctx,
                &[
                    "permanent.exile.effect",
                    "resolution.target_controller_information",
                    "target.revalidate_resolution",
                    "zone.draw.library_to_hand",
                ],
            )
        {
            return Err(err("target-controller draw lacks its exact preceding nonland exile"));
        }
        let ability = require_ability(ctx)?;
        if ability.effects.len() != 2 || !is_exile_permanent_target0(&ability.effects[0]) {
            return Err(err("target-controller draw requires preceding exile_permanent on $target.0"));
        }
        return Ok(Operation::DrawFor {
            amount: 1,
            recipient: RecipientRef::TargetController { slot: 0 },
        });
    }

    let bounded = if ctx.schema_version == 1 {
        targets.is_empty()
    } else {
        targets.len() <= 1
    };
    if str_field(map, "player") != Some("$controller") || !bounded {
        return Err(err("draw requires `$controller` and bounded target scope"));
    }
    let count = req_field(map, "count")?;
    if count.is_object() {
        if ctx.schema_version < 6 {
            return Err(err("dynamic draw count requires schema version 6+"));
        }
        let amount = lower_unbound_positive_amount(ctx, count, "draw")?;
        return Ok(Operation::DrawAmount { amount });
    }
    let amount = req_positive_u32(map, "count")?;
    Ok(Operation::Draw { amount })
}

fn lower_draw_each_player(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_draw_each_player_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => super::w9_life_discard_draw::lower_draw_each_player_w9(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

fn lower_draw_each_player_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("draw_each_player requires schema version 6+"));
    }
    let _ = require_ability(ctx)?;
    let raw_count = req_field(map, "count")?;
    if raw_count.is_object() {
        if !exact_keys(map, &["op", "count"]) || !targets.is_empty() {
            return Err(err("dynamic draw_each_player requires untargeted all-player scope"));
        }
        let amount = lower_unbound_positive_amount(ctx, raw_count, "draw_each_player")?;
        return Ok(Operation::DrawEachPlayerAmount { amount });
    }
    let count = req_positive_u32(map, "count")?;

    // All-player symmetrical draw.
    if map.len() == 2 && targets.is_empty() {
        return Ok(Operation::DrawEachPlayer { amount: count });
    }

    // Two-player draw (controller + announced opponent player, e.g. Loran ab3).
    if exact_keys(map, &["op", "players", "count"])
        && targets == [TargetRequirement::OpponentPlayer]
    {
        let players = req_array(map, "players")?;
        if players.len() == 2
            && players[0].as_str() == Some("$controller")
            && players[1].as_str() == Some("$target.0")
        {
            return Ok(Operation::Sequence {
                body: vec![
                    Operation::Draw { amount: count },
                    Operation::DrawFor {
                        amount: count,
                        recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                    },
                ],
            });
        }
    }
    Err(err("draw_each_player uses an unrepresented player scope or target binding"))
}

// ============================================================================
// Destroy / bounce / exile / reanimate / shuffle target
// ============================================================================

fn parse_regeneration(map: &Map<String, Value>) -> LoweringResult<RegenerationPolicy> {
    match map.get("regeneration_prohibited") {
        None => Ok(RegenerationPolicy::Allowed),
        Some(v) if v.as_bool() == Some(true) => Ok(RegenerationPolicy::Prohibited),
        Some(_) => Err(err("regeneration_prohibited must be `true` when present")),
    }
}

fn lower_destroy(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_destroy_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w9_bounce_exile_destroy::lower_destroy(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_destroy_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        require_exact_keys(map, &["op", "card"])?;
        if str_field(map, "card") == Some("$target.0") && targets == [TargetRequirement::Creature] {
            return Ok(Operation::Destroy { target: 0 });
        }
        return Err(err("legacy destroy requires `$target.0` creature target"));
    }

    let ability = require_ability(ctx)?;
    let selected_source_sacrifice = ctx.schema_version >= 5
        && (ability.event.as_str(), ability.active_zone.as_str()) == ("activate", "battlefield")
        && ability
            .cost_schema
            .as_ref()
            .and_then(Value::as_object)
            .and_then(|c| c.get("sacrifice_source"))
            .and_then(Value::as_bool)
            == Some(true)
        && ctx.has_capability("activation.source_zone_change.fixed")
        && is_permanent_or_alternatives_target_list(targets, ctx.schema_version);
    if !selected_source_sacrifice {
        require_resolving_source(ctx, true, ctx.schema_version >= 6)?;
    }

    let regeneration = parse_regeneration(map)?;
    let expected_len = if map.contains_key("regeneration_prohibited") { 3 } else { 2 };
    if map.len() != expected_len
        || str_field(map, "card") != Some("$target.0")
        || !is_permanent_or_alternatives_target_list(targets, ctx.schema_version)
    {
        return Err(err("targeted destruction requires the exact announced permanent"));
    }
    Ok(Operation::DestructionBatch {
        batch: DestructionBatch {
            recipients: RecipientRef::AnnouncedTarget { slot: 0 },
            regeneration,
        },
    })
}

fn lower_destroy_all(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_destroy_all_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w9_bounce_exile_destroy::lower_destroy_all(ctx, map, targets, derivatives)
                .or_else(|_| {
                    super::w7_inst_removal_sac::lower_destroy_all_source_incarnation(
                        ctx,
                        map,
                        targets,
                        derivatives,
                    )
                })
                .map_err(|_| existing_err)
        }
    }
}

fn lower_destroy_all_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 || !targets.is_empty() || str_field(map, "source") != Some("$source") {
        return Err(err("destroy_all requires V3+, no targets, and `$source`"));
    }
    let regeneration = parse_regeneration(map)?;
    let expected_len = if map.contains_key("regeneration_prohibited") { 4 } else { 3 };
    if map.len() != expected_len || !map.contains_key("set") {
        return Err(err("destroy_all has unexpected or missing selector fields"));
    }

    let selector = map["set"]
        .as_object()
        .ok_or_else(|| err("destroy_all `set` must be an object"))?;
    let has_mv = selector.contains_key("mana_value_filter");
    let has_counter_absence = selector
        .get("query")
        .and_then(Value::as_object)
        .and_then(|q| q.get("state_predicate"))
        .and_then(Value::as_object)
        .is_some_and(|sp| sp.contains_key("counter_absence"));

    let ability = require_ability(ctx)?;
    let activated_counter_sweep = ctx.schema_version >= 6
        && has_counter_absence
        && !has_mv
        && (ability.event.as_str(), ability.active_zone.as_str()) == ("activate", "battlefield")
        && ability
            .cost_schema
            .as_ref()
            .and_then(Value::as_object)
            .and_then(|c| c.get("sacrifice_source"))
            .and_then(Value::as_bool)
            == Some(true)
        && has_all_caps(
            ctx,
            &[
                "permanent.destroy.fixed_set",
                "state_query.permanent.counter_absence",
            ],
        );

    if has_mv || has_counter_absence {
        if ctx.schema_version < 6 {
            return Err(err("mana_value_filter and counter_absence sweeps require schema version 6+"));
        }
        if !is_spell_source(ctx) && !activated_counter_sweep {
            return Err(err("mass destruction mode requires a resolving spell or sacrifice sweep"));
        }
        if has_counter_absence && !ctx.has_capability("state_query.permanent.counter_absence") {
            return Err(err("counter_absence mass destruction requires its capability dependency"));
        }
        if has_mv && !ctx.has_capability("state_query.permanent.mana_value_filter") {
            return Err(err("mana_value_filter mass destruction requires its capability dependency"));
        }
        let expected_keys = if has_mv {
            &[
                "controller_relation",
                "target_controller",
                "query",
                "exclude_source",
                "mana_value_filter",
            ][..]
        } else {
            &[
                "controller_relation",
                "target_controller",
                "query",
                "exclude_source",
            ][..]
        };
        require_exact_keys(selector, expected_keys)?;
        if !selector["target_controller"].is_null() {
            return Err(err("mass destruction set requires null target_controller"));
        }
        let relation = parse_controller_relation(req_str(selector, "controller_relation")?)?;
        let exclude_source = req_bool(selector, "exclude_source")?;
        let mut predicate = lower_object_predicate(
            &selector["query"],
            &[Zone::Battlefield],
            relation,
            exclude_source,
            ctx.schema_version,
            false,
            has_counter_absence,
        )?;
        if has_mv {
            predicate.mana_value = Some(lower_mana_value_filter(&selector["mana_value_filter"])?);
        }
        return Ok(Operation::DestructionBatch {
            batch: DestructionBatch {
                recipients: RecipientRef::Battlefield { predicate },
                regeneration,
            },
        });
    }

    // Standard destroy_all.
    require_resolving_source(ctx, true, ctx.schema_version >= 6)?;
    let recipient = lower_battlefield_group(&map["set"], true, ctx.schema_version)?;
    Ok(Operation::DestructionBatch {
        batch: DestructionBatch {
            recipients: recipient,
            regeneration,
        },
    })
}

fn lower_bounce(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_bounce_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w9_bounce_exile_destroy::lower_bounce(ctx, map, targets, derivatives)
                .or_else(|_| {
                    super::w7_inst_removal_sac::lower_bounce_extended(
                        ctx,
                        map,
                        targets,
                        derivatives,
                    )
                })
                .map_err(|_| existing_err)
        }
    }
}

fn lower_bounce_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    if str_field(map, "card") != Some("$target.0") {
        return Err(err("bounce requires `$target.0`"));
    }
    if targets == [TargetRequirement::Creature]
        || (ctx.schema_version >= 4 && is_battlefield_object_target(targets))
    {
        return Ok(Operation::ReturnToHand { target: 0 });
    }
    Err(err("bounce requires a creature or V4+ battlefield permanent target"))
}

fn lower_return_graveyard_to_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_return_graveyard_to_hand_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            match super::w9_gy_exact_ops::lower_return_graveyard_card_to_owner_hand(
                ctx,
                map,
                targets,
                derivatives,
            ) {
                Ok(op) => Ok(op),
                Err(w9_err) => {
                    super::w7_inst_graveyard_mill::lower_return_graveyard_card_to_owner_hand_w8(
                        ctx,
                        map,
                        targets,
                        derivatives,
                    )
                    .map_err(|w8_err| LoweringError {
                        message: format!(
                            "{}; W9 fallback: {}; W8 fallback: {}",
                            existing_err.message, w9_err.message, w8_err.message
                        ),
                        upstream: existing_err.upstream || w9_err.upstream || w8_err.upstream,
                    })
                }
            }
        }
    }
}

fn lower_return_graveyard_to_hand_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    if ctx.schema_version >= 3
        && str_field(map, "card") == Some("$target.0")
        && matches!(targets, [TargetRequirement::OwnGraveyard { .. }])
    {
        return Ok(Operation::ReturnToHand { target: 0 });
    }
    Err(err("return_graveyard_card_to_owner_hand requires V3+ own_graveyard target"))
}

fn lower_exile(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_exile_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w9_bounce_exile_destroy::lower_exile(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_exile_base(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    if str_field(map, "card") == Some("$target.0") && targets == [TargetRequirement::Creature] {
        return Ok(Operation::Exile { target: 0 });
    }
    Err(err("exile requires `$target.0` creature target"))
}

fn lower_exile_permanent(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_exile_permanent_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => super::w7_inst_exile_phase::lower_exile_permanent_v6(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

fn lower_exile_permanent_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    if str_field(map, "card") != Some("$target.0")
        || targets.len() != 1
        || ctx.current_instruction_index != Some(0)
    {
        return Err(err("exile_permanent requires a resolving spell targeting `$target.0` at index 0"));
    }
    if is_spell_source(ctx) {
        let ability = require_ability(ctx)?;
        return match ability.effects.len() {
            1 if ctx.has_capability("permanent.exile.effect") => Ok(Operation::Exile { target: 0 }),
            2 if is_permanent_or_alternatives_target_list(targets, ctx.schema_version) => {
                Ok(Operation::Exile { target: 0 })
            }
            _ => Err(err("exile_permanent lacks its admitted spell body or capability")),
        };
    }
    if ctx.schema_version >= 6
        && is_permanent_or_alternatives_target_list(targets, ctx.schema_version)
        && ctx.has_capability("permanent.exile.effect")
    {
        require_resolving_source(ctx, true, true)?;
        return Ok(Operation::Exile { target: 0 });
    }
    Err(err("exile_permanent requires a resolving spell targeting `$target.0` at index 0"))
}

fn lower_exile_public_graveyard_card(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_exile_public_graveyard_card_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => super::w9_gy_exact_ops::lower_exile_public_graveyard_card(
            ctx,
            map,
            targets,
            derivatives,
        )
        .or_else(|_| {
            super::w7_inst_exile_phase::lower_exile_public_graveyard_card_v6(
                ctx,
                map,
                targets,
                derivatives,
            )
        })
        .map_err(|_| existing_err),
    }
}

fn lower_exile_public_graveyard_card_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    if str_field(map, "card") != Some("$target.0") || !is_graveyard_object_target(targets) {
        return Err(err("exile_public_graveyard_card requires one graveyard card target"));
    }
    if ctx.schema_version >= 4 && is_spell_source(ctx) {
        return Ok(Operation::Exile { target: 0 });
    }
    if ctx.schema_version >= 6 && is_event_zone(ctx, "permanent.enter.self", "battlefield") {
        return Ok(Operation::Exile { target: 0 });
    }
    Err(err("exile_public_graveyard_card lacks a supported spell or self-entry source"))
}

fn lower_exile_public_graveyard_card_result(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5
        || !is_event_zone(ctx, "activate", "battlefield")
        || !is_graveyard_object_target(targets)
    {
        return Err(err("exile_public_graveyard_card_result requires an activated graveyard exile"));
    }
    require_exact_keys(map, &["op", "card", "result"])?;
    if str_field(map, "card") != Some("$target.0") {
        return Err(err("exile_public_graveyard_card_result requires `$target.0`"));
    }
    let result = map["result"]
        .as_object()
        .ok_or_else(|| err("graveyard card result must be an object"))?;
    match as_u16(&result["schema_version"]) {
        Some(1) => {
            require_exact_keys(result, &["schema_version", "card_type", "source_counter", "life_gain"])?;
            let counter = result["source_counter"]
                .as_object()
                .ok_or_else(|| err("source_counter must be an object"))?;
            if str_field(result, "card_type") != Some("creature")
                || str_field(counter, "counter") != Some("+1/+1")
                || as_u16(&counter["amount"]) != Some(1)
                || as_u16(&result["life_gain"]) != Some(1)
                || !has_all_caps(
                    ctx,
                    &[
                        "card.exile.public_graveyard_creature_counter_life",
                        "card.exile.public_graveyard",
                        "target.revalidate_resolution",
                        "counter.producer.fixed_effect",
                        "life.change.effect",
                    ],
                )
            {
                return Err(err("invalid graveyard creature card result descriptor"));
            }
            Ok(Operation::Sequence {
                body: vec![
                    Operation::Exile { target: 0 },
                    Operation::Conditional {
                        condition: EffectCondition::PriorZoneCardType {
                            slot: 0,
                            origin: Zone::Graveyard,
                            card_type: CardType::Creature,
                        },
                        then_body: vec![
                            Operation::AddSourceCounters {
                                kind: crate::game::artifacts::instruction::CounterKind::PlusOnePlusOne,
                                count: 1,
                            },
                            Operation::GainLife { amount: 1 },
                        ],
                        else_body: Vec::new(),
                    },
                ],
            })
        }
        Some(2) => {
            if !ctx.has_capability("card.exile.public_graveyard") {
                return Err(err(
                    "exile_public_graveyard_card_result v2 lacks card.exile.public_graveyard capability",
                ));
            }
            fail_missing_variant(
                "exile_public_graveyard_card_result v2",
                "EffectCondition::PriorZonePermanentCard",
            )
        }
        _ => Err(err("unsupported exile_public_graveyard_card_result schema version")),
    }
}

fn lower_reanimate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_reanimate_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            match super::w7_inst_graveyard_mill::lower_reanimate_w7(ctx, map, targets, derivatives) {
                Ok(op) => Ok(op),
                Err(_) => super::w9_reanimate_gy::lower_reanimate(ctx, map, targets, derivatives)
                    .map_err(|w9_err| LoweringError {
                        message: format!(
                            "{}; W9 fallback: {}",
                            existing_err.message, w9_err.message
                        ),
                        upstream: existing_err.upstream || w9_err.upstream,
                    }),
            }
        }
    }
}

fn lower_reanimate_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 || targets.len() != 1 {
        return Err(err("reanimate requires a V4+ resolving spell and one target"));
    }
    if map.contains_key("entry_counter") {
        if !is_spell_source(ctx) {
            return Err(err("reanimate requires a V4+ resolving spell and one target"));
        }
        require_exact_keys(
            map,
            &["op", "card", "controller", "entry_counter", "schema_version", "source", "tapped"],
        )?;
        if str_field(map, "card") != Some("$target.0")
            || str_field(map, "controller") != Some("$controller")
            || str_field(map, "source") != Some("$stack")
            || as_u16(&map["schema_version"]) != Some(6)
            || map["tapped"].as_bool() != Some(false)
            || !ctx.has_capability("zone.reanimate.conditional_entry_counters")
        {
            return Err(err("reanimation entry counter lacks its exact selected result"));
        }
        let ec = map["entry_counter"]
            .as_object()
            .ok_or_else(|| err("entry_counter must be an object"))?;
        require_exact_keys(ec, &["amount", "counter_name", "required_entry_type"])?;
        let kind = lower_counter_kind(req_str(ec, "counter_name")?, ctx.schema_version)?;
        let count = req_positive_u32(ec, "amount")?;
        let required_type = parse_card_type(req_str(ec, "required_entry_type")?)?;
        return Ok(Operation::Reanimate {
            target: 0,
            entry_counter: Some(EntryCounterOperand {
                kind,
                count,
                required_type,
            }),
        });
    }

    if ctx.schema_version >= 6 {
        require_resolving_source(ctx, true, true)?;
        if !is_graveyard_target_list(targets) {
            return Err(err("reanimate requires a V4+ resolving spell and one target"));
        }
    } else if !is_spell_source(ctx) {
        return Err(err("reanimate requires a V4+ resolving spell and one target"));
    }

    require_exact_keys(map, &["op", "card", "controller", "tapped"])?;
    let tapped = map["tapped"]
        .as_bool()
        .ok_or_else(|| err("reanimate lacks its exact bound target or capability"))?;
    if str_field(map, "card") != Some("$target.0")
        || str_field(map, "controller") != Some("$controller")
        || !ctx.has_capability("zone.reanimate.fixed_target")
    {
        return Err(err("reanimate lacks its exact bound target or capability"));
    }
    if tapped
        || !is_spell_source(ctx)
        || !matches!(targets, [TargetRequirement::OwnGraveyard { .. }])
    {
        if ctx.schema_version < 6 {
            return Err(err("reanimate lacks its exact bound target or capability"));
        }
        return Ok(Operation::ReanimateTargets {
            targets: vec![0],
            tapped,
            entry_counter: None,
        });
    }
    Ok(Operation::Reanimate {
        target: 0,
        entry_counter: None,
    })
}

fn lower_self_zone_move(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    // Aura self-bounce activation (V6+, battlefield -> hand, untapped aura form).
    if ctx.schema_version >= 6
        && is_event_zone(ctx, "activate", "battlefield")
        && targets.is_empty()
        && ctx.has_capability("zone.self_move.activated")
        && ctx.face.is_some_and(|face| {
            let (_, _, subtypes) = super::input::parse_type_line(&face.type_line);
            subtypes.iter().any(|st| st == "aura")
        })
    {
        require_exact_keys(map, &["op", "destination", "origin", "source_form", "tapped"])?;
        if str_field(map, "destination") != Some("hand")
            || str_field(map, "origin") != Some("battlefield")
            || str_field(map, "source_form") != Some("aura")
            || map["tapped"].as_bool() != Some(false)
        {
            return Err(err(
                "self_zone_move on battlefield Aura requires battlefield->hand untapped aura form",
            ));
        }
        return Ok(Operation::ReturnSourceToHand);
    }
    if ctx.schema_version < 5
        || !is_event_zone(ctx, "activate", "graveyard")
        || !targets.is_empty()
        || !ctx.has_capability("zone.self_move.activated")
    {
        return Err(err("self_zone_move requires an untargeted own-graveyard activation"));
    }
    require_exact_keys(map, &["op", "destination", "origin", "source_form", "tapped"])?;
    if str_field(map, "destination") != Some("battlefield")
        || str_field(map, "origin") != Some("graveyard")
        || str_field(map, "source_form") != Some("card")
        || map["tapped"].as_bool() != Some(true)
    {
        return Err(err("self_zone_move requires graveyard->battlefield tapped card form"));
    }
    Ok(Operation::ReanimateSourceTapped)
}

fn lower_shuffle_into_library(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    // Standalone v6+ `shuffle_into_library` on a battlefield permanent target (e.g., Deglamer).
    if ctx.schema_version >= 6
        && is_spell_source(ctx)
        && str_field(map, "card") == Some("$target.0")
        && is_battlefield_object_target(targets)
        && ctx.current_instruction_index == Some(0)
        && require_ability(ctx).is_ok_and(|ab| ab.effects.len() == 1)
        && has_all_caps(
            ctx,
            &[
                "target.revalidate_resolution",
                "zone.single_owner_move.fixed_destination",
            ],
        )
    {
        return Ok(Operation::ShuffleTargetIntoOwnerLibrary { target: 0 });
    }
    if ctx.schema_version < 5
        || !is_spell_source(ctx)
        || str_field(map, "card") != Some("$target.0")
        || !is_battlefield_object_target(targets)
        || ctx.current_instruction_index != Some(0)
        || !has_all_caps(
            ctx,
            &[
                "library.shuffle.target_permanent_then_reveal",
                "resolution.target_owner_information",
                "target.revalidate_resolution",
                "zone.single_owner_move.fixed_destination",
            ],
        )
    {
        return Err(err("shuffle_into_library lacks its exact preceding target-owner frame"));
    }
    Ok(Operation::ShuffleTargetIntoOwnerLibrary { target: 0 })
}

fn lower_target_permanent_shuffle_reveal(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "schema_version", "player"])?;
    let player = map["player"]
        .as_object()
        .ok_or_else(|| err("library reveal player must be an object"))?;
    if ctx.schema_version < 5
        || !is_spell_source(ctx)
        || as_u16(&map["schema_version"]) != Some(1)
        || !is_target_info_ref(player, "target_owner_information")
        || !is_battlefield_object_target(targets)
        || ctx.current_instruction_index != Some(1)
        || !has_all_caps(
            ctx,
            &[
                "library.shuffle.target_permanent_then_reveal",
                "resolution.target_owner_information",
                "target.revalidate_resolution",
                "zone.single_owner_move.fixed_destination",
            ],
        )
    {
        return Err(err("library reveal lacks its exact preceding target-owner shuffle"));
    }
    Ok(Operation::RevealLibraryTopFor {
        recipient: RecipientRef::TargetOwner { slot: 0 },
    })
}

// ============================================================================
// Counters (reuses `super::quantities::lower_counter_kind`: 21 fixed + 12 kw)
// ============================================================================

fn lower_place_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_place_counters_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w7_inst_counters::lower_place_counters_w8(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_place_counters_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use crate::game::artifacts::instruction::CounterKind;

    require_exact_keys(map, &["op", "card", "counter", "amount", "source"])?;
    if str_field(map, "source") != Some("$source") {
        return Err(err("place_counters requires `$source` binding"));
    }
    let counter_name = req_str(map, "counter")?;
    let count = req_positive_u32(map, "amount")?;
    let card = req_str(map, "card")?;

    // Preserved V1–V5 fast paths.
    if let Some(ab) = ctx.current_ability {
        if ctx.schema_version >= 5
            && targets.is_empty()
            && card == "$source.zone_object"
            && counter_name == "page"
            && count == 1
            && ab.has_capability("trigger.event.owned_commander_entry_or_attack")
        {
            return Ok(Operation::AddSourceCounters {
                kind: CounterKind::Page,
                count: 1,
            });
        }
        if ctx.schema_version >= 3
            && targets.is_empty()
            && ab.event == "creature.attacks"
            && card == "$source.zone_object"
            && counter_name == "+1/+1"
        {
            return Ok(Operation::AddSourceCounters {
                kind: CounterKind::PlusOnePlusOne,
                count,
            });
        }
    }
    if card == "$target.0" && counter_name == "+1/+1" && is_creature_target_list(targets) {
        return Ok(Operation::AddCounters {
            target: 0,
            kind: CounterKind::PlusOnePlusOne,
            count,
        });
    }

    // General V6 path covering all 21 fixed + 12 keyword counters.
    if ctx.schema_version < 6 {
        return Err(err(format!(
            "general counter kind `{counter_name}` requires schema version 6+"
        )));
    }
    let ab = require_ability(ctx)?;
    let kind = lower_counter_kind(counter_name, ctx.schema_version)?;
    let event_zone = (ab.event.as_str(), ab.active_zone.as_str());
    let is_saga_chapter =
        ab.active_zone == "battlefield" && ab.event.starts_with("saga.chapter.");
    if (card == "$source.zone_object" || card == "$source")
        && targets.is_empty()
        && (SOURCE_COUNTER_EVENTS.contains(&event_zone) || is_saga_chapter)
    {
        return Ok(Operation::AddSourceCounters { kind, count });
    }
    if card == "$target.0"
        && (is_permanent_target_list(targets)
            || targets
                .first()
                .is_some_and(|first| is_permanent_target_list(std::slice::from_ref(first)))
            || matches!(targets, [TargetRequirement::MentorAttackingCreature]))
        && (TARGET_COUNTER_EVENTS.contains(&event_zone) || is_saga_chapter)
    {
        return Ok(Operation::AddCounters {
            target: 0,
            kind,
            count,
        });
    }
    Err(err("place_counters lacks an admitted source/target binding or event frame"))
}

fn lower_place_counters_on_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_place_counters_on_set_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => super::w9_counters_sets::lower_place_counters_on_set(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

fn lower_place_counters_on_set_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("place_counters_on_set requires schema version 6+"));
    }
    let _ = require_ability(ctx)?;
    require_exact_keys(map, &["op", "source", "set", "counter", "amount"])?;
    if str_field(map, "source") != Some("$source") {
        return Err(err("place_counters_on_set requires `$source` binding"));
    }
    let count = req_positive_u32(map, "amount")?;
    let kind = lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?;
    let set = map
        .get("set")
        .and_then(Value::as_object)
        .ok_or_else(|| err("place_counters_on_set `set` must be an object"))?;
    require_exact_keys(
        set,
        &["controller_relation", "exclude_source", "query", "target_controller"],
    )?;
    if !set["target_controller"].is_null() {
        return Err(err(
            "place_counters_on_set does not support target_controller binding",
        ));
    }
    let controller = match req_str(set, "controller_relation")? {
        "actor" => ControllerRelation::ContextController,
        "any" => ControllerRelation::Any,
        "opponents" => ControllerRelation::Opponent,
        other => {
            return Err(err(format!(
                "place_counters_on_set has unsupported controller_relation `{other}`"
            )));
        }
    };
    let exclude_source = req_bool(set, "exclude_source")?;
    let predicate = lower_object_predicate_ext(
        req_field(set, "query")?,
        Some(&[Zone::Battlefield]),
        Some(controller),
        Some(exclude_source),
        ctx.schema_version,
        true,
        true,
        false,
    )?;
    Ok(Operation::PlaceCountersOnSet {
        predicate,
        kind,
        count,
    })
}

fn lower_place_player_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_place_player_counters_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => super::w9_counters_sets::lower_place_player_counters(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

fn lower_place_player_counters_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("place_player_counters requires schema version 6+"));
    }
    let _ = require_ability(ctx)?;
    if str_field(map, "source") != Some("$source") {
        return Err(err("place_player_counters requires `$source` binding"));
    }
    let counter = match req_str(map, "counter")? {
        "poison" => PlayerCounterName::poison(),
        "energy" => PlayerCounterName::energy(),
        "experience" => PlayerCounterName::experience(),
        "rad" => PlayerCounterName::rad(),
        "ticket" => PlayerCounterName::ticket(),
        other => {
            return Err(err(format!(
                "place_player_counters has unsupported counter `{other}`"
            )));
        }
    };
    let has_rad_version = counter.as_str() == "rad" && map.contains_key("rad_producer_version");
    if has_rad_version && as_u16(&map["rad_producer_version"]) != Some(1) {
        return Err(err("place_player_counters rad_producer_version must be 1"));
    }
    let amount = req_positive_u32(map, "amount")?;
    let recipient = match req_str(map, "subjects")? {
        "controller" => {
            if has_rad_version {
                require_exact_keys(
                    map,
                    &["op", "source", "subjects", "counter", "amount", "rad_producer_version"],
                )?;
            } else {
                require_exact_keys(map, &["op", "source", "subjects", "counter", "amount"])?;
            }
            RecipientRef::Controller
        }
        "each-opponent" => {
            if has_rad_version {
                require_exact_keys(
                    map,
                    &["op", "source", "subjects", "counter", "amount", "rad_producer_version"],
                )?;
            } else {
                require_exact_keys(map, &["op", "source", "subjects", "counter", "amount"])?;
            }
            RecipientRef::Opponents
        }
        "each-player" => {
            if has_rad_version {
                require_exact_keys(
                    map,
                    &["op", "source", "subjects", "counter", "amount", "rad_producer_version"],
                )?;
            } else {
                require_exact_keys(map, &["op", "source", "subjects", "counter", "amount"])?;
            }
            RecipientRef::AllPlayers
        }
        "target" => {
            if has_rad_version {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "source",
                        "subjects",
                        "counter",
                        "amount",
                        "target",
                        "rad_producer_version",
                    ],
                )?;
            } else {
                require_exact_keys(
                    map,
                    &["op", "source", "subjects", "counter", "amount", "target"],
                )?;
            }
            if str_field(map, "target") != Some("$target.0")
                || !matches!(
                    targets,
                    [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
                )
            {
                return Err(err(
                    "place_player_counters target requires `$target.0` bound to a player target",
                ));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        other => {
            return Err(err(format!(
                "place_player_counters has unsupported subjects `{other}`"
            )));
        }
    };
    Ok(Operation::PlacePlayerCounters {
        recipient,
        counter,
        amount,
    })
}

fn lower_remove_all_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("remove_all_counters requires schema version 6+"));
    }
    let _ = require_ability(ctx)?;
    if !ctx.has_capability("counter.removal.all_effect") {
        return Err(err("remove_all_counters lacks counter.removal.all_effect capability"));
    }
    if str_field(map, "source") != Some("$source") || !targets.is_empty() {
        return Err(err("remove_all_counters requires untargeted `$source` binding"));
    }

    // Named counter sweep (e.g. Oblivion Stone ab2: counter = "fate").
    if map.contains_key("all_permanents_named_version") {
        require_exact_keys(map, &["op", "source", "all_permanents_named_version", "counter"])?;
        if as_u16(&map["all_permanents_named_version"]) != Some(1) {
            return Err(err("named remove_all_counters requires version 1"));
        }
        let kind = lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?;
        return Ok(Operation::RemoveAllCounters {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            counter: Some(kind),
        });
    }

    if map.contains_key("all_permanents_then_token_exile_version") {
        return Err(err(
            "remove_all_counters with token exile requires a dedicated sequence lowering",
        ));
    }

    require_exact_keys(map, &["op", "source", "predicate"])?;
    let predicate = lower_object_predicate_ext(
        &map["predicate"],
        Some(&[Zone::Battlefield]),
        None,
        None,
        ctx.schema_version,
        ctx.schema_version >= 6,
        ctx.schema_version >= 6,
        false,
    )?;
    Ok(Operation::RemoveAllCounters {
        predicate,
        counter: None,
    })
}

// ============================================================================
// Tokens & Living Weapon
// ============================================================================

fn lower_create_token(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    // Copy-token creation (V6): {"op": "create_token", "controller": "$controller",
    // "quantity": <int|expr>, "copy_of": "$target.0", [tapped, attacking, cleanup]}.
    if is_token_copy_effect(map) {
        if ctx.schema_version < 6 {
            return Err(err("copy-token creation requires schema version 6+"));
        }
        if targets.len() != 1 {
            return Err(err("copy-token creation requires exactly one target"));
        }
        let mut normalized = map.clone();
        let (tapped, attacking, cleanup) =
            extract_token_creation_options(&mut normalized, ctx.schema_version)?;
        let copy_of = validate_token_copy_effect(&normalized)?;
        if copy_of != "$target.0" {
            return Err(err(format!(
                "copy-token `copy_of` must be `$target.0`, got `{copy_of}`"
            )));
        }
        let qty = req_field(&normalized, "quantity")?;
        let amount = if qty.is_object() {
            lower_batch_amount(ctx, qty, "quantity")?
        } else {
            let count = qty
                .as_u64()
                .and_then(|v| if v > 0 { i32::try_from(v).ok() } else { None })
                .ok_or_else(|| err("copy-token quantity must be a positive i32"))?;
            AmountExpr::Fixed(count)
        };
        return Ok(Operation::CreateTokenCopy {
            target: 0,
            amount,
            recipient: None,
            tapped,
            attacking,
            cleanup,
            origin: CopySpecOrigin::Target,
            copy_exception: None,
            temporary_keywords: Vec::new(),
            keyword_duration: None,
        });
    }

    // Extended `copy_spec` token copy (V6): supports schema_version 1/6/9,
    // source/target/graveyard_target origins, closed CR 707.9 exceptions, and temporary keywords.
    if map.contains_key("copy_spec") {
        // Wave 8: origin-aware arity (unlocks `CopySpecOrigin::Source` with 0 targets).
        // Preserve existing dynamic `quantity` object support for targeted copies.
        if !map.get("quantity").is_some_and(Value::is_object) {
            return super::w7_inst_tokens_transform::lower_create_token_copy_spec(
                ctx,
                map,
                targets,
                derivatives,
            );
        }
        if ctx.schema_version < 6 {
            return Err(err("copy-token creation requires schema version 6+"));
        }
        if targets.len() != 1 {
            return Err(err("copy-token creation requires exactly one target"));
        }
        let mut normalized = map.clone();
        let (tapped, attacking, opt_cleanup) =
            extract_token_creation_options(&mut normalized, ctx.schema_version)?;
        require_exact_keys(&normalized, &["op", "controller", "quantity", "copy_spec"])?;
        if str_field(&normalized, "controller") != Some("$controller") {
            return Err(err("copy-token `copy_spec` requires `$controller`"));
        }
        let parsed = parse_extended_copy_spec(&normalized["copy_spec"])?;
        let cleanup = merge_copy_spec_cleanup(opt_cleanup, parsed.cleanup)?;
        let keyword_duration = parsed.effective_keyword_duration();
        let qty = req_field(&normalized, "quantity")?;
        let amount = if qty.is_object() {
            lower_batch_amount(ctx, qty, "quantity")?
        } else {
            let count = qty
                .as_u64()
                .and_then(|v| if v > 0 { i32::try_from(v).ok() } else { None })
                .ok_or_else(|| err("copy-token quantity must be a positive i32"))?;
            AmountExpr::Fixed(count)
        };
        return Ok(Operation::CreateTokenCopy {
            target: 0,
            amount,
            recipient: None,
            tapped,
            attacking,
            cleanup,
            origin: parsed.origin,
            copy_exception: parsed.copy_exception,
            temporary_keywords: parsed.temporary_keywords,
            keyword_duration,
        });
    }

    // Target-controller token result (e.g. following destroy or V6 exile_permanent on $target.0).
    let recipient = if let Some(ctrl_obj) = map.get("controller").and_then(Value::as_object) {
        if ctx.schema_version < 3
            || !is_target_info_ref(ctrl_obj, "target_controller_information")
            || !is_permanent_target_list(targets)
            || !ctx.has_capability("resolution.target_controller_information")
        {
            return Err(err("target-controller token lacks proved controller binding"));
        }
        let ability = require_ability(ctx)?;
        let idx = ctx
            .current_instruction_index
            .ok_or_else(|| err("target-controller token requires an instruction index"))?;
        if idx == 0 || idx >= ability.effects.len() {
            return Err(err("target-controller token lacks preceding removal"));
        }
        let prefix = ability.effects[idx - 1]
            .as_object()
            .ok_or_else(|| err("preceding instruction must be an object"))?;
        let after_destroy = str_field(prefix, "op") == Some("destroy")
            && str_field(prefix, "card") == Some("$target.0");
        let after_exile = ctx.schema_version >= 6
            && is_exile_permanent_target0(&ability.effects[idx - 1]);
        if !after_destroy && !after_exile {
            return Err(err(
                "target-controller token lacks preceding destroy or V6 exile_permanent on `$target.0`",
            ));
        }
        if after_destroy {
            let _ = parse_regeneration(prefix)?;
        }
        Some(RecipientRef::TargetController { slot: 0 })
    } else if ctx.schema_version >= 6
        && str_field(map, "controller") == Some("$target.current_controller.0")
    {
        if targets.len() != 1 {
            return Err(err(
                "target-controller token requires exactly one target",
            ));
        }
        let ability = require_ability(ctx)?;
        let idx = ctx
            .current_instruction_index
            .ok_or_else(|| err("target-controller token requires an instruction index"))?;
        if idx >= ability.effects.len() {
            return Err(err(
                "target-controller token instruction index out of bounds",
            ));
        }
        // Inside `resolve_stack_counter_followup` / `counter_stack_followup` child body:
        // the enclosing effect at `idx` is the stack-counter op on `$target.0`.
        let inside_counter_followup = ctx.instruction_child_depth > 0
            && ability.effects[idx].as_object().is_some_and(|parent| {
                matches!(
                    str_field(parent, "op"),
                    Some(
                        "resolve_stack_counter_followup"
                            | "counter_stack_followup"
                            | "counter_spell"
                    )
                ) && (str_field(parent, "stack") == Some("$target.0")
                    || str_field(parent, "target") == Some("$target.0"))
            });
        // Or flat sequence immediately following a stack-counter or permanent-removal op on `$target.0`.
        let after_removal_or_counter = idx > 0
            && ability.effects[idx - 1].as_object().is_some_and(|prefix| {
                let is_counter = str_field(prefix, "op") == Some("counter_stack_target")
                    && str_field(prefix, "stack") == Some("$target.0");
                let is_destroy = str_field(prefix, "op") == Some("destroy")
                    && str_field(prefix, "card") == Some("$target.0");
                let is_exile = is_exile_permanent_target0(&ability.effects[idx - 1]);
                is_counter || is_destroy || is_exile
            });
        if !inside_counter_followup && !after_removal_or_counter {
            return Err(err(
                "target-controller token `$target.current_controller.0` lacks stack-counter or permanent-removal op on `$target.0`",
            ));
        }
        if !inside_counter_followup {
            if let Some(prefix) = ability.effects[idx - 1].as_object() {
                if str_field(prefix, "op") == Some("destroy") {
                    let _ = parse_regeneration(prefix)?;
                }
            }
        }
        Some(RecipientRef::TargetController { slot: 0 })
    } else {
        if !targets.is_empty() {
            let multi_independent = ctx.schema_version >= 6
                && str_field(map, "controller") == Some("$controller")
                && ctx
                    .current_ability
                    .is_some_and(|ab| ab.effects.len() > 1)
                && !json_mentions_target(map);
            if !multi_independent {
                return Err(err("controller create_token does not accept targets"));
            }
        }
        None
    };

    // Normalize controller to "$controller" when deriving the token definition.
    let mut normalized = map.clone();
    if recipient.is_some() {
        normalized.insert("controller".to_owned(), Value::String("$controller".to_owned()));
    }

    // Attack-this-combat token creation (V5+).
    if ctx.schema_version >= 5
        && (map.contains_key("created_token_attack_this_combat")
            || map.contains_key("created_token_haste_version"))
    {
        let ability = require_ability(ctx)?;
        let condition_ok = ability.event_condition.as_ref().is_none_or(|cond| {
            cond == &serde_json::json!({
                "all": [
                    { "field": "player", "op": "eq", "value": "$source.controller" },
                    { "field": "step", "op": "eq", "value": "beginning_combat" },
                ]
            })
        });
        if map.get("created_token_attack_this_combat").and_then(as_u16) != Some(1)
            || map.get("created_token_haste_version").and_then(as_u16) != Some(1)
            || map.get("quantity").and_then(as_u16) != Some(1)
            || !is_event_zone(ctx, "step.begin", "battlefield")
            || !condition_ok
            || !has_all_caps(
                ctx,
                &[
                    "token.creation.fixed_attack_this_combat",
                    "token.creation.fixed_temporary_haste",
                ],
            )
        {
            return Err(err("attack-this-combat token lacks exact beginning-combat frame"));
        }
        normalized.remove("created_token_attack_this_combat");
        normalized.remove("created_token_haste_version");
        let token_def = lower_fixed_token(ctx, &Value::Object(normalized))?;
        let token = register_token(derivatives, token_def);
        return Ok(Operation::CreateTokenAttackThisCombat { token });
    }

    // Extract operation-level entry/cleanup options (`tapped`, `attacking`, `cleanup`).
    let (tapped, attacking, cleanup) =
        extract_token_creation_options(&mut normalized, ctx.schema_version)?;

    // Dynamic quantity token creation (V3+).
    let quantity_val = req_field(map, "quantity")?;
    if quantity_val.is_object() {
        if ctx.schema_version < 3 {
            return Err(err("dynamic token quantity requires schema version 3+"));
        }
        let amount = lower_batch_amount(ctx, quantity_val, "quantity")?;
        normalized.insert("quantity".to_owned(), Value::from(1));
        let token_def = lower_fixed_token(ctx, &Value::Object(normalized))?;
        let token = register_token(derivatives, token_def);
        return Ok(Operation::CreateTokenAmount {
            token,
            amount,
            recipient,
            tapped,
            attacking,
            cleanup,
        });
    }

    // Fixed creature, artifact creature (Germ), or predefined ability token
    // (Treasure, Gold, Food, Clue, Map, Shard).
    let count = quantity_val
        .as_u64()
        .and_then(|v| if v > 0 { u32::try_from(v).ok() } else { None })
        .ok_or_else(|| err("create_token quantity must be a positive u32"))?;
    let token_def = lower_fixed_token(ctx, &Value::Object(normalized))?;
    let token = register_token(derivatives, token_def);
    Ok(Operation::CreateToken {
        token,
        count,
        recipient,
        tapped,
        attacking,
        cleanup,
    })
}

fn is_attachable_equipment_face(ctx: &LoweringContext<'_>) -> bool {
    let Some(face) = ctx.face else {
        return false;
    };
    let (_, types, subtypes) = super::input::parse_type_line(&face.type_line);
    let has_equip_subtype = subtypes.iter().any(|s| s == "equipment")
        && !subtypes.iter().any(|s| s == "aura" || s == "fortification");
    let is_equipment = types.len() == 1 && types[0] == "artifact" && has_equip_subtype;
    let is_reconfigure = ctx.schema_version >= 6
        && types.iter().any(|t| t == "artifact")
        && types.iter().any(|t| t == "creature")
        && has_equip_subtype;
    is_equipment || is_reconfigure
}

fn lower_living_weapon(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6
        || !targets.is_empty()
        || !is_event_zone(ctx, "permanent.enter.self", "battlefield")
    {
        return Err(err(
            "create_token_then_attach_source requires V6 untargeted self-entry trigger",
        ));
    }
    require_exact_keys(
        map,
        &["op", "schema_version", "source", "controller", "token", "token_mechanics"],
    )?;
    let has_attach_keyword = ATTACH_TOKEN_CAPABILITIES
        .iter()
        .any(|cap| ctx.has_capability(cap));
    let is_plain_equipment_etb_token = !has_attach_keyword
        && ctx.schema_version >= 6
        && is_attachable_equipment_face(ctx)
        && ctx.has_capability("trigger.event.normalized_zone_change")
        && ctx.has_capability("trigger.placement.apnap");
    if as_u16(&map["schema_version"]) != Some(1)
        || str_field(map, "source") != Some("$source.zone_object")
        || str_field(map, "controller") != Some("$controller")
        || !has_all_caps(
            ctx,
            &[
                "attachment.action.fixed_source",
                "token.creation.fixed_definition",
            ],
        )
        || !(has_attach_keyword || is_plain_equipment_etb_token)
    {
        return Err(err(
            "Living Weapon / For Mirrodin! / Job Select lacks its exact source or capabilities",
        ));
    }
    let extra_mechanics: Vec<&str> = if has_attach_keyword {
        if !is_single_str_array(&map["token_mechanics"], "cr-111-tokens") {
            return Err(err(
                "Living Weapon / For Mirrodin! / Job Select needs its checked entry, fixed source and created recipient",
            ));
        }
        Vec::new()
    } else {
        let mechanics = map["token_mechanics"]
            .as_array()
            .ok_or_else(|| err("Equipment token-entry trigger requires an array of token_mechanics"))?;
        let mut names = Vec::with_capacity(mechanics.len());
        let mut has_cr_111 = false;
        for entry in mechanics {
            let name = entry
                .as_str()
                .ok_or_else(|| err("Equipment token_mechanics entry must be a string"))?;
            if name == "cr-111-tokens" {
                has_cr_111 = true;
            } else {
                names.push(name);
            }
        }
        if !has_cr_111 {
            return Err(err(
                "Equipment token-entry trigger requires cr-111-tokens in token_mechanics",
            ));
        }
        names
    };
    let token_obj = map["token"]
        .as_object()
        .ok_or_else(|| err("Living Weapon token must be an object"))?;
    if as_u16(&token_obj["quantity"]) != Some(1)
        || str_field(token_obj, "controller") != Some("$controller")
    {
        return Err(err("Living Weapon requires one controller-owned token"));
    }
    let token_ctx = match ctx.current_instruction_index {
        Some(_) => *ctx,
        None => ctx.for_instruction(0),
    };
    let token_def = lower_fixed_token(&token_ctx, &map["token"])?;
    for mechanic in extra_mechanics {
        let covered = token_def.keywords.iter().any(|kw| {
            let label = kw.label();
            label.eq_ignore_ascii_case(mechanic)
                || label.to_ascii_lowercase().replace(' ', "-") == mechanic
        });
        if !covered {
            return Err(err(format!(
                "Equipment token-entry trigger token_mechanics entry {mechanic:?} is not represented on the lowered token"
            )));
        }
    }
    let token = register_token(derivatives, token_def);
    Ok(Operation::CreateTokenThenAttachSource { token })
}

fn lower_created_token_fights(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.effects.len() != 1
    {
        return Err(err("created_token_fights requires one untargeted V6 resolving spell"));
    }
    require_exact_keys(map, &["op", "created_token_fights", "token"])?;
    if as_u16(&map["created_token_fights"]) != Some(1)
        || !has_all_caps(
            ctx,
            &[
                "token.creation.fixed_opponent_fights",
                "damage.creature_power.fixed_interaction",
                "damage.batch.fixed_set",
                "damage.amount.positive",
                "damage.result.multitype_permanent",
                "token.creation.fixed_definition",
                "token.creation.quantity_replacement",
            ],
        )
    {
        return Err(err("created_token_fights lacks required version or capabilities"));
    }
    let token_spec = map["token"]
        .as_object()
        .ok_or_else(|| err("created_token_fights token must be an object"))?;
    require_exact_keys(token_spec, &["name", "characteristics"])?;
    let mut synth = Map::new();
    synth.insert("op".to_owned(), Value::String("create_token".to_owned()));
    synth.insert("controller".to_owned(), Value::String("$controller".to_owned()));
    synth.insert("quantity".to_owned(), Value::from(1));
    synth.insert("name".to_owned(), token_spec["name"].clone());
    synth.insert("characteristics".to_owned(), token_spec["characteristics"].clone());
    let token_def = lower_fixed_token(ctx, &Value::Object(synth))?;
    let token = register_token(derivatives, token_def);
    Ok(Operation::CreateTokenFightOpponents { token })
}

// ============================================================================
// Continuous temporary modifiers
// ============================================================================

fn lower_target_or_source_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_target_or_source_modifier_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            if str_field(map, "op") == Some("grant_keyword_until_end_of_turn") {
                super::w9_damage_modifiers::lower_grant_keyword_w9(ctx, map, targets, derivatives)
            } else {
                super::w9_damage_modifiers::lower_source_or_target_stats_w9(
                    ctx,
                    map,
                    targets,
                    derivatives,
                )
            }
            .map_err(|_| existing_err)
        }
    }
}

fn lower_target_or_source_modifier_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = req_str(map, "op")?;
    let card = req_str(map, "card")?;

    // V6 source-bound modifier on battlefield non-resolve ability.
    if ctx.schema_version >= 6 && card == "$source.zone_object" && targets.is_empty() {
        let ab = require_ability(ctx)?;
        if ab.active_zone != "battlefield" || ab.event == "resolve" {
            return Err(err("source modifier requires a battlefield non-resolve ability"));
        }
        let modifier = match op {
            "grant_keyword_until_end_of_turn" => {
                require_exact_keys(map, &["op", "card", "keyword"])?;
                let kw = parse_single_keyword(req_str(map, "keyword")?, ctx.schema_version)?;
                build_modifier(0, 0, vec![kw])?
            }
            "modify_stats_until_end_of_turn" => {
                require_exact_keys(map, &["op", "card", "power", "toughness"])?;
                build_modifier(req_i32(map, "power")?, req_i32(map, "toughness")?, Vec::new())?
            }
            _ => return Err(err("unexpected modifier opcode")),
        };
        return Ok(Operation::ModifySource { modifier });
    }

    if targets.len() != 1 || card != "$target.0" {
        return Err(err("target modifier requires `$target.0` and one target slot"));
    }
    if op == "grant_keyword_until_end_of_turn" {
        require_exact_keys(map, &["op", "card", "keyword"])?;
        let kw = parse_single_keyword(req_str(map, "keyword")?, ctx.schema_version)?;
        return Ok(Operation::ModifyTarget {
            target: 0,
            modifier: build_modifier(0, 0, vec![kw])?,
            condition: None,
        });
    }

    let modifier = build_modifier(req_i32(map, "power")?, req_i32(map, "toughness")?, Vec::new())?;
    if !map.contains_key("target_condition") {
        require_exact_keys(map, &["op", "card", "power", "toughness"])?;
        return Ok(Operation::ModifyTarget {
            target: 0,
            modifier,
            condition: None,
        });
    }
    require_exact_keys(map, &["op", "card", "power", "toughness", "target_condition"])?;
    let cond = map["target_condition"]
        .as_object()
        .ok_or_else(|| err("target_condition must be an object"))?;
    require_exact_keys(cond, &["has_any_counter", "queries_any"])?;
    if cond["has_any_counter"].as_bool() != Some(false) {
        return Err(err("target_condition requires `has_any_counter: false`"));
    }
    let queries = req_array(cond, "queries_any")?;
    if queries.len() != 1 {
        return Err(err("target_condition requires exactly one query"));
    }
    let predicate = lower_object_predicate_ext(
        &queries[0],
        None,
        None,
        None,
        ctx.schema_version,
        ctx.schema_version >= 6,
        ctx.schema_version >= 6,
        false,
    )?;
    Ok(Operation::ModifyTarget {
        target: 0,
        modifier,
        condition: Some(predicate),
    })
}

fn optional_modifier_keywords(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<Vec<Keyword>> {
    match map.get("keywords") {
        Some(Value::Null) if schema_version >= 6 => Ok(Vec::new()),
        Some(value) => lower_modifier_keywords(value, schema_version),
        None if schema_version >= 6 => Ok(Vec::new()),
        None => Err(err("modifier requires `keywords` field prior to schema version 6")),
    }
}

fn lower_source_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_source_modifier_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            match super::w9_damage_modifiers::lower_source_or_target_stats_w9(
                ctx,
                map,
                targets,
                derivatives,
            ) {
                Ok(op) => Ok(op),
                Err(w9_err) => {
                    // Wave 8Z-1 soundness guard: never let `w7_inst_modifiers_pump` ->
                    // `w8_inst_modify_multi` drop optional target cardinality (`up_to`,
                    // `count_parameter`, `support_source_context`) on `cards: "$targets"`
                    // when `w9_damage_modifiers` already rejected it.
                    if ctx.schema_version >= 6
                        && !map.contains_key("card")
                        && str_field(map, "cards") == Some("$targets")
                        && ctx
                            .current_ability
                            .and_then(|ab| ab.target_schema.as_ref())
                            .and_then(Value::as_object)
                            .is_some_and(|ts| {
                                ts.contains_key("up_to")
                                    || ts.contains_key("count_parameter")
                                    || ts.contains_key("support_source_context")
                            })
                    {
                        return Err(w9_err);
                    }
                    super::w7_inst_modifiers_pump::lower_source_or_target_modifier_w7(
                        ctx,
                        map,
                        targets,
                        derivatives,
                    )
                    .map_err(|_| existing_err)
                }
            }
        }
    }
}

fn lower_source_modifier_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("apply_source_characteristics_until_end_of_turn requires schema version 3+"));
    }
    let ab = require_ability(ctx)?;
    let source_zone_ok = ab.active_zone == "battlefield"
        || (ctx.schema_version >= 6 && ab.event == "activate");
    if !source_zone_ok || ab.event == "resolve" {
        return Err(err("source characteristics modifier requires a battlefield non-resolve ability or V6 activation"));
    }
    // Lossless V6 target keyword grant encoded on `apply_source_characteristics_until_end_of_turn`
    // (e.g. Witch's Clinic: empty `ability_fragments`, `exclude_source: false`, `printed_only: false`).
    if ctx.schema_version >= 6
        && str_field(map, "card") == Some("$target.0")
        && targets.len() == 1
        && map.contains_key("ability_fragments")
    {
        const ALLOWED_TARGET_KW_KEYS: &[&str] = &[
            "op",
            "card",
            "keywords",
            "ability_fragments",
            "exclude_source",
            "printed_only",
            "schema_version",
            "power",
            "toughness",
        ];
        if map
            .keys()
            .all(|k| ALLOWED_TARGET_KW_KEYS.contains(&k.as_str()))
            && map.get("ability_fragments").and_then(Value::as_array).is_some_and(Vec::is_empty)
        {
            let exclude_source = map.get("exclude_source").and_then(Value::as_bool);
            let printed_only = map.get("printed_only").and_then(Value::as_bool);
            let is_plain_target_grant = exclude_source == Some(false)
                && printed_only == Some(false)
                && (ctx.has_capability(
                    "continuous.resolution.fixed_characteristics_until_end_of_turn",
                ) || ctx.has_capability(
                    "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
                ));
            let is_backup_keyword_grant = exclude_source == Some(true)
                && printed_only == Some(true)
                && ab.event == "permanent.enter"
                && ab.active_zone == "battlefield"
                && ctx.has_capability("trigger.keyword.backup");
            if is_plain_target_grant || is_backup_keyword_grant {
                let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
                let power = match map.get("power") {
                    None | Some(Value::Null) => 0,
                    Some(v) => as_i32(v).ok_or_else(|| err("field `power` must be an i32 integer"))?,
                };
                let toughness = match map.get("toughness") {
                    None | Some(Value::Null) => 0,
                    Some(v) => {
                        as_i32(v).ok_or_else(|| err("field `toughness` must be an i32 integer"))?
                    }
                };
                let condition = if is_backup_keyword_grant {
                    Some(ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        exclude_source: true,
                        ..ObjectPredicate::default()
                    })
                } else {
                    None
                };
                return Ok(Operation::ModifyTarget {
                    target: 0,
                    modifier: build_modifier(power, toughness, keywords)?,
                    condition,
                });
            }
        }
    }
    let is_bound_attacker = ctx.schema_version >= 6
        && str_field(map, "card") == Some("$event.permanent_object")
        && ab.event == "creature.attacks"
        && ab.active_zone == "battlefield"
        && targets.is_empty()
        && ctx.has_capability("resolution.event_object.attack_characteristics");
    let card_ok = is_bound_attacker
        || str_field(map, "card") == Some("$source.zone_object")
        || (ctx.schema_version >= 6 && str_field(map, "card") == Some("$source"));
    if !card_ok {
        return Err(err("source modifier requires `$source.zone_object`"));
    }
    const REQUIRED_BASE: &[&str] = &["op", "card", "power", "toughness"];
    const UNSET: &[&str] = &[
        "base_power",
        "base_toughness",
        "set_card_types",
        "set_subtypes",
        "set_colors",
    ];
    if ctx.schema_version < 6 {
        for key in REQUIRED_BASE {
            if !map.contains_key(*key) {
                return Err(err(format!("source modifier missing required field `{key}`")));
            }
        }
    } else if !map.contains_key("op") || !map.contains_key("card") {
        return Err(err("source modifier missing required `op` or `card` field"));
    }
    for key in map.keys() {
        if !REQUIRED_BASE.contains(&key.as_str())
            && key != "keywords"
            && !(ctx.schema_version >= 6 && key == "duration")
            && !UNSET.contains(&key.as_str())
        {
            return Err(err(format!("source modifier has unexpected field `{key}`")));
        }
    }
    if ctx.schema_version >= 6 {
        if let Some(dur) = map.get("duration") {
            if !matches!(dur.as_str(), Some("end_of_turn" | "until_end_of_turn")) {
                return Err(err("source modifier `duration` must be `end_of_turn` or `until_end_of_turn`"));
            }
        }
    }
    if ctx.schema_version < 6 {
        if !map.contains_key("keywords") || UNSET.iter().any(|k| !map.contains_key(*k)) {
            return Err(err("pre-V6 source modifier requires keywords and explicit null overrides"));
        }
    }
    let cap_ok = if ctx.schema_version >= 6 {
        ctx.has_capability("continuous.resolution.fixed_source_characteristics_until_end_of_turn")
            || ctx.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn")
    } else {
        has_all_caps(
            ctx,
            &[
                "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
            ],
        )
    };
    if !cap_ok {
        return Err(err("source modifier lacks its fixed characteristics capability"));
    }
    for key in UNSET {
        if map.get(*key).is_some_and(|v| !v.is_null()) {
            return Err(err(format!(
                "source modifier field `{key}` requires an extended Modifier override primitive"
            )));
        }
    }
    if !targets.is_empty() && !source_modifier_follows_human_return(ctx, map) {
        return Err(err("source modifier cannot carry unsupported targets"));
    }
    let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
    let allow_omitted_stats = ctx.schema_version >= 6 && !keywords.is_empty();
    let power = match map.get("power") {
        None | Some(Value::Null) if allow_omitted_stats => 0,
        Some(v) => as_i32(v).ok_or_else(|| err("field `power` must be an i32 integer"))?,
        None => return Err(err("missing required field `power`")),
    };
    let toughness = match map.get("toughness") {
        None | Some(Value::Null) if allow_omitted_stats => 0,
        Some(v) => as_i32(v).ok_or_else(|| err("field `toughness` must be an i32 integer"))?,
        None => return Err(err("missing required field `toughness`")),
    };
    let modifier = build_modifier(power, toughness, keywords)?;
    if is_bound_attacker {
        Ok(Operation::ModifyBoundAttacker { modifier })
    } else {
        Ok(Operation::ModifySource { modifier })
    }
}

fn source_modifier_follows_human_return(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> bool {
    let Some(ab) = ctx.current_ability else {
        return false;
    };
    ctx.schema_version >= 6
        && ctx.current_instruction_index == Some(1)
        && ab.event == "activate"
        && ab.active_zone == "battlefield"
        && ab.effects.len() == 2
        && ab.effects[0].as_object().is_some_and(|e| {
            str_field(e, "op") == Some("bounce") && str_field(e, "card") == Some("$target.0")
        })
        && map.get("power").and_then(Value::as_i64) == Some(0)
        && map.get("toughness").and_then(Value::as_i64) == Some(0)
        && map
            .get("keywords")
            .and_then(Value::as_array)
            .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some("Indestructible"))
        && has_all_caps(
            ctx,
            &[
                "permanent.return.owner_hand",
                "resolution.effect_sequence.fixed_clauses",
            ],
        )
}

fn lower_selection_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_selection_modifier_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w9_damage_modifiers::lower_selection_modifier_w9(ctx, map, targets, derivatives)
                .or_else(|_| {
                    super::w7_inst_modifiers_pump::lower_selection_modifier_w7(
                        ctx,
                        map,
                        targets,
                        derivatives,
                    )
                })
                .map_err(|_| existing_err)
        }
    }
}

fn lower_selection_modifier_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !targets.is_empty() {
        return Err(err("selection modifier does not accept targets"));
    }
    let has_keywords = map.contains_key("keywords");
    if has_keywords || ctx.schema_version < 6 {
        require_exact_keys(map, &["op", "predicate", "power", "toughness", "keywords"])?;
    } else {
        require_exact_keys(map, &["op", "predicate", "power", "toughness"])?;
    }

    let allow_v6_pred = ctx.schema_version >= 6;

    // Dynamic paired +X/+X selection modifier (e.g. Overwhelming Stampede, public query, or X).
    if map["power"].is_object() || map["toughness"].is_object() {
        let dynamic_source_ok = is_spell_source(ctx)
            || is_event_zone(ctx, "permanent.enter.self", "battlefield")
            || is_event_zone(ctx, "creature.attacks", "battlefield")
            || is_event_zone(ctx, "activate", "battlefield");
        if ctx.schema_version < 6 || !dynamic_source_ok {
            return Err(err("dynamic selection modifier requires a V6 resolving spell or admitted battlefield ability"));
        }
        let amount = if map["power"]
            .as_object()
            .and_then(|o| str_field(o, "origin"))
            == Some("public_characteristic_aggregate")
        {
            if !has_all_caps(
                ctx,
                &[
                    "continuous.resolution.fixed_characteristics_until_end_of_turn",
                    "quantity_expression.public_characteristic_aggregate",
                    "quantity_expression.scalar_effect_amount",
                ],
            ) {
                return Err(err("dynamic selection modifier lacks aggregate capabilities"));
            }
            lower_paired_stat_aggregate(&map["power"], &map["toughness"], ctx.schema_version)?
        } else if map["power"] == map["toughness"] {
            if !ctx.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn") {
                return Err(err("dynamic selection modifier lacks continuous capability"));
            }
            let lowered = lower_amount_with_bindings(&map["power"], None, None, ctx.schema_version)?;
            match &lowered {
                AmountExpr::Captured(BoundAmountRef::AnnouncedX) => require_announced_x(ctx)?,
                AmountExpr::SourceStat { .. } | AmountExpr::PublicQuery { .. } => {}
                _ => {
                    return Err(err(
                        "dynamic selection modifier requires aggregate, public query, source stat, or announced X",
                    ));
                }
            }
            lowered
        } else {
            return Err(err(
                "asymmetric dynamic selection modifier requires separate power/toughness AmountExpr on Operation::ModifySelectionDynamic",
            ));
        };
        let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
        let predicate = lower_object_predicate_ext(
            &map["predicate"],
            Some(&[Zone::Battlefield]),
            None,
            None,
            ctx.schema_version,
            allow_v6_pred,
            allow_v6_pred,
            allow_v6_pred,
        )?;
        return Ok(Operation::ModifySelectionDynamic {
            predicate,
            amount,
            keywords,
        });
    }

    let power = req_i32(map, "power")?;
    let toughness = req_i32(map, "toughness")?;
    let keywords = optional_modifier_keywords(map, ctx.schema_version)?;
    let predicate = lower_object_predicate_ext(
        &map["predicate"],
        None,
        None,
        None,
        ctx.schema_version,
        allow_v6_pred,
        allow_v6_pred,
        allow_v6_pred,
    )?;
    Ok(Operation::ModifySelection {
        predicate,
        modifier: build_modifier(power, toughness, keywords)?,
    })
}

// ============================================================================
// Tap / untap / regenerate / combat declaration restrictions
// ============================================================================

fn lower_tap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_tap_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w7_inst_combat_tap::lower_tap_ext(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_tap_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    if str_field(map, "card") != Some("$target.0") || targets.len() != 1 {
        return Err(err("tap requires `$target.0` and exactly one target"));
    }
    if ctx.schema_version >= 6 {
        require_resolving_source(ctx, true, true)?;
        if !is_permanent_target_list(targets) {
            return Err(err("tap requires a battlefield permanent target"));
        }
        return Ok(Operation::TapTarget { target: 0 });
    }
    if ctx.schema_version < 4
        || !is_event_zone(ctx, "permanent.enter.self", "battlefield")
        || !has_all_caps(ctx, &["permanent.tap.effect", "target.revalidate_resolution"])
    {
        return Err(err("tap requires a V4+ self-entry trigger targeting one creature"));
    }
    Ok(Operation::TapTarget { target: 0 })
}

fn lower_untap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("untap requires schema version 6+"));
    }
    require_exact_keys(map, &["op", "card"])?;
    let card = req_str(map, "card")?;
    // Untap source (e.g. Thermo-Alchemist trigger).
    if (card == "$source.zone_object" || card == "$source") && targets.is_empty() {
        let ab = require_ability(ctx)?;
        if ab.active_zone != "battlefield" || ab.event == "resolve" {
            return Err(err("untap_source requires a battlefield non-resolve ability"));
        }
        return Ok(Operation::UntapSource);
    }
    // Untap target permanent (mirrors TapTarget for schema_version >= 6).
    if card == "$target.0" && targets.len() == 1 {
        require_resolving_source(ctx, true, true)?;
        return Ok(Operation::UntapTarget { target: 0 });
    }
    Err(err("untap lacks an admitted source or target binding"))
}

fn lower_regenerate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    let card = req_str(map, "card")?;
    // Self-regeneration (e.g. Thrun).
    if ctx.schema_version >= 6
        && card == "$source.zone_object"
        && targets.is_empty()
        && is_event_zone(ctx, "activate", "battlefield")
        && ctx.has_capability("permanent.regeneration.self_activation")
    {
        return Ok(Operation::RegenerateSource);
    }
    if ctx.schema_version >= 5
        && card == "$target.0"
        && targets == [TargetRequirement::Creature]
        && is_event_zone(ctx, "activate", "battlefield")
        && ctx.has_capability("permanent.regeneration.fixed_effect")
    {
        return Ok(Operation::Regenerate { target: 0 });
    }
    Err(err("regenerate requires an exact activated source or target creature"))
}

fn lower_declaration_restriction(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 {
        return Err(err("declaration restriction grant requires schema version 5+"));
    }
    require_exact_keys(map, &["op", "card", "restriction"])?;
    let card = req_str(map, "card")?;
    let restriction = combat_restrictions::lower_declaration_restriction(
        &map["restriction"],
        ctx.schema_version,
    )?;
    if card == "$source.zone_object" && targets.is_empty() && ctx.schema_version >= 6 {
        return Ok(Operation::GrantSelfDeclarationRestriction { restriction });
    }
    if card == "$target.0" && is_creature_target_list(targets) {
        let is_string_restriction = map["restriction"].is_string();
        let cap_ok = if is_string_restriction {
            ctx.has_capability("continuous.resolution.declaration_rules_until_end_of_turn")
        } else {
            ctx.has_capability("combat.declaration.temporary_blocker_predicate")
        };
        if !cap_ok {
            return Err(err("declaration restriction grant lacks its required capability"));
        }
        return Ok(Operation::GrantDeclarationRestriction {
            target: 0,
            restriction,
        });
    }
    Err(err("declaration restriction requires `$target.0` creature or V6 `$source.zone_object`"))
}

// ============================================================================
// Library & hand selection
// ============================================================================

fn lower_scry(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_scry_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w9_scry_surveil_mill::lower_scry(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_scry_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("scry requires schema version 4+"));
    }
    require_event_zone_in(ctx, &[("resolve", "stack"), ("activate", "battlefield")])?;
    require_exact_keys(map, &["op", "player", "count"])?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err("scry requires `$controller`"));
    }
    let count = as_positive_u16(&map["count"])
        .ok_or_else(|| err("scry count must be a positive u16"))?;
    Ok(Operation::Library {
        instruction: LibraryInstruction::Scry { count },
    })
}

fn lower_surveil(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_surveil_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w9_scry_surveil_mill::lower_surveil(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_surveil_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("surveil requires schema version 4+"));
    }
    require_event_zone_in(ctx, LIBRARY_ACTION_EVENTS)?;
    if !ctx.has_capability("library.surveil.fixed_controller") {
        return Err(err("surveil lacks library.surveil.fixed_controller capability"));
    }
    let count = as_positive_u16(req_field(map, "count")?)
        .ok_or_else(|| err("surveil count must be a positive u16"))?;
    if exact_keys(map, &["op", "player", "count"])
        && str_field(map, "player") == Some("$controller")
        && targets.is_empty()
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::Surveil { count },
        });
    }
    if exact_keys(map, &["op", "player", "count", "optional"])
        && str_field(map, "player") == Some("$controller")
        && map["optional"].as_bool() == Some(true)
        && targets.is_empty()
    {
        return Ok(Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::Library {
                    instruction: LibraryInstruction::Surveil { count },
                }],
            },
        });
    }
    Err(err("surveil shape or target binding is outside the closed LibraryInstruction contract"))
}

fn lower_mill(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_mill_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w9_scry_surveil_mill::lower_mill(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_mill_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("mill requires schema version 4+"));
    }
    require_event_zone_in(ctx, LIBRARY_ACTION_EVENTS)?;
    if !ctx.has_capability("zone.mill.fixed") {
        return Err(err("mill lacks zone.mill.fixed capability"));
    }
    let count = as_positive_u16(req_field(map, "count")?)
        .ok_or_else(|| err("mill count must be a positive u16"))?;
    if exact_keys(map, &["op", "player", "count"])
        && str_field(map, "player") == Some("$controller")
        && targets.is_empty()
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::Mill {
                count,
                player: MillPlayer::Controller,
            },
        });
    }
    if ctx.schema_version >= 6 {
        if exact_keys(map, &["op", "player", "count"])
            && str_field(map, "player") == Some("$target.0")
            && is_player_target_list(targets)
        {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count,
                    player: MillPlayer::Target { slot: 0 },
                },
            });
        }
        if exact_keys(map, &["op", "scope", "count"]) && targets.is_empty() {
            let player = match str_field(map, "scope") {
                Some("all_active_players") => MillPlayer::AllActive,
                Some("controller_opponents") => MillPlayer::Opponents,
                _ => {
                    return Err(err(
                        "mill shape or target binding is outside the closed LibraryInstruction contract",
                    ));
                }
            };
            return Ok(Operation::Library {
                instruction: LibraryInstruction::Mill { count, player },
            });
        }
    }
    Err(err("mill shape or target binding is outside the closed LibraryInstruction contract"))
}

fn lower_explore(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_explore_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w9_combat_extra::lower_explore(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_explore_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("explore requires schema version 4+"));
    }
    require_event_zone_in(ctx, LIBRARY_ACTION_EVENTS)?;
    if exact_keys(map, &["op", "player", "card"]) {
        if str_field(map, "player") == Some("$source.controller")
            && str_field(map, "card") == Some("$source")
            && targets.is_empty()
        {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::Explore { target: None },
            });
        }
        if str_field(map, "player") == Some("$target.controller.0")
            && str_field(map, "card") == Some("$target.0")
            && is_creature_target_list(targets)
        {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::Explore { target: Some(0) },
            });
        }
    }
    Err(err("explore shape or target binding is outside the closed LibraryInstruction contract"))
}

fn lower_search(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_search_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(_) => super::w9_land_search::lower_search_w9(ctx, map, targets, derivatives),
    }
}

fn lower_search_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("search requires schema version 4+"));
    }
    require_event_zone_in(ctx, LIBRARY_SPLIT_EVENTS)?;
    if !targets.is_empty()
        || str_field(map, "zone") != Some("library")
        || map.get("shuffle_after").and_then(Value::as_bool) != Some(true)
    {
        return Err(err("search requires untargeted library search with shuffle_after: true"));
    }
    let count = map
        .get("count")
        .and_then(Value::as_object)
        .ok_or_else(|| err("search count bounds must be an object"))?;
    let min = as_u16(&count["minimum"]).ok_or_else(|| err("search minimum must be u16"))?;
    let max = as_u16(&count["maximum"]).ok_or_else(|| err("search maximum must be u16"))?;
    let selector = map
        .get("selector")
        .and_then(Value::as_object)
        .ok_or_else(|| err("search selector must be an object"))?;
    let dest = req_str(map, "destination")?;

    // Single basic land -> battlefield tapped (classic ramp).
    if is_basic_land_selector(selector)
        && min == 1
        && max == 1
        && dest == "battlefield"
        && exact_keys(
            map,
            &[
                "op",
                "count",
                "destination",
                "enters_tapped_override",
                "selector",
                "shuffle_after",
                "zone",
            ],
        )
        && map["enters_tapped_override"].as_bool() == Some(true)
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::BattlefieldTapped,
            },
        });
    }

    // Single basic land -> hand revealed (e.g. Bushwhack mode 1).
    if ctx.schema_version >= 6
        && is_basic_land_selector(selector)
        && min == 1
        && max == 1
        && dest == "hand"
        && exact_keys(
            map,
            &["op", "count", "destination", "reveal", "selector", "shuffle_after", "zone"],
        )
        && map["reveal"].as_bool() == Some(true)
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::HandRevealed,
            },
        });
    }

    // Single subtyped or any land search (V5: Forest/Plains -> battlefield;
    // V6: Forest/Plains/Island/Swamp/Mountain/AnyLand -> battlefield, tapped, or hand revealed).
    if ctx.schema_version >= 5
        && min == 1
        && max == 1
        && is_single_str_array(selector.get("types").unwrap_or(&Value::Null), "land")
    {
        let land_selector = if exact_keys(selector, &["types", "subtypes_any"]) {
            match single_str_array(&selector["subtypes_any"]) {
                Some("forest") => LandSelector::Forest,
                Some("plains") => LandSelector::Plains,
                Some("island") if ctx.schema_version >= 6 => LandSelector::Island,
                Some("swamp") if ctx.schema_version >= 6 => LandSelector::Swamp,
                Some("mountain") if ctx.schema_version >= 6 => LandSelector::Mountain,
                _ => return Err(err("land search subtype selector is outside admitted land types")),
            }
        } else if ctx.schema_version >= 6 && exact_keys(selector, &["types"]) {
            LandSelector::AnyLand
        } else {
            return Err(err("land search selector is unsupported"));
        };

        let placement = if dest == "battlefield"
            && exact_keys(map, &["op", "zone", "count", "selector", "destination", "shuffle_after"])
            && (ctx.schema_version >= 6
                || matches!(land_selector, LandSelector::Forest | LandSelector::Plains))
        {
            Some(LandPlacement::Battlefield)
        } else if ctx.schema_version >= 6
            && dest == "battlefield"
            && exact_keys(
                map,
                &[
                    "op",
                    "zone",
                    "count",
                    "selector",
                    "destination",
                    "enters_tapped_override",
                    "shuffle_after",
                ],
            )
            && map["enters_tapped_override"].as_bool() == Some(true)
        {
            Some(LandPlacement::BattlefieldTapped)
        } else if ctx.schema_version >= 6
            && dest == "hand"
            && exact_keys(
                map,
                &["op", "zone", "count", "selector", "destination", "reveal", "shuffle_after"],
            )
            && map["reveal"].as_bool() == Some(true)
        {
            Some(LandPlacement::HandRevealed)
        } else {
            None
        };

        if let Some(placement) = placement {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLand {
                        search: LandSearch {
                            selector: land_selector,
                            placement,
                        },
                    },
                },
            });
        }
    }

    // 0..=2 basic lands: first tapped to battlefield, second to hand (V5+).
    if ctx.schema_version >= 5
        && is_basic_land_selector(selector)
        && min == 0
        && max == 2
        && dest == "hand"
        && map.get("reveal").and_then(Value::as_bool) == Some(true)
        && map.get("shuffle_before_placement").and_then(Value::as_bool) == Some(false)
        && as_u16(&map["schema_version"]) == Some(5)
    {
        if let Some(alloc) = map.get("allocation").and_then(Value::as_object) {
            if exact_keys(
                alloc,
                &["first_count", "first_destination", "first_tapped", "remainder_destination"],
            ) && as_u16(&alloc["first_count"]) == Some(1)
                && str_field(alloc, "first_destination") == Some("battlefield")
                && alloc["first_tapped"].as_bool() == Some(true)
                && str_field(alloc, "remainder_destination") == Some("hand")
            {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Selection {
                        selection: LibrarySelection::SearchLand {
                            search: LandSearch {
                                selector: LandSelector::Basic,
                                placement: LandPlacement::FirstTappedSecondToHand,
                            },
                        },
                    },
                });
            }
        }
    }

    Err(err("land search selector, split destination, reveal or shuffle timing is unsupported"))
}

fn lower_order_library_top(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_order_library_top_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) if ctx.schema_version >= 6 => {
            super::w9_scry_surveil_mill::lower_order_library_top(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
        Err(existing_err) => Err(existing_err),
    }
}

fn lower_order_library_top_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !is_spell_source(ctx) || !targets.is_empty() {
        return Err(err("order_library_top requires an untargeted V5+ resolving spell"));
    }
    require_exact_keys(map, &["op", "player", "count"])?;
    if str_field(map, "player") != Some("$controller")
        || as_u16(&map["count"]) != Some(3)
        || ctx.current_instruction_index != Some(0)
    {
        return Err(err("order_library_top requires exact count 3 at instruction index 0"));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::Selection {
            selection: LibrarySelection::OrderTop { count: 3 },
        },
    })
}

fn lower_fixed_library_selection(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_fixed_library_selection_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) if ctx.schema_version >= 6 => {
            super::w9_scry_surveil_mill::lower_fixed_library_selection(
                ctx,
                map,
                targets,
                derivatives,
            )
            .map_err(|_| existing_err)
        }
        Err(existing_err) => Err(existing_err),
    }
}

fn lower_fixed_library_selection_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !targets.is_empty() {
        return Err(err("fixed_library_selection requires an untargeted V5+ resolving spell"));
    }
    if ctx.schema_version >= 6 {
        let ab = require_ability(ctx)?;
        let allowed = LIBRARY_ACTION_EVENTS
            .contains(&(ab.event.as_str(), ab.active_zone.as_str()))
            || matches!(
                (ab.event.as_str(), ab.active_zone.as_str()),
                ("step.begin", "battlefield") | ("damage.dealt.self", "battlefield")
            );
        if !allowed {
            return Err(err("fixed_library_selection requires an untargeted V5+ resolving spell"));
        }
    } else if !is_spell_source(ctx) {
        return Err(err("fixed_library_selection requires an untargeted V5+ resolving spell"));
    }
    require_exact_keys(
        map,
        &[
            "op",
            "player",
            "look_count",
            "minimum",
            "maximum",
            "predicate_groups",
            "selection_policy",
            "remainder_destination",
            "remainder_order",
            "public_reveal",
            "selected_reveal",
        ],
    )?;
    let look = as_positive_u16(&map["look_count"])
        .ok_or_else(|| err("fixed_library_selection look_count must be positive u16"))?;
    let min = as_u16(&map["minimum"])
        .ok_or_else(|| err("fixed_library_selection minimum must be u16"))?;
    let max = as_positive_u16(&map["maximum"])
        .ok_or_else(|| err("fixed_library_selection maximum must be positive u16"))?;
    let rest = match str_field(map, "remainder_destination") {
        Some("library_bottom") => LibraryRestDestination::Bottom,
        Some("graveyard") if ctx.schema_version >= 6 => LibraryRestDestination::Graveyard,
        _ => return Err(err("fixed_library_selection has unsupported remainder_destination")),
    };
    if min == 0 {
        if ctx.schema_version < 6 {
            return Err(err(
                "fixed_library_selection minimum 0 requires schema version 6+",
            ));
        }
        if str_field(map, "player") != Some("$controller")
            || max > look
            || str_field(map, "selection_policy") != Some("up_to_matching")
        {
            return Err(err(
                "fixed_library_selection minimum 0 requires `$controller`, max <= look, and `up_to_matching`",
            ));
        }
        let random_remainder = match str_field(map, "remainder_order") {
            Some("chosen") => false,
            Some("random") => true,
            _ => {
                return Err(err(
                    "fixed_library_selection has unsupported remainder_order",
                ));
            }
        };
        let public_reveal = req_bool(map, "public_reveal")?;
        let selected_reveal = req_bool(map, "selected_reveal")?;
        let groups = req_array(map, "predicate_groups")?;
        if groups.len() != 1 {
            return Err(err(
                "fixed_library_selection minimum 0 requires exactly one predicate group",
            ));
        }
        let group = groups[0]
            .as_array()
            .ok_or_else(|| err("fixed_library_selection predicate group must be an array"))?;
        if group.is_empty() || group.len() > MAX_ANY_OF_BRANCHES {
            return Err(err(
                "fixed_library_selection predicate group must have 1..=MAX_ANY_OF_BRANCHES entries",
            ));
        }
        let predicate = if group.len() == 1 {
            lower_object_predicate_ext(
                &group[0],
                Some(&[Zone::Library]),
                None,
                None,
                ctx.schema_version,
                true,
                true,
                false,
            )?
        } else {
            let mut any_of = Vec::with_capacity(group.len());
            for entry in group {
                any_of.push(lower_object_predicate_ext(
                    entry,
                    Some(&[Zone::Library]),
                    None,
                    None,
                    ctx.schema_version,
                    true,
                    true,
                    false,
                )?);
            }
            let pred = ObjectPredicate {
                zones: vec![Zone::Library],
                any_of,
                ..ObjectPredicate::default()
            };
            pred.validate().map_err(|e| err(e.to_string()))?;
            pred
        };
        return Ok(Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::TopFilteredToHandAndRest {
                    look_count: look,
                    minimum: 0,
                    maximum: max,
                    predicate,
                    rest,
                    random_remainder,
                    selected_reveal,
                    public_reveal,
                },
            },
        });
    }
    if str_field(map, "player") != Some("$controller")
        || min != max
        || min > look
        || map["predicate_groups"].as_array().map(Vec::len) != Some(0)
        || str_field(map, "selection_policy") != Some("fixed_any")
        || str_field(map, "remainder_order") != Some("chosen")
        || map["public_reveal"].as_bool() != Some(false)
        || map["selected_reveal"].as_bool() != Some(false)
    {
        return Err(err("fixed_library_selection lacks exact private top-to-hand policy"));
    }
    let selection = if rest == LibraryRestDestination::Bottom
        && min == 1
        && ((ctx.schema_version >= 6 && matches!(look, 2 | 3)) || look == 2)
    {
        LibrarySelection::TopToHand { look }
    } else if ctx.schema_version >= 6 {
        LibrarySelection::TopToHandAndRest {
            look,
            take: min,
            rest,
        }
    } else {
        return Err(err("fixed_library_selection TopToHandAndRest requires schema version 6+"));
    };
    Ok(Operation::Library {
        instruction: LibraryInstruction::Selection { selection },
    })
}

fn lower_shuffle_controller_library(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_shuffle_controller_library_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) if ctx.schema_version >= 6 => {
            super::w9_scry_surveil_mill::lower_shuffle_controller_library(
                ctx,
                map,
                targets,
                derivatives,
            )
            .map_err(|_| existing_err)
        }
        Err(existing_err) => Err(existing_err),
    }
}

fn lower_shuffle_controller_library_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !is_spell_source(ctx) || !targets.is_empty() {
        return Err(err("shuffle_controller_library requires an untargeted V5+ resolving spell"));
    }
    require_exact_keys(map, &["op", "player"])?;
    if str_field(map, "player") != Some("$controller") || ctx.current_instruction_index != Some(1) {
        return Err(err("optional shuffle lost its checked top-order and draw frame"));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::Shuffle,
    })
}

fn lower_fixed_impulse_access(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_fixed_impulse_access_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) if ctx.schema_version >= 6 => {
            super::w9_scry_surveil_mill::lower_fixed_impulse_access(
                ctx,
                map,
                targets,
                derivatives,
            )
            .map_err(|_| existing_err)
        }
        Err(existing_err) => Err(existing_err),
    }
}

fn lower_fixed_impulse_access_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !targets.is_empty() {
        return Err(err("fixed_impulse_access requires an untargeted V5+ resolving spell"));
    }
    if ctx.schema_version >= 6 {
        let ab = require_ability(ctx)?;
        let allowed = LIBRARY_ACTION_EVENTS
            .contains(&(ab.event.as_str(), ab.active_zone.as_str()))
            || matches!(
                (ab.event.as_str(), ab.active_zone.as_str()),
                ("step.begin", "battlefield")
                    | ("damage.dealt.self", "battlefield")
                    | ("spell.cast", "battlefield")
                    | ("permanent.enter", "battlefield")
                    | ("creature.dies", "battlefield")
            );
        if !allowed {
            return Err(err("fixed_impulse_access requires an untargeted V5+ resolving spell"));
        }
        if str_field(map, "player") != Some("$controller") {
            return Err(err("fixed_impulse_access requires controller player"));
        }
        let count = as_u16(req_field(map, "count")?)
            .ok_or_else(|| err("fixed_impulse_access count must be u16"))?;
        if exact_keys(map, &["op", "player", "count", "duration"]) && matches!(count, 1 | 2) {
            let duration = match str_field(map, "duration") {
                Some("until_end_of_next_turn") => ImpulseDuration::UntilEndOfNextTurn,
                Some("until_end_of_turn") => ImpulseDuration::ThisTurn,
                _ => {
                    return Err(err(
                        "fixed_impulse_access requires until_end_of_turn or until_end_of_next_turn",
                    ));
                }
            };
            return Ok(Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count,
                    graveyard_free: false,
                    duration,
                },
            });
        }
        if is_spell_source(ctx)
            && exact_keys(map, &["op", "player", "count", "duration", "schema_version"])
            && count == 3
            && str_field(map, "duration") == Some("until_end_of_next_turn")
            && as_u16(&map["schema_version"]) == Some(21)
            && ctx.has_capability("zone.impulse_access.graveyard_optional_price")
        {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 3,
                    graveyard_free: true,
                    duration: ImpulseDuration::UntilEndOfNextTurn,
                },
            });
        }
        return Err(err("fixed_impulse_access has an unsupported count or version"));
    }
    if !is_spell_source(ctx) {
        return Err(err("fixed_impulse_access requires an untargeted V5+ resolving spell"));
    }
    if str_field(map, "player") != Some("$controller")
        || str_field(map, "duration") != Some("until_end_of_next_turn")
    {
        return Err(err("fixed_impulse_access requires controller until_end_of_next_turn"));
    }
    let count = as_u16(req_field(map, "count")?)
        .ok_or_else(|| err("fixed_impulse_access count must be u16"))?;
    if exact_keys(map, &["op", "player", "count", "duration"]) && count == 2 {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::ExileTopAndPermit {
                count: 2,
                graveyard_free: false,
                duration: ImpulseDuration::UntilEndOfNextTurn,
            },
        });
    }
    if exact_keys(map, &["op", "player", "count", "duration", "schema_version"])
        && count == 3
        && as_u16(&map["schema_version"]) == Some(21)
        && ctx.has_capability("zone.impulse_access.graveyard_optional_price")
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::ExileTopAndPermit {
                count: 3,
                graveyard_free: true,
                duration: ImpulseDuration::UntilEndOfNextTurn,
            },
        });
    }
    Err(err("fixed_impulse_access has an unsupported count or version"))
}

fn lower_reveal_land_or_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6
        || !is_event_zone(ctx, "permanent.enter.self", "battlefield")
        || !targets.is_empty()
    {
        return Err(err("reveal_controller_library_top_for_placement requires V6 self-entry trigger"));
    }
    require_exact_keys(
        map,
        &["op", "schema_version", "player", "required_type", "entry_optional", "fallback"],
    )?;
    if as_u16(&map["schema_version"]) != Some(2)
        || str_field(map, "player") != Some("$controller")
        || str_field(map, "required_type") != Some("land")
        || map["entry_optional"].as_bool() != Some(false)
        || str_field(map, "fallback") != Some("hand")
    {
        return Err(err("reveal_controller_library_top_for_placement has malformed fields"));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::RevealLandOrHand,
    })
}

fn lower_choose_cards_apnap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_choose_cards_apnap_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w7_inst_modal_choice::lower_choose_cards_apnap_w7(ctx, map, targets, derivatives)
                .or_else(|_| {
                    super::w7_inst_draw_hand::lower_choose_cards_apnap_target_info(
                        ctx,
                        map,
                        targets,
                        derivatives,
                    )
                })
                .map_err(|_| existing_err)
        }
    }
}

fn lower_choose_cards_apnap_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    // Ezuri's Predation: created_token_fights payload is encoded on choose_cards_apnap.
    if map.contains_key("created_token_fights") {
        return lower_created_token_fights(ctx, map, targets, derivatives);
    }
    if ctx.schema_version < 5 {
        return Err(err("choose_cards_apnap requires schema version 5+"));
    }

    // Still-unsupported sub-shapes fail closed with exact missing variant names.
    match (str_field(map, "zone"), str_field(map, "then")) {
        (Some("library"), Some("hand" | "battlefield" | "top" | "tutor")) => {
            return fail_missing_variant(
                "choose_cards_apnap tutor",
                "LibrarySelection::TutorPredicate",
            );
        }
        (Some("hand"), Some("reveal" | "inspect" | "view")) => {
            return fail_missing_variant(
                "choose_cards_apnap hand inspection",
                "Operation::InspectHand",
            );
        }
        _ => {}
    }

    // V6 discard-all shorthand for controller's hand.
    if ctx.schema_version >= 6
        && str_field(map, "zone") == Some("hand")
        && str_field(map, "then") == Some("discard_all")
    {
        if !targets.is_empty() {
            return Err(err("choose_cards_apnap discard_all requires no targets"));
        }
        let is_controller = match map.get("players") {
            Some(Value::String(s)) => s == "$controller",
            Some(Value::Array(arr)) => arr.len() == 1 && arr[0].as_str() == Some("$controller"),
            _ => false,
        };
        if !is_controller {
            return Err(err("choose_cards_apnap discard_all requires `$controller`"));
        }
        return Ok(Operation::SelectFromHand {
            instruction: HandSelection::DiscardAll,
        });
    }

    // Preserve the V5 closed private one-player controller hand discard fast path.
    // On schema v6+, this closed target-independent controller discard may also
    // follow a targeted instruction in the same ability (e.g. Statute of Denial).
    if (targets.is_empty() || ctx.schema_version >= 6)
        && exact_keys(
            map,
            &["actor", "count", "hidden", "op", "players", "predicate", "prompt", "then", "zone"],
        )
        && str_field(map, "actor") == Some("$controller")
        && str_field(map, "zone") == Some("hand")
        && map["hidden"].as_bool() == Some(true)
        && str_field(map, "then") == Some("discard")
        && map["prompt"].is_string()
        && map["players"]
            .as_array()
            .is_some_and(|p| p.len() == 1 && p[0].as_str() == Some("$controller"))
    {
        let count = as_u16(&map["count"]).ok_or_else(|| err("discard count must be u16"))?;
        let predicate = lower_object_predicate_ext(
            &map["predicate"],
            None,
            None,
            None,
            ctx.schema_version,
            false,
            false,
            false,
        )?;
        let hand_only = ObjectPredicate {
            zones: vec![Zone::Hand],
            ..ObjectPredicate::default()
        };
        if predicate == hand_only && matches!(count, 1 | 2) {
            return Ok(Operation::SelectFromHand {
                instruction: HandSelection::Discard { count },
            });
        }
    }

    // General V6 lowering to Operation::ChooseCardsApnap.
    if ctx.schema_version < 6 {
        return Err(err("general choose_cards_apnap requires schema version 6+"));
    }
    const ALLOWED_KEYS: &[&str] = &[
        "op",
        "actor",
        "players",
        "zone",
        "predicate",
        "count",
        "then",
        "hidden",
        "prompt",
        "target",
    ];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "choose_cards_apnap has unsupported field `{key}`"
            )));
        }
    }
    if let Some(actor) = map.get("actor") {
        if actor.as_str() != Some("$controller") {
            return Err(err("choose_cards_apnap requires `$controller` actor"));
        }
    }
    if let Some(prompt) = map.get("prompt") {
        if prompt.as_str().is_none_or(|s| s.trim().is_empty()) {
            return Err(err("choose_cards_apnap `prompt` must be a non-empty string"));
        }
    }
    let zone = match str_field(map, "zone") {
        Some("hand") => ApnapZone::Hand,
        Some("battlefield") => ApnapZone::Battlefield,
        Some("graveyard") => ApnapZone::Graveyard,
        Some("exile") => ApnapZone::Exile,
        other => {
            return Err(err(format!(
                "choose_cards_apnap has unsupported zone {other:?}"
            )));
        }
    };
    let action = match str_field(map, "then") {
        Some("discard") => ApnapAction::Discard,
        Some("sacrifice") => ApnapAction::Sacrifice,
        Some("exile") => ApnapAction::Exile,
        Some("return_to_hand" | "return_owner_hand") => ApnapAction::ReturnToHand,
        other => {
            return Err(err(format!(
                "choose_cards_apnap has unsupported action {other:?}"
            )));
        }
    };
    let players = match req_field(map, "players")? {
        Value::String(s) if s == "all" => RecipientRef::AllPlayers,
        Value::String(s) if s == "opponents" => RecipientRef::Opponents,
        Value::String(s) if s == "$controller" => RecipientRef::Controller,
        Value::Array(arr) if arr.len() == 1 => match arr[0].as_str() {
            Some("all") => RecipientRef::AllPlayers,
            Some("opponents") => RecipientRef::Opponents,
            Some("$controller") => RecipientRef::Controller,
            Some("$target.0") => {
                if targets.len() != 1 {
                    return Err(err("targeted choose_cards_apnap requires exactly one target"));
                }
                if let Some(t) = map.get("target") {
                    if t.as_str() != Some("$target.0") {
                        return Err(err("choose_cards_apnap `target` must match `$target.0`"));
                    }
                }
                RecipientRef::AnnouncedTarget { slot: 0 }
            }
            _ => return Err(err("choose_cards_apnap has unsupported player entry")),
        },
        _ => return Err(err("choose_cards_apnap has unsupported `players` selector")),
    };
    if players != (RecipientRef::AnnouncedTarget { slot: 0 }) && !targets.is_empty() {
        return Err(err("untargeted choose_cards_apnap does not accept targets"));
    }
    let count = as_positive_u16(req_field(map, "count")?)
        .ok_or_else(|| err("choose_cards_apnap `count` must be a positive u16"))?;
    let hidden = match map.get("hidden") {
        None => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("choose_cards_apnap `hidden` must be a boolean"))?,
    };
    let predicate = lower_object_predicate_ext(
        req_field(map, "predicate")?,
        Some(&[zone.as_zone()]),
        None,
        None,
        ctx.schema_version,
        true,
        true,
        true,
    )?;
    let selection = ApnapSelection {
        players,
        zone,
        predicate,
        count,
        minimum: None,
        hidden,
        action,
    };
    selection
        .validate()
        .map_err(|_| err("choose_cards_apnap failed ApnapSelection::validate"))?;
    Ok(Operation::ChooseCardsApnap { selection })
}

fn lower_discard_all(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !targets.is_empty() {
        return Err(err("discard_all requires V6 and no targets"));
    }
    require_event_zone_in(ctx, LIBRARY_SPLIT_EVENTS)?;
    require_exact_keys(map, &["op", "player"])?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err("discard_all requires `$controller`"));
    }
    Ok(Operation::SelectFromHand {
        instruction: HandSelection::DiscardAll,
    })
}

fn lower_put_card_from_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_put_card_from_hand_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) if !targets.is_empty() => {
            super::w7_inst_draw_hand::lower_put_card_from_hand_targeted(
                ctx,
                map,
                targets,
                derivatives,
            )
            .map_err(|_| existing_err)
        }
        Err(existing_err) => Err(existing_err),
    }
}

fn lower_put_card_from_hand_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !targets.is_empty() {
        return Err(err("put_card_from_hand requires V5+ and no targets"));
    }
    let allowed = if ctx.schema_version >= 6 {
        &[
            ("resolve", "stack"),
            ("permanent.enter.self", "battlefield"),
            ("activate", "battlefield"),
        ][..]
    } else {
        &[("resolve", "stack")][..]
    };
    require_event_zone_in(ctx, allowed)?;
    if ctx.schema_version >= 6 && str_field(map, "destination") == Some("library_top") {
        require_exact_keys(map, &["op", "player", "destination", "count"])?;
        if str_field(map, "player") != Some("$controller") {
            return Err(err("put_card_from_hand library_top requires `$controller`"));
        }
        let count = as_positive_u16(&map["count"])
            .ok_or_else(|| err("put_card_from_hand library_top count must be positive u16"))?;
        return Ok(Operation::SelectFromHand {
            instruction: HandSelection::PutCardToLibraryTop { count },
        });
    }
    require_exact_keys(map, &["op", "player", "query", "tapped"])?;
    let tapped = req_bool(map, "tapped")?;
    if tapped && ctx.schema_version < 6 {
        return Err(err("put_card_from_hand with `tapped: true` requires schema version 6+"));
    }
    let predicate = lower_object_predicate_ext(
        &map["query"],
        None,
        None,
        None,
        ctx.schema_version,
        false,
        false,
        false,
    )?;
    let hand_land = ObjectPredicate {
        zones: vec![Zone::Hand],
        types_all: vec![CardType::Land],
        ..ObjectPredicate::default()
    };
    if str_field(map, "player") != Some("$controller") || predicate != hand_land {
        return Err(err("put_card_from_hand requires controller's hand land query"));
    }
    Ok(Operation::SelectFromHand {
        instruction: if tapped {
            HandSelection::PutLandTapped
        } else {
            HandSelection::PutLand
        },
    })
}

// ============================================================================
// Public zone sets / control flow / attachments / stack / turns / resources
// ============================================================================

fn lower_move_public_zone_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_move_public_zone_set_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => super::w9_bounce_exile_destroy::lower_move_public_zone_set(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

fn lower_move_public_zone_set_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !targets.is_empty() {
        return Err(err("move_public_zone_set requires V6 and no targets"));
    }
    require_exact_keys(map, &["op", "set", "source"])?;
    if str_field(map, "source") != Some("$source") {
        return Err(err("move_public_zone_set requires `$source` binding"));
    }
    let set = map["set"]
        .as_object()
        .ok_or_else(|| err("move_public_zone_set `set` must be an object"))?;
    require_exact_keys(
        set,
        &[
            "exclude_source",
            "schema_version",
            "target_seat",
            "origin",
            "destination",
            "relation_axis",
            "seat_relation",
            "query",
        ],
    )?;
    if as_u16(&set["schema_version"]) != Some(1)
        || set["exclude_source"].as_bool() != Some(false)
        || !set["target_seat"].is_null()
    {
        return Err(err("move_public_zone_set has unsupported envelope fields"));
    }
    let predicate = lower_object_predicate_ext(
        &set["query"],
        None,
        None,
        None,
        ctx.schema_version,
        false,
        false,
        false,
    )?;
    let origin = req_str(set, "origin")?;
    let dest = req_str(set, "destination")?;
    let axis = req_str(set, "relation_axis")?;
    let relation = req_str(set, "seat_relation")?;

    // Evacuation: battlefield creatures -> hand.
    if is_spell_source(ctx)
        && origin == "battlefield"
        && dest == "hand"
        && axis == "controller"
        && relation == "any"
        && predicate
            == (ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            })
    {
        return Ok(Operation::MovePublicZoneSet {
            selection: PublicZoneSelection::BattlefieldCreaturesToHand,
        });
    }

    // Soul-Guide Lantern: opponents' graveyards -> exile.
    if is_event_zone(ctx, "activate", "battlefield")
        && origin == "graveyard"
        && dest == "exile"
        && axis == "owner"
        && relation == "opponents"
        && predicate
            == (ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            })
    {
        return Ok(Operation::MovePublicZoneSet {
            selection: PublicZoneSelection::OpponentsGraveyardsToExile,
        });
    }

    Err(err("move_public_zone_set uses an unrepresented zone, predicate or relation"))
}

fn lower_offer_optional_effect(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("offer_optional_effect requires schema version 3+"));
    }
    require_exact_keys(map, &["op", "player", "effects"])?;
    let children = req_array(map, "effects")?;
    if children.is_empty() {
        return Err(err("offer_optional_effect requires at least one child effect"));
    }

    // Affected target-controller optional basic-land search (V6, e.g. Path to Exile).
    if let Some(player_obj) = map["player"].as_object() {
        if ctx.schema_version < 6
            || !is_spell_source(ctx)
            || targets.len() != 1
            || !is_target_info_ref(player_obj, "target_controller_information")
            || !ctx.has_capability("resolution.target_controller_information")
            || children.len() != 1
        {
            return Err(err("target-controller optional effect lacks exact departed controller"));
        }
        let ability = require_ability(ctx)?;
        let idx = ctx
            .current_instruction_index
            .ok_or_else(|| err("target-controller optional search requires instruction index"))?;
        if idx == 0 || !ability.effects.get(idx - 1).is_some_and(is_exile_permanent_target0) {
            return Err(err(
                "target-controller optional search requires preceding exile_permanent on `$target.0`",
            ));
        }
        let search = children[0]
            .as_object()
            .ok_or_else(|| err("affected search child must be an object"))?;
        let sp = search
            .get("searching_player")
            .and_then(Value::as_object)
            .ok_or_else(|| err("affected search requires searching_player"))?;
        let count_ok = search
            .get("count")
            .and_then(Value::as_object)
            .is_some_and(|c| as_u16(&c["minimum"]) == Some(1) && as_u16(&c["maximum"]) == Some(1));
        let selector_ok = search
            .get("selector")
            .and_then(Value::as_object)
            .is_some_and(is_basic_land_selector);
        if str_field(search, "op") != Some("search")
            || !is_target_info_ref(sp, "target_controller_information")
            || str_field(search, "zone") != Some("library")
            || !count_ok
            || !selector_ok
            || search.get("shuffle_after").and_then(Value::as_bool) != Some(true)
            || str_field(search, "destination") != Some("battlefield")
            || search.get("enters_tapped_override").and_then(Value::as_bool) != Some(true)
        {
            return Err(err("affected optional search shape is not supported"));
        }
        return Ok(Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::TargetController { slot: 0 },
                body: vec![Operation::Library {
                    instruction: LibraryInstruction::SearchTargetControllerBasic { slot: 0 },
                }],
            },
        });
    }

    if str_field(map, "player") != Some("$controller") {
        return Err(err("optional instruction requires `$controller` actor"));
    }
    let body = lower_child_ops(ctx, InstructionBranch::Optional, children, targets, derivatives, 1)?;
    Ok(Operation::OptionalControlled {
        optional: OptionalControlled {
            actor: RecipientRef::Controller,
            body,
        },
    })
}

fn lower_offer_draw(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5
        || !is_event_zone(ctx, "creature.dies.self", "battlefield")
        || !targets.is_empty()
    {
        return Err(err("offer_draw requires an untargeted V5+ self-death trigger"));
    }
    require_exact_keys(map, &["op", "drawer", "player", "count", "private"])?;
    if str_field(map, "drawer") != Some("$controller")
        || str_field(map, "player") != Some("$controller")
        || as_u16(&map["count"]) != Some(1)
        || map["private"].as_bool() != Some(true)
    {
        return Err(err("offer_draw requires private controller draw 1"));
    }
    Ok(Operation::OptionalControlled {
        optional: OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![Operation::Draw { amount: 1 }],
        },
    })
}

fn lower_child_ops(
    ctx: &LoweringContext<'_>,
    branch: InstructionBranch,
    items: &[Value],
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    depth: usize,
) -> LoweringResult<Vec<Operation>> {
    if depth > MAX_CHILD_DEPTH {
        return Err(err(format!(
            "nested instruction body exceeds MAX_CHILD_DEPTH ({MAX_CHILD_DEPTH})"
        )));
    }
    if items.is_empty() {
        return Err(err("nested instruction body must contain at least one instruction"));
    }
    let mut body = Vec::with_capacity(items.len());
    for (index, item) in items.iter().enumerate() {
        if index > 0
            && super::linked_exile::is_paired_source_departure_return(&items[index - 1], item)
        {
            continue;
        }
        let map = item
            .as_object()
            .ok_or_else(|| err("effect instruction must be a JSON object"))?;
        let op = map
            .get("op")
            .and_then(Value::as_str)
            .ok_or_else(|| err("effect instruction lacks a string `op` field"))?;
        let child_ctx = ctx.with_instruction_child(branch, body.len());
        let lowered = match op {
            "sequence" => {
                lower_sequence_with_depth(&child_ctx, map, targets, derivatives, depth + 1)?
            }
            _ => lower_instruction_with_derivatives(&child_ctx, item, targets, derivatives)?,
        };
        body.push(lowered);
    }
    Ok(body)
}

fn lower_sequence_with_depth(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    depth: usize,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("sequence requires schema version 4+"));
    }
    let items = if let Some(arr) = map.get("body") {
        require_exact_keys(map, &["op", "body"])?;
        arr.as_array()
            .ok_or_else(|| err("sequence `body` must be an array"))?
    } else if let Some(arr) = map.get("effects") {
        require_exact_keys(map, &["op", "effects"])?;
        arr.as_array()
            .ok_or_else(|| err("sequence `effects` must be an array"))?
    } else {
        return Err(err("sequence requires `body` or `effects` array"));
    };
    let body = lower_child_ops(ctx, InstructionBranch::Sequence, items, targets, derivatives, depth)?;
    Ok(Operation::Sequence { body })
}

fn lower_sequence(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    lower_sequence_with_depth(ctx, map, targets, derivatives, 1)
}

fn lower_conditional(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_conditional_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w7_inst_draw_hand::lower_kicked_conditional_general(
                ctx,
                map,
                targets,
                derivatives,
            )
            .or_else(|_| {
                super::w7_inst_removal_sac::lower_kicked_branch_general(
                    ctx,
                    map,
                    targets,
                    derivatives,
                )
            })
            .map_err(|_| existing_err)
        }
    }
}

fn lower_conditional_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("conditional branch requires schema version 4+"));
    }
    let cond_kind = map
        .get("condition")
        .and_then(Value::as_object)
        .and_then(|c| str_field(c, "kind"));
    if cond_kind != Some("kicked_cast") && ctx.schema_version >= 6 {
        require_resolving_source(ctx, true, true)?;
        const ALLOWED_KEYS: &[&str] = &[
            "op",
            "schema_version",
            "player",
            "condition",
            "effects",
            "otherwise_effects",
            "mechanic_ids",
            "prefix_mechanic_ids",
            "otherwise_mechanic_ids",
            "resolution_ordinal",
            "target_binding",
            "source_binding",
        ];
        for key in map.keys() {
            if !ALLOWED_KEYS.contains(&key.as_str()) {
                return Err(err(format!(
                    "apply_if_public_condition has unsupported field `{key}`"
                )));
            }
        }
        if let Some(val) = map.get("resolution_ordinal") {
            if !val.is_null() {
                return Err(err(
                    "apply_if_public_condition `resolution_ordinal` must be null",
                ));
            }
        }
        if let Some(target_binding) = map.get("target_binding") {
            if map.get("schema_version").and_then(as_u16) != Some(8) {
                return Err(err(
                    "apply_if_public_condition `target_binding` requires `schema_version: 8`",
                ));
            }
            let ability = require_ability(ctx)?;
            let Some(expected) = ability.target_schema.as_ref() else {
                return Err(err(
                    "apply_if_public_condition `target_binding` requires a targeted ability",
                ));
            };
            if targets.is_empty() || target_binding != expected {
                return Err(err(
                    "apply_if_public_condition `target_binding` must match the ability target schema",
                ));
            }
        }
        if let Some(source_binding) = map.get("source_binding") {
            if map.get("schema_version").and_then(as_u16) != Some(9) {
                return Err(err(
                    "apply_if_public_condition `source_binding` requires `schema_version: 9`",
                ));
            }
            if source_binding.as_str() != Some("$source") {
                return Err(err(
                    "apply_if_public_condition `source_binding` must be `\"$source\"`",
                ));
            }
        }
        if str_field(map, "player") != Some("$controller") {
            return Err(err("apply_if_public_condition requires `player: \"$controller\"`"));
        }
        let cond_val = req_field(map, "condition")?;
        let condition = lower_public_condition(cond_val, ctx.schema_version)?;
        let then_items = req_array(map, "effects")?;
        let then_body = if then_items.is_empty() {
            Vec::new()
        } else {
            lower_child_ops(ctx, InstructionBranch::Then, then_items, targets, derivatives, 1)?
        };
        let else_body = match map.get("otherwise_effects") {
            None => Vec::new(),
            Some(val) => {
                let items = val
                    .as_array()
                    .ok_or_else(|| err("apply_if_public_condition `otherwise_effects` must be an array"))?;
                if items.is_empty() {
                    Vec::new()
                } else {
                    lower_child_ops(ctx, InstructionBranch::Else, items, targets, derivatives, 1)?
                }
            }
        };
        if (then_body.is_empty() && else_body.is_empty())
            || then_body
                .iter()
                .chain(else_body.iter())
                .any(|child| matches!(child, Operation::Conditional { .. }))
        {
            return Err(err(
                "public condition requires at least one non-empty branch and no nested conditional",
            ));
        }
        return Ok(Operation::Conditional {
            condition: EffectCondition::PublicCondition(condition),
            then_body,
            else_body,
        });
    }
    if cond_kind == Some("kicked_cast")
        && ctx.schema_version >= 6
        && matches!(as_u16(&map["schema_version"]), Some(4 | 5))
    {
        if !is_spell_source(ctx) {
            return Err(err("conditional branch requires a V4+ resolving spell"));
        }
        const KICKED_V6_KEYS: &[&str] = &[
            "op",
            "schema_version",
            "player",
            "cast_fact",
            "condition",
            "effects",
            "otherwise_effects",
            "mechanic_ids",
            "prefix_mechanic_ids",
            "otherwise_mechanic_ids",
        ];
        for key in map.keys() {
            if !KICKED_V6_KEYS.contains(&key.as_str()) {
                return Err(err(format!(
                    "apply_if_public_condition has unsupported field `{key}`"
                )));
            }
        }
        if str_field(map, "player") != Some("$controller")
            || str_field(map, "cast_fact") != Some("$context.kicked")
        {
            return Err(err("conditional branch has invalid kicked-cast envelope"));
        }
        let cond = map["condition"]
            .as_object()
            .ok_or_else(|| err("conditional `condition` must be an object"))?;
        if str_field(cond, "kind") != Some("kicked_cast")
            || as_u16(&cond["schema_version"]) != Some(1)
        {
            return Err(err("only kicked_cast condition v1 is supported"));
        }
        let ability = require_ability(ctx)?;
        let has_kicker = super::costs::lower_spell_cost(ctx, ability)?
            .is_some_and(|cost| cost.kicker.is_some());
        if !has_kicker {
            return Err(err("conditional branch references an undeclared kicker payment"));
        }
        let then_items = req_array(map, "effects")?;
        let then_body = if then_items.is_empty() {
            Vec::new()
        } else {
            lower_child_ops(ctx, InstructionBranch::Then, then_items, targets, derivatives, 1)?
        };
        let else_body = match map.get("otherwise_effects") {
            None => Vec::new(),
            Some(val) => {
                let items = val.as_array().ok_or_else(|| {
                    err("apply_if_public_condition `otherwise_effects` must be an array")
                })?;
                if items.is_empty() {
                    Vec::new()
                } else {
                    lower_child_ops(ctx, InstructionBranch::Else, items, targets, derivatives, 1)?
                }
            }
        };
        if then_body.is_empty()
            || then_body
                .iter()
                .chain(else_body.iter())
                .any(|child| matches!(child, Operation::Conditional { .. }))
        {
            return Err(err(
                "kicked conditional branch requires a non-empty then branch and no nested conditional",
            ));
        }
        return Ok(Operation::Conditional {
            condition: EffectCondition::PaidKicker,
            then_body,
            else_body,
        });
    }
    if !is_spell_source(ctx) {
        return Err(err("conditional branch requires a V4+ resolving spell"));
    }
    if let Some(kind) = cond_kind {
        if kind != "kicked_cast" {
            return fail_missing_variant(
                format!("apply_if_public_condition ({kind})"),
                "EffectCondition variant beyond PaidKicker / PriorZoneCardType",
            );
        }
    }
    if targets.len() != 1 {
        return Err(err("kicked conditional branch requires one spell target"));
    }
    require_exact_keys(
        map,
        &[
            "op",
            "schema_version",
            "player",
            "cast_fact",
            "condition",
            "effects",
            "mechanic_ids",
            "prefix_mechanic_ids",
        ],
    )?;
    if as_u16(&map["schema_version"]) != Some(2)
        || str_field(map, "player") != Some("$controller")
        || str_field(map, "cast_fact") != Some("$context.kicked")
    {
        return Err(err("conditional branch has invalid kicked-cast envelope"));
    }
    let cond = map["condition"]
        .as_object()
        .ok_or_else(|| err("conditional `condition` must be an object"))?;
    if str_field(cond, "kind") != Some("kicked_cast") || as_u16(&cond["schema_version"]) != Some(1) {
        return Err(err("only kicked_cast condition v1 is supported"));
    }
    let idx = ctx
        .current_instruction_index
        .ok_or_else(|| err("conditional branch requires an instruction index"))?;
    let ability = require_ability(ctx)?;
    let has_kicker = super::costs::lower_spell_cost(ctx, ability)?
        .is_some_and(|cost| cost.kicker.is_some());
    if !has_kicker {
        return Err(err("conditional branch references an undeclared kicker payment"));
    }
    if idx == 0 || idx >= ability.effects.len() {
        return Err(err("kicked branch requires a preceding return-to-hand instruction"));
    }
    let prev = ability.effects[idx - 1]
        .as_object()
        .ok_or_else(|| err("preceding instruction must be an object"))?;
    if str_field(prev, "op") != Some("bounce") || str_field(prev, "card") != Some("$target.0") {
        return Err(err("kicked branch must follow bounce on `$target.0`"));
    }
    let children = req_array(map, "effects")?;
    if children.len() != 1 {
        return Err(err("kicked branch requires exactly one child instruction"));
    }
    let child_ctx = ctx.with_instruction_child(InstructionBranch::Then, 0);
    let child = lower_instruction_with_derivatives(&child_ctx, &children[0], &[], derivatives)?;
    Ok(Operation::Conditional {
        condition: EffectCondition::PaidKicker,
        then_body: vec![child],
        else_body: Vec::new(),
    })
}

fn lower_soulbond_choice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !targets.is_empty() || !ctx.has_capability("pairing.soulbond") {
        return Err(err("soulbond choice lacks V6, untargeted scope, or pairing.soulbond"));
    }
    let ab = require_ability(ctx)?;
    if ab.active_zone != "battlefield"
        || !matches!(ab.event.as_str(), "permanent.enter.self" | "permanent.enter")
    {
        return Err(err("soulbond choice requires a battlefield entry trigger"));
    }
    let other = ab.event == "permanent.enter";
    let expected_mode = if other { "other_entry" } else { "source_entry" };
    require_exact_keys(
        map,
        &[
            "op",
            "player",
            "source_ref",
            "source_identity",
            "mode",
            "entered_ref",
            "entered_identity",
        ],
    )?;
    if str_field(map, "player") != Some("$controller")
        || str_field(map, "source_ref") != Some("$source")
        || str_field(map, "source_identity") != Some("$context.source_logical_object_id")
        || str_field(map, "mode") != Some(expected_mode)
    {
        return Err(err("soulbond choice fields do not match its entry trigger"));
    }
    if other {
        if str_field(map, "entered_ref") != Some("$context.card")
            || str_field(map, "entered_identity") != Some("$context.card_object_identity")
        {
            return Err(err("soulbond other_entry lacks context card bindings"));
        }
    } else if !map["entered_ref"].is_null() || !map["entered_identity"].is_null() {
        return Err(err("soulbond source_entry requires null entered bindings"));
    }
    Ok(Operation::SoulbondChoice)
}

fn lower_controlled_attachment_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6
        || targets.len() != 1
        || !ctx.has_capability("attachment.action.controlled_set_to_target")
    {
        return Err(err("controlled_attachment_set lacks V6, target, or capability"));
    }
    require_exact_keys(map, &["op", "schema_version", "target"])?;
    if as_u16(&map["schema_version"]) != Some(1) || str_field(map, "target") != Some("$target.0") {
        return Err(err("controlled_attachment_set requires version 1 and `$target.0`"));
    }
    Ok(Operation::ControlledAttachmentSet { target: 0 })
}

fn lower_attach_source(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("targeted_equipment_version") {
        return Err(err(
            "targeted entry attachment requires a dedicated Operation variant",
        ));
    }
    require_exact_keys(map, &["op", "source", "target", "attachment_kind"])?;
    if targets.len() != 1
        || str_field(map, "source") != Some("$source.zone_object")
        || str_field(map, "target") != Some("$target.0")
        || str_field(map, "attachment_kind") != Some("equipment")
        || !ctx.has_capability("attachment.action.fixed_source")
    {
        return Err(err("attach requires fixed `$source.zone_object` equipment and `$target.0`"));
    }
    Ok(Operation::AttachSource { target: 0 })
}

fn lower_unattach(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !targets.is_empty() {
        return Err(err("unattach requires V6 and no targets"));
    }
    let ab = require_ability(ctx)?;
    if ab.active_zone != "battlefield" || ab.event == "resolve" {
        return Err(err("unattach requires a battlefield non-resolve ability"));
    }
    require_exact_keys(map, &["op", "source"])?;
    if str_field(map, "source") != Some("$source.zone_object") {
        return Err(err("unattach requires `$source.zone_object`"));
    }
    Ok(Operation::UnattachSource)
}

fn lower_counter_stack_target(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let destination = if let Some(raw_dest) = map.get("counter_destination") {
        if ctx.schema_version < 6 {
            return Err(err("counter_destination requires schema version 6+"));
        }
        require_exact_keys(map, &["op", "stack", "counter_destination"])?;
        match raw_dest.as_str() {
            Some("graveyard") => {
                crate::game::artifacts::instruction::CounterTargetDestination::Graveyard
            }
            Some("exile") => crate::game::artifacts::instruction::CounterTargetDestination::Exile,
            Some("owner_hand") => {
                crate::game::artifacts::instruction::CounterTargetDestination::OwnerHand
            }
            Some("library_top") => {
                crate::game::artifacts::instruction::CounterTargetDestination::OwnerLibraryTop
            }
            Some("library_bottom") => {
                crate::game::artifacts::instruction::CounterTargetDestination::OwnerLibraryBottom
            }
            other => {
                return Err(err(format!(
                    "unsupported counter_destination `{}`",
                    other.unwrap_or("<non-string>")
                )));
            }
        }
    } else {
        require_exact_keys(map, &["op", "stack"])?;
        crate::game::artifacts::instruction::CounterTargetDestination::Graveyard
    };
    if !is_spell_source(ctx)
        || str_field(map, "stack") != Some("$target.0")
        || !matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, .. }])
    {
        return Err(err("counter_stack_target requires a resolving spell and non-self stack target"));
    }
    Ok(Operation::CounterStackTarget {
        target: 0,
        destination,
    })
}

fn lower_counter_unless_pay(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || !matches!(targets, [TargetRequirement::StackSpell { .. }])
    {
        return Err(err("counter_unless_pay requires a V6 resolving spell targeting a spell"));
    }
    require_exact_keys(map, &["op", "cost", "player", "schema_version", "stack"])?;
    if as_u16(&map["schema_version"]) != Some(2)
        || str_field(map, "player") != Some("$target.current_controller.0")
        || str_field(map, "stack") != Some("$target.0")
    {
        return Err(err("counter_unless_pay must quote targeted spell's controller"));
    }
    let cost_map = map["cost"]
        .as_object()
        .ok_or_else(|| err("counter_unless_pay cost must be an object"))?;
    let price = parse_mana_cost_map(cost_map)?;
    if price.generic == 0 || price.colored != [0; 6] {
        return Err(err("counter_unless_pay requires a positive generic mana price"));
    }
    Ok(Operation::CounterUnlessPaid { target: 0, price })
}

fn lower_echo(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5
        || !is_event_zone(ctx, "step.begin", "battlefield")
        || !targets.is_empty()
        || !ctx.has_capability("trigger.keyword.echo.fixed_mana")
    {
        return Err(err("echo_upkeep requires an untargeted controller upkeep trigger"));
    }
    require_exact_keys(map, &["op", "source", "player", "cost"])?;
    if str_field(map, "source") != Some("$source")
        || str_field(map, "player") != Some("$controller")
    {
        return Err(err("echo_upkeep requires `$source` and `$controller`"));
    }
    let cost_map = map["cost"]
        .as_object()
        .ok_or_else(|| err("echo cost must be an object"))?;
    let price = parse_mana_cost_map(cost_map)?;
    if price.generic == 0 && price.colored == [0; 6] {
        return Err(err("echo price must be non-zero"));
    }
    Ok(Operation::Echo { price })
}

fn lower_extra_turn(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_extra_turn_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::w9_misc_tail::lower_extra_turn_tail(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_extra_turn_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5
        || !is_spell_source(ctx)
        || targets != [TargetRequirement::Player]
        || ctx.current_instruction_index != Some(0)
        || !ctx.has_capability("turn.extra.fixed_after_current")
    {
        return Err(err("extra_turn requires sole announced player target on resolving spell"));
    }
    require_exact_keys(map, &["op", "player", "source"])?;
    if str_field(map, "player") != Some("$target.0") || str_field(map, "source") != Some("$source") {
        return Err(err("extra_turn requires `$target.0` and `$source`"));
    }
    Ok(Operation::ExtraTurn {
        recipient: RecipientRef::AnnouncedTarget { slot: 0 },
    })
}

fn lower_skip_next_turn(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_skip_next_turn_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => super::w7_inst_control_attach::lower_schedule_turn_skip(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

fn lower_skip_next_turn_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5
        || !is_spell_source(ctx)
        || !targets.is_empty()
        || ctx.current_instruction_index != Some(1)
        || !ctx.has_capability("turn.boundary.scheduled_skip")
    {
        return Err(err("schedule_turn_skip lacks its exact ordered controller body"));
    }
    require_exact_keys(map, &["op", "player", "spec"])?;
    let spec = map["spec"]
        .as_object()
        .ok_or_else(|| err("schedule_turn_skip spec must be an object"))?;
    require_exact_keys(spec, &["boundary", "count", "scope"])?;
    if str_field(map, "player") != Some("$controller")
        || str_field(spec, "boundary") != Some("turn")
        || as_u16(&spec["count"]) != Some(1)
        || str_field(spec, "scope") != Some("next")
    {
        return Err(err("schedule_turn_skip requires exact controller next-turn count 1"));
    }
    Ok(Operation::SkipNextTurn {
        recipient: RecipientRef::Controller,
    })
}

fn lower_grant_cast_permission(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_grant_cast_permission_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => super::w7_inst_control_attach::lower_additional_land_play(
            ctx,
            map,
            targets,
            derivatives,
        )
        .or_else(|_| {
            super::w7_inst_flow_special::lower_grant_cast_permission_extended(
                ctx,
                map,
                targets,
                derivatives,
            )
        })
        .map_err(|_| existing_err),
    }
}

fn lower_grant_cast_permission_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version >= 6 && map.contains_key("additional_land_plays") {
        require_exact_keys(map, &["op", "additional_land_plays", "player", "schema_version"])?;
        if !is_spell_source(ctx)
            || !targets.is_empty()
            || as_u16(&map["additional_land_plays"]) != Some(1)
            || str_field(map, "player") != Some("$controller")
            || as_u16(&map["schema_version"]) != Some(1)
            || !ctx.has_capability("land.play.additional.turn_duration")
        {
            return Err(err("additional_land_play lacks exact controller and turn-duration authority"));
        }
        return Ok(Operation::AdditionalLandPlay);
    }
    Err(err("unsupported grant_cast_permission instruction shape"))
}

fn lower_add_one_mana(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !targets.is_empty() {
        return Err(err("add_one_mana requires schema version 6+ and no targets"));
    }
    require_exact_keys(map, &["op"])?;
    Ok(Operation::AddOneMana)
}

// ============================================================================
// Explicitly fail-closed handlers (validated envelope + exact missing variant)
// ============================================================================

fn fail_missing_variant(opcode: impl std::fmt::Display, variant: &str) -> LoweringResult<Operation> {
    Err(err(format!(
        "`{opcode}` requires missing native artifact variant `{variant}`"
    )))
}

fn lower_reanimate_targets(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_reanimate_targets_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => super::w7_inst_graveyard_mill::lower_reanimate_targets_w7(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

fn lower_reanimate_targets_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !is_spell_source(ctx) {
        return Err(err("reanimate_targets requires a V6 resolving spell"));
    }
    if map.contains_key("entry_counter") {
        require_exact_keys(
            map,
            &[
                "op",
                "cards",
                "maximum_targets",
                "schema_version",
                "battlefield_controller",
                "battlefield_tapped",
                "entry_counter",
            ],
        )?;
    } else {
        require_exact_keys(
            map,
            &[
                "op",
                "cards",
                "maximum_targets",
                "schema_version",
                "battlefield_controller",
                "battlefield_tapped",
            ],
        )?;
    }
    let max_targets = as_u16(&map["maximum_targets"])
        .ok_or_else(|| err("reanimate_targets maximum_targets must be u16"))?;
    let tapped = req_bool(map, "battlefield_tapped")?;
    if str_field(map, "cards") != Some("$targets")
        || as_u16(&map["schema_version"]) != Some(1)
        || !(2..=6).contains(&max_targets)
        || !ctx.has_capability("zone.reanimate.fixed_target_set")
        || targets.is_empty()
        || targets.len() > usize::from(max_targets)
    {
        return Err(err(
            "reanimate_targets lacks its exact resolving spell, targets, or capability",
        ));
    }
    match str_field(map, "battlefield_controller") {
        Some("actor") => {}
        Some("owner") => {
            return Err(err(
                "reanimate_targets with `battlefield_controller: owner` requires a controller field on Operation::ReanimateTargets",
            ));
        }
        _ => {
            return Err(err("reanimate_targets has invalid `battlefield_controller`"));
        }
    }
    let entry_counter = match map.get("entry_counter") {
        None => None,
        Some(raw) => {
            let ec = raw
                .as_object()
                .ok_or_else(|| err("entry_counter must be an object"))?;
            require_exact_keys(ec, &["amount", "counter_name", "required_entry_type"])?;
            let kind = lower_counter_kind(req_str(ec, "counter_name")?, ctx.schema_version)?;
            let count = req_positive_u32(ec, "amount")?;
            let required_type = parse_card_type(req_str(ec, "required_entry_type")?)?;
            Some(EntryCounterOperand {
                kind,
                count,
                required_type,
            })
        }
    };
    let target_slots = (0..targets.len() as u8).collect();
    Ok(Operation::ReanimateTargets {
        targets: target_slots,
        tapped,
        entry_counter,
    })
}

fn lower_linked_exile_return(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_linked_exile_return_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => super::w7_inst_exile_phase::lower_linked_exile_return_companion(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

fn lower_linked_exile_return_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = map
        .get("op")
        .and_then(Value::as_str)
        .unwrap_or("linked_exile_return");
    if ctx.schema_version < 6 {
        return Err(err(format!("{op} requires schema version 6+")));
    }
    let _ = require_ability(ctx)?;
    let has_binding = map
        .get("binding_id")
        .and_then(Value::as_str)
        .is_some_and(|s| !s.is_empty());
    let spec = map
        .get("spec")
        .and_then(Value::as_object)
        .ok_or_else(|| err(format!("{op} requires non-empty binding_id and spec object")))?;
    if !has_binding {
        return Err(err(format!("{op} requires non-empty binding_id and spec object")));
    }
    if let Some(transformed) = spec.get("transformed") {
        match transformed.as_bool() {
            Some(false) => {}
            Some(true) => {
                return Err(err(format!(
                    "{op} with `spec.transformed: true` is not supported"
                )));
            }
            None => {
                return Err(err(format!(
                    "{op} field `spec.transformed` must be a boolean"
                )));
            }
        }
    }
    if op == "linked_exile_return" {
        match str_field(map, "phase") {
            Some("return") => {}
            Some("exile") => {
                return super::linked_exile::lower_linked_exile_setup(
                    ctx,
                    map,
                    targets,
                    derivatives,
                );
            }
            _ => {
                return fail_missing_variant(
                    "linked_exile_return",
                    "Operation::LinkedExileReturn",
                );
            }
        }
    }
    // Companion `phase: "return"` nodes in targeted blink abilities coexist
    // with the ability's targets; `Operation::ReturnLinkedExiled` has no
    // target slot of its own and ignores sibling target slots.
    if !targets.is_empty() && op != "linked_exile_return" {
        return Err(err(format!("{op} return does not accept targets")));
    }
    let lifetime = match str_field(spec, "timing") {
        Some("source_departure") => ExileLinkLifetime::ReturnOnSourceDeparture,
        Some(
            "linked_ability" | "immediate" | "next_end_step" | "end_step" | "owner_next_end_step",
        ) => ExileLinkLifetime::LinkedSourceEffect,
        other => {
            return Err(err(format!(
                "{op} has unsupported spec.timing {other:?}"
            )));
        }
    };
    let tapped = match spec.get("tapped") {
        None => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("linked exile return spec.tapped must be a boolean"))?,
    };
    let destination = match (str_field(spec, "destination"), str_field(spec, "controller")) {
        (Some("hand"), _) => LinkedReturnDestination::Hand,
        (None | Some("battlefield"), Some("actor" | "controller")) => {
            LinkedReturnDestination::BattlefieldController
        }
        (None | Some("battlefield"), None | Some("owner")) => {
            LinkedReturnDestination::BattlefieldOwner
        }
        (dest, ctrl) => {
            return Err(err(format!(
                "{op} has unsupported destination/controller ({dest:?}, {ctrl:?})"
            )));
        }
    };
    if tapped && destination == LinkedReturnDestination::Hand {
        return Err(err("linked exile returned to hand cannot enter tapped"));
    }
    Ok(Operation::ReturnLinkedExiled {
        lifetime,
        destination,
        tapped,
        delayed_next_end_step: false,
    })
}

fn lower_transform(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("transform requires schema version 6+"));
    }
    const ALLOWED_KEYS: &[&str] = &["op", "card", "expected_transform_count"];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "transform has unsupported field `{key}`"
            )));
        }
    }
    match str_field(map, "card") {
        None | Some("$source.zone_object" | "$source") => {
            if !targets.is_empty() {
                return Err(err("source transform does not accept targets"));
            }
            if let Some(expected) = map.get("expected_transform_count") {
                if expected.as_str() != Some("$source.transform_count") {
                    return Err(err(
                        "transform `expected_transform_count` must be `$source.transform_count`",
                    ));
                }
            }
            Ok(Operation::Transform { target: None })
        }
        Some("$target.0") => {
            if targets.len() != 1 {
                return Err(err("target transform requires exactly one target"));
            }
            if map.contains_key("expected_transform_count") {
                return Err(err(
                    "target transform does not accept `expected_transform_count`",
                ));
            }
            Ok(Operation::Transform { target: Some(0) })
        }
        Some(other) => Err(err(format!("transform has unsupported card binding `{other}`"))),
    }
}

fn lower_madness_cast_choice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !targets.is_empty() {
        return Err(err("madness_cast_choice requires V6 and no targets"));
    }
    const ALLOWED_KEYS: &[&str] = &["op", "cost", "mana", "madness", "player", "schema_version"];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "madness_cast_choice has unsupported field `{key}`"
            )));
        }
    }
    if let Some(player) = map.get("player") {
        if player.as_str() != Some("$controller") {
            return Err(err("madness_cast_choice requires `$controller` player"));
        }
    }
    if let Some(ver) = map.get("schema_version") {
        if as_u16(ver) != Some(1) {
            return Err(err("madness_cast_choice requires schema_version 1"));
        }
    }
    let cost_map = match (map.get("cost"), map.get("mana"), map.get("madness")) {
        (Some(c), None, None) | (None, Some(c), None) => c
            .as_object()
            .ok_or_else(|| err("madness_cast_choice mana cost must be an object"))?,
        (None, None, Some(m)) => {
            let madness = m
                .as_object()
                .ok_or_else(|| err("madness_cast_choice `madness` descriptor must be an object"))?;
            if str_field(madness, "kind") != Some("madness") {
                return Err(err("madness_cast_choice requires `madness.kind == \"madness\"`"));
            }
            if let Some(sv) = madness.get("schema_version") {
                if as_u16(sv) != Some(1) {
                    return Err(err(
                        "only ordinary fixed-mana Madness v1 is supported",
                    ));
                }
            }
            if let Some(extra) = madness.get("additional_costs") {
                let empty = extra.is_null()
                    || extra.as_array().is_some_and(Vec::is_empty);
                if !empty {
                    return Err(err(
                        "only ordinary fixed-mana Madness without additional_costs is supported",
                    ));
                }
            }
            madness
                .get("mana_cost")
                .and_then(Value::as_object)
                .ok_or_else(|| err("madness_cast_choice requires non-null `madness.mana_cost`"))?
        }
        _ => {
            return Err(err(
                "madness_cast_choice requires exactly one of `cost`, `mana`, or `madness`",
            ));
        }
    };
    let mana = parse_mana_cost_map(cost_map)?;
    Ok(Operation::MadnessCastChoice { mana })
}

fn lower_optional_mana_payment(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if let Some(res) =
        super::w7_inst_mana::try_lower_unconditional_source_sacrifice(ctx, map, targets)
    {
        return res;
    }
    match lower_optional_mana_payment_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => super::w7_inst_removal_sac::lower_offer_optional_source_sacrifice(
            ctx,
            map,
            targets,
            derivatives,
        )
        .or_else(|_| {
            super::w7_inst_modal_choice::lower_offer_optional_payment_w7(
                ctx,
                map,
                targets,
                derivatives,
            )
        })
        .map_err(|_| existing_err),
    }
}

fn lower_optional_mana_payment_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("offer_optional_mana_payment requires schema version 6+"));
    }
    let payment_price = if let Some(payment_val) = map.get("payment") {
        let payment = payment_val
            .as_object()
            .ok_or_else(|| err("offer_optional_mana_payment `payment` must be an object"))?;
        if str_field(payment, "kind") != Some("mana") {
            return super::batch_ops::lower_offer_optional_payment(ctx, map, targets, derivatives);
        }
        let reqs = payment
            .get("requirements")
            .and_then(Value::as_object)
            .ok_or_else(|| {
                err("offer_optional_mana_payment mana `payment.requirements` must be an object")
            })?;
        Some(parse_mana_cost_map(reqs)?)
    } else {
        None
    };
    if map.contains_key("source") {
        return match super::w8_inst_sacrifice_opt::lower_source_sacrifice_optional_payment(
            ctx.schema_version,
            map,
            targets,
        )? {
            super::w8_inst_sacrifice_opt::SourceSacrificeOutcome::Lowered(op) => Ok(op),
            super::w8_inst_sacrifice_opt::SourceSacrificeOutcome::NeedsRuntimeVariant(spec) => {
                Err(LoweringError::native(spec.missing_variant_diagnostic()))
            }
        };
    }
    const ALLOWED_KEYS: &[&str] = &[
        "op",
        "player",
        "cost",
        "payment",
        "effects",
        "then_body",
        "else_body",
        "else_effects",
        "declined_effects",
        "schema_version",
        "kind",
        "reason",
        "role",
    ];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "offer_optional_mana_payment has unsupported field `{key}`"
            )));
        }
    }
    if let Some(ver) = map.get("schema_version") {
        if !matches!(as_u16(ver), Some(1 | 2 | 4 | 14)) {
            return Err(err(
                "offer_optional_mana_payment has unsupported schema_version",
            ));
        }
    }
    let payer = match str_field(map, "player") {
        Some("$controller") => RecipientRef::Controller,
        Some("$target.current_controller.0") => {
            if targets.len() != 1 {
                return Err(err(
                    "offer_optional_mana_payment target controller requires one target",
                ));
            }
            RecipientRef::TargetController { slot: 0 }
        }
        Some("$target.0") => {
            if targets.len() != 1 {
                return Err(err(
                    "offer_optional_mana_payment target payer requires one target",
                ));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        other => {
            return Err(err(format!(
                "offer_optional_mana_payment has unsupported player {other:?}"
            )));
        }
    };
    let price = match (map.get("cost"), payment_price) {
        (Some(cost_val), None) => {
            let cost_map = cost_val
                .as_object()
                .ok_or_else(|| err("offer_optional_mana_payment `cost` must be an object"))?;
            parse_mana_cost_map(cost_map)?
        }
        (None, Some(pay_price)) => pay_price,
        (Some(cost_val), Some(pay_price)) => {
            let cost_map = cost_val
                .as_object()
                .ok_or_else(|| err("offer_optional_mana_payment `cost` must be an object"))?;
            let cost_price = parse_mana_cost_map(cost_map)?;
            if cost_price != pay_price {
                return Err(err(
                    "offer_optional_mana_payment `cost` does not match `payment.requirements`",
                ));
            }
            cost_price
        }
        (None, None) => {
            return Err(err(
                "offer_optional_mana_payment requires `cost` or mana `payment.requirements`",
            ));
        }
    };
    if price.generic == 0 && price.colored == [0; 6] {
        return Err(err("offer_optional_mana_payment cost must be non-zero"));
    }
    let then_items = match (map.get("effects"), map.get("then_body")) {
        (Some(a), None) | (None, Some(a)) => a
            .as_array()
            .ok_or_else(|| err("offer_optional_mana_payment body must be an array"))?,
        _ => {
            return Err(err(
                "offer_optional_mana_payment requires exactly one of `effects` or `then_body`",
            ));
        }
    };
    let then_body = lower_child_ops(ctx, InstructionBranch::Then, then_items, targets, derivatives, 1)?;
    let else_body = match (
        map.get("else_body"),
        map.get("else_effects"),
        map.get("declined_effects"),
    ) {
        (None, None, None) => Vec::new(),
        (Some(a), None, None) | (None, Some(a), None) | (None, None, Some(a)) => {
            let items = a
                .as_array()
                .ok_or_else(|| err("offer_optional_mana_payment else body must be an array"))?;
            if items.is_empty() {
                Vec::new()
            } else {
                lower_child_ops(ctx, InstructionBranch::Else, items, targets, derivatives, 1)?
            }
        }
        _ => {
            return Err(err(
                "offer_optional_mana_payment accepts at most one of `else_body`, `else_effects`, or `declined_effects`",
            ));
        }
    };
    Ok(Operation::OfferOptionalManaPayment {
        payer,
        price,
        then_body,
        else_body,
    })
}

// ============================================================================
// Shared validation helpers
// ============================================================================

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    if exact_keys(map, expected) {
        Ok(())
    } else {
        Err(err(format!(
            "unexpected instruction fields: got {:?}, expected {:?}",
            map.keys().collect::<BTreeSet<_>>(),
            expected
        )))
    }
}

fn req_field<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| err(format!("missing required field `{key}`")))
}

fn str_field<'a>(map: &'a Map<String, Value>, key: &str) -> Option<&'a str> {
    map.get(key).and_then(Value::as_str)
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a str> {
    req_field(map, key)?
        .as_str()
        .ok_or_else(|| err(format!("field `{key}` must be a string")))
}

fn req_bool(map: &Map<String, Value>, key: &str) -> LoweringResult<bool> {
    req_field(map, key)?
        .as_bool()
        .ok_or_else(|| err(format!("field `{key}` must be a boolean")))
}

fn req_array<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a Vec<Value>> {
    req_field(map, key)?
        .as_array()
        .ok_or_else(|| err(format!("field `{key}` must be an array")))
}

fn req_i32(map: &Map<String, Value>, key: &str) -> LoweringResult<i32> {
    as_i32(req_field(map, key)?)
        .ok_or_else(|| err(format!("field `{key}` must be an i32 integer")))
}

fn req_positive_u32(map: &Map<String, Value>, key: &str) -> LoweringResult<u32> {
    as_positive_i32_as_u32(req_field(map, key)?)
        .ok_or_else(|| err(format!("field `{key}` must be a positive i32 integer")))
}

fn as_i32(val: &Value) -> Option<i32> {
    val.as_i64().and_then(|n| i32::try_from(n).ok())
}

fn as_positive_i32_as_u32(val: &Value) -> Option<u32> {
    let n = val.as_i64()?;
    if n > 0 && n <= i64::from(i32::MAX) {
        Some(n as u32)
    } else {
        None
    }
}

fn as_u16(val: &Value) -> Option<u16> {
    val.as_u64().and_then(|n| u16::try_from(n).ok())
}

fn as_positive_u16(val: &Value) -> Option<u16> {
    let n = as_u16(val)?;
    (n > 0).then_some(n)
}

fn parse_mana_cost_map(map: &Map<String, Value>) -> LoweringResult<ManaCost> {
    if map.len() != 7 || !map.contains_key("GENERIC") {
        return Err(err("mana cost requires exact keys W, U, B, R, G, C, GENERIC"));
    }
    let generic = as_u16(&map["GENERIC"])
        .ok_or_else(|| err("mana cost GENERIC must be a u16"))?;
    let mut colored = [0u16; 6];
    for (idx, key) in COLOR_KEYS.iter().enumerate() {
        colored[idx] = map
            .get(*key)
            .and_then(as_u16)
            .ok_or_else(|| err(format!("mana cost `{key}` must be a u16")))?;
    }
    Ok(ManaCost { generic, colored })
}

fn parse_controller_relation(raw: &str) -> LoweringResult<ControllerRelation> {
    match raw {
        "any" => Ok(ControllerRelation::Any),
        "you" => Ok(ControllerRelation::ContextController),
        "opponents" => Ok(ControllerRelation::Opponent),
        other => Err(err(format!("unsupported controller relation `{other}`"))),
    }
}

fn resolve_addon_slot(ability: &AbilityIR, instance_id: &str) -> LoweringResult<u16> {
    let mut slot: u16 = 0;
    for handler in &ability.handlers {
        let Some(obj) = handler.as_object() else {
            continue;
        };
        if str_field(obj, "handler_id") == Some(super::costs::MULTIKICKER_COST_HANDLER) {
            let matches = obj
                .get("multikicker")
                .or_else(|| obj.get("cost"))
                .or_else(|| obj.get("addon"))
                .and_then(Value::as_object)
                .and_then(|c| str_field(c, "instance_id"))
                == Some(instance_id);
            if matches {
                return Ok(slot);
            }
            slot = slot
                .checked_add(1)
                .ok_or_else(|| err("repeatable addon slot overflow"))?;
        }
    }
    Err(err(format!(
        "multikicker damage lacks its authenticated add-on slot for `{instance_id}`"
    )))
}

fn is_target_info_ref(map: &Map<String, Value>, kind: &str) -> bool {
    exact_keys(map, &["index", "kind", "schema_version"])
        && as_u16(&map["index"]) == Some(0)
        && str_field(map, "kind") == Some(kind)
        && as_u16(&map["schema_version"]) == Some(1)
}

fn is_exile_permanent_target0(val: &Value) -> bool {
    val.as_object().is_some_and(|m| {
        exact_keys(m, &["op", "card"])
            && str_field(m, "op") == Some("exile_permanent")
            && str_field(m, "card") == Some("$target.0")
    })
}

fn is_opponents_player_group(val: &Value) -> bool {
    val.as_object().is_some_and(|m| {
        exact_keys(m, &["kind", "relation"])
            && str_field(m, "kind") == Some("players")
            && str_field(m, "relation") == Some("opponents")
    })
}

fn is_all_players_group(val: &Value) -> bool {
    val.as_object().is_some_and(|m| {
        exact_keys(m, &["kind", "relation"])
            && str_field(m, "kind") == Some("players")
            && str_field(m, "relation") == Some("all")
    })
}

fn is_player_target_list(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets,
        [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
    )
}

fn is_graveyard_target_list(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets,
        [TargetRequirement::OwnGraveyard { .. }] | [TargetRequirement::AnyGraveyard { .. }]
    ) || is_graveyard_object_target(targets)
}

fn json_mentions_target(map: &Map<String, Value>) -> bool {
    fn value_mentions(val: &Value) -> bool {
        match val {
            Value::String(s) => s.starts_with("$target"),
            Value::Array(items) => items.iter().any(value_mentions),
            Value::Object(obj) => obj.values().any(value_mentions),
            _ => false,
        }
    }
    map.values().any(value_mentions)
}

fn is_damageable_group(group: &Map<String, Value>) -> bool {
    str_field(group, "predicate") == Some("damageable")
        && group
            .get("categories")
            .and_then(Value::as_array)
            .is_some_and(|a| {
                a.len() == 2 && a[0].as_str() == Some("player") && a[1].as_str() == Some("permanent")
            })
        && group
            .get("zones")
            .and_then(Value::as_array)
            .is_some_and(|a| {
                a.len() == 2 && a[0].as_str() == Some("player") && a[1].as_str() == Some("battlefield")
            })
}

fn is_basic_land_selector(selector: &Map<String, Value>) -> bool {
    exact_keys(selector, &["supertypes", "types"])
        && is_single_str_array(&selector["supertypes"], "basic")
        && is_single_str_array(&selector["types"], "land")
}

fn single_str_array(val: &Value) -> Option<&str> {
    let arr = val.as_array()?;
    (arr.len() == 1).then(|| arr[0].as_str()).flatten()
}

fn is_single_str_array(val: &Value, expected: &str) -> bool {
    single_str_array(val) == Some(expected)
}

fn is_permanent_or_alternatives_target_list(
    targets: &[TargetRequirement],
    schema_version: u16,
) -> bool {
    is_permanent_target_list(targets)
        || (schema_version >= 6
            && matches!(
                targets,
                [TargetRequirement::ObjectAlternatives { predicates }]
                    if !predicates.is_empty()
                        && predicates.iter().all(|p| p.zones == [Zone::Battlefield])
            ))
}

fn is_battlefield_object_target(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets,
        [TargetRequirement::Object { predicate }] if predicate.zones == [Zone::Battlefield]
    )
}

fn is_graveyard_object_target(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets,
        [TargetRequirement::Object { predicate }] if predicate.zones == [Zone::Graveyard]
    )
}

fn lower_battlefield_group(
    raw: &Value,
    destruction: bool,
    schema_version: u16,
) -> LoweringResult<RecipientRef> {
    let group = raw
        .as_object()
        .ok_or_else(|| err("scoped permanent set must be an object"))?;
    let has_v6_exclude_source =
        !destruction && schema_version >= 6 && group.contains_key("exclude_source");
    let expected = if destruction {
        &["controller_relation", "target_controller", "query", "exclude_source"][..]
    } else if has_v6_exclude_source {
        &[
            "controller_relation",
            "target_controller",
            "query",
            "kind",
            "exclude_source",
        ][..]
    } else {
        &["controller_relation", "target_controller", "query", "kind"][..]
    };
    require_exact_keys(group, expected)?;
    if !group["target_controller"].is_null() {
        return Err(err("scoped permanent set requires null target_controller"));
    }
    let raw_relation = req_str(group, "controller_relation")?;
    let relation = if !destruction && schema_version >= 6 && raw_relation == "actor" {
        ControllerRelation::ContextController
    } else {
        parse_controller_relation(raw_relation)?
    };
    let exclude_source = if destruction {
        req_bool(group, "exclude_source")?
    } else {
        if str_field(group, "kind") != Some("permanents") {
            return Err(err("scoped permanent set requires `kind: \"permanents\"`"));
        }
        if has_v6_exclude_source {
            req_bool(group, "exclude_source")?
        } else {
            false
        }
    };
    let allow_v6 = !destruction && schema_version >= 6;
    let predicate = lower_object_predicate_ext(
        &group["query"],
        Some(&[Zone::Battlefield]),
        Some(relation),
        Some(exclude_source),
        schema_version,
        allow_v6,
        allow_v6,
        allow_v6,
    )?;
    Ok(RecipientRef::Battlefield { predicate })
}

fn lower_batch_amount(
    ctx: &LoweringContext<'_>,
    val: &Value,
    field: &str,
) -> LoweringResult<AmountExpr> {
    if !val.is_object() {
        let fixed = as_positive_i32_as_u32(val)
            .ok_or_else(|| err("scoped effect requires a positive fixed amount"))?;
        return Ok(AmountExpr::Fixed(fixed as i32));
    }
    let amount = lower_amount_with_bindings(val, None, None, ctx.schema_version)?;
    match &amount {
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => require_announced_x(ctx)?,
        AmountExpr::SourceStat { .. } | AmountExpr::PublicQuery { .. } => {}
        _ => return Err(err("batch requires a source stat, public query, or announced X")),
    }
    if let Some(binding) = amount_binding_id(val)? {
        let ability = require_ability(ctx)?;
        let count_same = ability
            .effects
            .iter()
            .filter_map(|e| e.as_object()?.get(field))
            .filter(|a| amount_binding_id(a).ok().flatten() == Some(binding))
            .count();
        if count_same != 1 {
            return Err(err("batch amount does not have one closed binding"));
        }
    }
    Ok(amount)
}

fn lower_life_amount(ctx: &LoweringContext<'_>, val: &Value) -> LoweringResult<AmountExpr> {
    if !val.is_object() {
        let fixed = as_positive_i32_as_u32(val)
            .ok_or_else(|| err("lose_life requires a positive fixed amount"))?;
        return Ok(AmountExpr::Fixed(fixed as i32));
    }
    let amount = lower_amount_with_bindings(val, None, None, ctx.schema_version)?;
    match &amount {
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => require_announced_x(ctx)?,
        AmountExpr::SourceStat { .. } | AmountExpr::PublicQuery { .. } => {}
        _ => return Err(err("lose_life requires a fixed, source stat, or public query amount")),
    }
    Ok(amount)
}

fn lower_unbound_positive_amount(
    ctx: &LoweringContext<'_>,
    val: &Value,
    label: &str,
) -> LoweringResult<AmountExpr> {
    let amount = lower_amount_with_bindings(val, None, None, ctx.schema_version)?;
    validate_unbound_amount(ctx, &amount, label)?;
    if matches!(amount, AmountExpr::Fixed(v) if v <= 0) {
        return Err(err(format!("{label} amount must be positive")));
    }
    Ok(amount)
}

fn validate_unbound_amount(
    ctx: &LoweringContext<'_>,
    amount: &AmountExpr,
    label: &str,
) -> LoweringResult<()> {
    match amount {
        AmountExpr::Fixed(_) | AmountExpr::SourceStat { .. } | AmountExpr::PublicQuery { .. } => {
            Ok(())
        }
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => require_announced_x(ctx),
        AmountExpr::Adjusted { expr, .. } => validate_unbound_amount(ctx, expr, label),
        _ => Err(err(format!(
            "{label} requires a fixed, source stat, public query, or announced X amount"
        ))),
    }
}

fn require_announced_x(ctx: &LoweringContext<'_>) -> LoweringResult<()> {
    if !ctx.record.mana_cost.as_deref().is_some_and(|m| m.contains("{X}")) {
        return Err(err("announced X amount requires an {X} printed mana cost"));
    }
    Ok(())
}

fn require_single_sacrifice_cost(ctx: &LoweringContext<'_>) -> LoweringResult<()> {
    let ability = require_ability(ctx)?;
    let has_sac = ability
        .cost_schema
        .as_ref()
        .and_then(Value::as_object)
        .and_then(|c| c.get("objects"))
        .and_then(Value::as_array)
        .is_some_and(|objs| {
            objs.len() == 1
                && objs[0]
                    .as_object()
                    .and_then(|o| str_field(o, "kind"))
                    == Some("sacrifice")
        });
    if !has_sac {
        return Err(err("paid damage requires its one declared creature sacrifice cost"));
    }
    Ok(())
}

fn require_ability<'a>(ctx: &'a LoweringContext<'_>) -> LoweringResult<&'a AbilityIR> {
    ctx.current_ability
        .ok_or_else(|| err("instruction lacks its checked source ability"))
}

fn is_spell_source(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.event == "resolve" && ab.active_zone == "stack")
}

fn is_event_zone(ctx: &LoweringContext<'_>, event: &str, zone: &str) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.event == event && ab.active_zone == zone)
}

fn require_event_zone_in(ctx: &LoweringContext<'_>, allowed: &[(&str, &str)]) -> LoweringResult<()> {
    let ab = require_ability(ctx)?;
    if allowed.contains(&(ab.event.as_str(), ab.active_zone.as_str())) {
        Ok(())
    } else {
        Err(err(format!(
            "instruction event/zone ({}, {}) is not admitted",
            ab.event, ab.active_zone
        )))
    }
}

fn require_resolving_source(
    ctx: &LoweringContext<'_>,
    allow_self_entry: bool,
    allow_activated: bool,
) -> LoweringResult<()> {
    const ENTRY_OR_CAST: &[&str] = &[
        "spell.cast",
        "creature.enter",
        "creature.dies",
        "creature.dies.self",
        "land.enter",
    ];
    const V6_OCCURRENCE_EVENTS: &[&str] = &[
        "permanent.enter",
        "artifact.enter",
        "permanent.leave",
        "permanent.leave.self",
        "permanent.graveyard.self",
        "permanent.turned_face_up",
        "creature.attacks",
        "creature.blocks",
        "damage.dealt",
        "damage.dealt.self",
        "step.begin",
        "card.drawn",
        "card.second_draw",
        "card.discarded",
        "card.leave_graveyard",
        "life.gained",
    ];
    let ab = require_ability(ctx)?;
    if ab.event == "resolve" && ab.active_zone == "stack" {
        return Ok(());
    }
    let has_occurrence_coverage = ab.has_coverage("current_ability_fragment_required")
        || (ctx.schema_version >= 6 && ab.has_coverage("granted_triggered_ability"));
    if ab.active_zone == "battlefield"
        && has_occurrence_coverage
        && (ENTRY_OR_CAST.contains(&ab.event.as_str())
            || (ctx.schema_version >= 6
                && (V6_OCCURRENCE_EVENTS.contains(&ab.event.as_str())
                    || ab.event.starts_with("saga.chapter."))))
    {
        return Ok(());
    }
    if allow_self_entry
        && ctx.schema_version >= 4
        && ab.event == "permanent.enter.self"
        && ab.active_zone == "battlefield"
        && (ctx.has_capability("trigger.event.normalized_zone_change")
            || (ctx.schema_version >= 6
                && ab.has_coverage("current_ability_fragment_required")))
    {
        return Ok(());
    }
    if allow_self_entry
        && ctx.schema_version >= 6
        && matches!(ab.event.as_str(), "spell.cast.self" | "spell.cast")
        && ab.active_zone == "stack"
        && (ab.has_coverage("trigger-event-normalized-spell-cast")
            || ab.has_coverage("current_ability_fragment_required"))
    {
        return Ok(());
    }
    if allow_activated
        && ctx.schema_version >= 6
        && ab.event == "activate"
        && ab.active_zone == "battlefield"
    {
        return Ok(());
    }
    Err(err("scoped effect requires a resolving spell or admitted occurrence source frame"))
}

fn is_admitted_targeted_damage_source(ctx: &LoweringContext<'_>) -> bool {
    if ctx.schema_version == 1 {
        return true;
    }
    let Some(ab) = ctx.current_ability else {
        return false;
    };
    if is_spell_source(ctx) {
        return true;
    }
    if ctx.schema_version >= 6
        && ab.event == "activate"
        && ab.active_zone == "battlefield"
        && ctx.has_capability("damage.source.stack_current_or_lki")
    {
        return true;
    }
    if ctx.schema_version >= 3 && ab.event == "activate" && ab.active_zone == "battlefield" {
        if let Some(costs) = ab.cost_schema.as_ref().and_then(Value::as_object) {
            if ctx.schema_version >= 5
                && ctx.has_capability("activation.selected_zone_change.fixed")
                && costs.get("choices").and_then(Value::as_array).is_some_and(|c| c.len() == 1)
            {
                return true;
            }
            let mana_zero = costs
                .get("mana")
                .and_then(Value::as_object)
                .is_some_and(|m| m.values().all(|v| v.as_u64() == Some(0)));
            let tap_or_sac = costs.get("tap_source").and_then(Value::as_bool) == Some(true)
                || costs.get("sacrifice_source").and_then(Value::as_bool) == Some(true);
            return mana_zero && tap_or_sac;
        }
        return false;
    }
    if ctx.schema_version >= 5
        && ab.event == "creature.dies.self"
        && ab.active_zone == "battlefield"
        && ctx.has_capability("damage.source.stack_current_or_lki")
    {
        return true;
    }
    ab.event == "permanent.enter.self"
        && ab.active_zone == "battlefield"
        && ab.event_condition.is_none()
        && ab.has_coverage("current_ability_fragment_required")
}

fn has_all_caps(ctx: &LoweringContext<'_>, caps: &[&str]) -> bool {
    caps.iter().all(|cap| ctx.has_capability(cap))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(
        event: &str,
        zone: &str,
        mana_cost: Option<&str>,
        caps: Vec<&str>,
        effects: Vec<Value>,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" { "Sorcery" } else { "Creature" }.to_string(),
            mana_cost: mana_cost.map(str::to_string),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    #[test]
    fn dynamic_create_token_checks_quantity_binding_and_registers_derivative() {
        let effect = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Saproling",
            "quantity": {
                "kind": "cast_x_effect_amount",
                "coefficient": 1,
                "schema_version": 1,
            },
            "characteristics": {
                "type_line": "Token Creature \u{2014} Saproling",
                "colors": ["G"],
                "power": "1",
                "toughness": "1",
                "literal_token_name_version": 1,
            }
        });
        let (record, program) = make_ctx_data(
            "resolve",
            "stack",
            Some("{X}{G}"),
            vec!["token.creation.fixed_definition"],
            vec![effect.clone()],
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        let mut derivatives = Vec::new();
        let op = lower_instruction_with_derivatives(&ctx, &effect, &[], &mut derivatives).unwrap();
        assert!(matches!(op, Operation::CreateTokenAmount { .. }));
        assert_eq!(derivatives.len(), 1);
    }

    #[test]
    fn source_modifier_allows_omitted_keywords_in_v6() {
        let effect = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "power": 2,
            "toughness": 2,
        });
        let (record, program) = make_ctx_data(
            "activate",
            "battlefield",
            Some("{1}{R}"),
            vec!["continuous.resolution.fixed_source_characteristics_until_end_of_turn"],
            vec![effect.clone()],
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        let op = lower_instruction(&ctx, &effect, &[]).unwrap();
        assert!(matches!(
            op,
            Operation::ModifySource { modifier } if modifier.power == 2 && modifier.toughness == 2 && modifier.keywords.is_empty()
        ));
    }

    #[test]
    fn dynamic_selection_modifier_supports_announced_x_with_omitted_keywords() {
        let effect = json!({
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "predicate": { "zones": ["battlefield"], "types_all": ["creature"] },
            "power": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 },
            "toughness": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 },
        });
        let (record, program) = make_ctx_data(
            "resolve",
            "stack",
            Some("{X}{W}"),
            vec!["continuous.resolution.fixed_characteristics_until_end_of_turn"],
            vec![effect.clone()],
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        let op = lower_instruction(&ctx, &effect, &[]).unwrap();
        assert!(matches!(
            op,
            Operation::ModifySelectionDynamic {
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                keywords,
                ..
            } if keywords.is_empty()
        ));
    }

    #[test]
    fn expanded_source_counter_events_lower_in_v6() {
        for event in ["creature.enter", "card.drawn", "spell.cast"] {
            let effect = json!({
                "op": "place_counters",
                "card": "$source.zone_object",
                "counter": "+1/+1",
                "amount": 1,
                "source": "$source",
            });
            let (record, program) = make_ctx_data(
                event,
                "battlefield",
                Some("{2}{G}"),
                vec![],
                vec![effect.clone()],
            );
            let base = LoweringContext::new(&record, &program, 6);
            let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            assert!(matches!(
                lower_instruction(&ctx, &effect, &[]).unwrap(),
                Operation::AddSourceCounters { count: 1, .. }
            ));
        }
    }

    #[test]
    fn fail_closed_ops_report_exact_missing_variants() {
        let (record, program) = make_ctx_data("resolve", "stack", Some("{1}"), vec![], vec![]);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);

        for (payload, expected_fragment) in [
            (
                json!({ "op": "choose_cards_apnap", "zone": "library", "then": "tutor" }),
                "LibrarySelection::TutorPredicate",
            ),
            (
                json!({ "op": "choose_cards_apnap", "zone": "hand", "then": "inspect" }),
                "Operation::InspectHand",
            ),
            (
                json!({ "op": "offer_optional_mana_payment", "payment": { "kind": "sacrifice" } }),
                "offer_optional_payment has unsupported player None",
            ),
            (
                json!({ "op": "linked_exile_return", "phase": "exile", "binding_id": "b1", "spec": {} }),
                "linked_exile_return (phase: exile) has unexpected fields",
            ),
            (
                json!({ "op": "transform", "subtype": "dragon" }),
                "unsupported field",
            ),
        ] {
            let err = lower_instruction(&ctx, &payload, &[]).unwrap_err();
            assert!(
                err.message.contains(expected_fragment),
                "payload {payload} produced unexpected error: {}",
                err.message
            );
        }
    }

    #[test]
    fn lowers_v6_new_operation_variants_and_operands() {
        // CreateToken with tapped/attacking/cleanup + CreateTokenCopy
        let tok_effect = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Zombie",
            "quantity": 2,
            "tapped": true,
            "attacking": true,
            "token_cleanup": {
                "kind": "created_token_cleanup",
                "schema_version": 1,
                "action": "exile",
                "timing": "end_of_combat",
            },
            "characteristics": {
                "type_line": "Token Creature \u{2014} Zombie",
                "colors": ["B"],
                "power": "2",
                "toughness": "2",
                "literal_token_name_version": 1,
            }
        });
        let copy_effect = json!({
            "op": "create_token",
            "controller": "$controller",
            "quantity": 1,
            "copy_of": "$target.0",
            "tapped": true,
        });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            Some("{3}{B}"),
            vec!["token.creation.fixed_definition", "zone.reanimate.fixed_target_set"],
            vec![tok_effect.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();
        assert!(matches!(
            lower_instruction_with_derivatives(&ctx, &tok_effect, &[], &mut derivs).unwrap(),
            Operation::CreateToken { count: 2, tapped: true, attacking: true, cleanup: Some(_), .. }
        ));
        assert!(matches!(
            lower_instruction_with_derivatives(&ctx, &copy_effect, &[TargetRequirement::Creature], &mut derivs).unwrap(),
            Operation::CreateTokenCopy { target: 0, amount: AmountExpr::Fixed(1), tapped: true, .. }
        ));

        // ChooseCardsApnap
        let apnap = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": "opponents",
            "zone": "battlefield",
            "predicate": { "zones": ["battlefield"], "types_all": ["creature"] },
            "count": 1,
            "then": "sacrifice",
            "prompt": "Sacrifice a creature.",
        });
        assert!(matches!(
            lower_instruction(&ctx, &apnap, &[]).unwrap(),
            Operation::ChooseCardsApnap { .. }
        ));

        // OfferOptionalManaPayment
        let opt_pay = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "cost": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0, "GENERIC": 1 },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
        });
        assert!(matches!(
            lower_instruction(&ctx, &opt_pay, &[]).unwrap(),
            Operation::OfferOptionalManaPayment { payer: RecipientRef::Controller, .. }
        ));

        // ReanimateTargets
        let reanim = json!({
            "op": "reanimate_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "schema_version": 1,
            "battlefield_controller": "actor",
            "battlefield_tapped": true,
        });
        assert!(matches!(
            lower_instruction(&ctx, &reanim, &[TargetRequirement::Creature, TargetRequirement::Creature]).unwrap(),
            Operation::ReanimateTargets { targets, tapped: true, entry_counter: None } if targets == vec![0, 1]
        ));

        // ReturnLinkedExiled
        let ret_exile = json!({
            "op": "return_linked_exiled_objects",
            "binding_id": "blink:1",
            "spec": { "timing": "source_departure", "controller": "owner" },
        });
        assert!(matches!(
            lower_instruction(&ctx, &ret_exile, &[]).unwrap(),
            Operation::ReturnLinkedExiled {
                lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
                destination: LinkedReturnDestination::BattlefieldOwner,
                tapped: false,
                delayed_next_end_step: false,
            }
        ));

        // Transform & MadnessCastChoice
        let xform = json!({
            "op": "transform",
            "card": "$source.zone_object",
            "expected_transform_count": "$source.transform_count",
        });
        assert!(matches!(
            lower_instruction(&ctx, &xform, &[]).unwrap(),
            Operation::Transform { target: None }
        ));
        let madness = json!({
            "op": "madness_cast_choice",
            "cost": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0, "GENERIC": 0 },
        });
        assert!(matches!(
            lower_instruction(&ctx, &madness, &[]).unwrap(),
            Operation::MadnessCastChoice { .. }
        ));

        // TopToHandAndRest, DiscardAll, PutCardToLibraryTop, LandPlacement::HandRevealed
        let top_rest = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 4,
            "minimum": 2,
            "maximum": 2,
            "predicate_groups": [],
            "selection_policy": "fixed_any",
            "remainder_destination": "graveyard",
            "remainder_order": "chosen",
            "public_reveal": false,
            "selected_reveal": false,
        });
        assert!(matches!(
            lower_instruction(&ctx, &top_rest, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopToHandAndRest {
                        look: 4,
                        take: 2,
                        rest: LibraryRestDestination::Graveyard,
                    }
                }
            }
        ));
        let discard_all = json!({ "op": "discard_all", "player": "$controller" });
        assert!(matches!(
            lower_instruction(&ctx, &discard_all, &[]).unwrap(),
            Operation::SelectFromHand { instruction: HandSelection::DiscardAll }
        ));
        let put_top = json!({
            "op": "put_card_from_hand",
            "player": "$controller",
            "destination": "library_top",
            "count": 1,
        });
        assert!(matches!(
            lower_instruction(&ctx, &put_top, &[]).unwrap(),
            Operation::SelectFromHand { instruction: HandSelection::PutCardToLibraryTop { count: 1 } }
        ));
        let search_land_hand = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["land"], "subtypes_any": ["island"] },
            "destination": "hand",
            "reveal": true,
            "shuffle_after": true,
        });
        assert!(matches!(
            lower_instruction(&ctx, &search_land_hand, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLand {
                        search: LandSearch {
                            selector: LandSelector::Island,
                            placement: LandPlacement::HandRevealed,
                        }
                    }
                }
            }
        ));

        // UnattachSource on battlefield activation
        let (bf_rec, bf_prog) = make_ctx_data("activate", "battlefield", Some("{3}"), vec![], vec![]);
        let bf_base = LoweringContext::new(&bf_rec, &bf_prog, 6);
        let bf_ctx = bf_base.for_ability(&bf_prog.abilities[0]).unwrap().for_instruction(0);
        let unattach = json!({ "op": "unattach", "source": "$source.zone_object" });
        assert!(matches!(
            lower_instruction(&bf_ctx, &unattach, &[]).unwrap(),
            Operation::UnattachSource
        ));
    }

    #[test]
    fn resolve_addon_slot_matches_casting_multikicker_handler_id() {
        let mut ability = AbilityIR::default();
        ability.handlers = vec![json!({
            "handler_id": "casting.multikicker.fixed-mana.v1",
            "multikicker": { "instance_id": "mk-1" },
        })];
        assert_eq!(resolve_addon_slot(&ability, "mk-1").unwrap(), 0);
    }

    #[test]
    fn require_resolving_source_widens_v6_battlefield_occurrences_only() {
        for event in ["creature.attacks", "step.begin", "permanent.enter", "permanent.enter.self"] {
            let (rec, mut prog) = make_ctx_data(event, "battlefield", Some("{2}{B}"), vec![], vec![]);
            prog.abilities[0]
                .coverage
                .push("current_ability_fragment_required".to_string());
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
            assert!(require_resolving_source(&ctx, true, false).is_ok(), "{event}");
        }
        // Bogus zone stays rejected.
        let (rec, mut prog) = make_ctx_data("creature.attacks", "library", Some("{2}{B}"), vec![], vec![]);
        prog.abilities[0]
            .coverage
            .push("current_ability_fragment_required".to_string());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        assert!(require_resolving_source(&ctx, true, false).is_err());
    }

    #[test]
    fn nested_sequence_enforces_max_child_depth() {
        let mut node = json!({ "op": "draw", "player": "$controller", "count": 1, "private": true });
        for _ in 0..=MAX_CHILD_DEPTH {
            node = json!({ "op": "sequence", "body": [node] });
        }
        let (record, program) = make_ctx_data("resolve", "stack", Some("{U}"), vec![], vec![node.clone()]);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        let err = lower_instruction(&ctx, &node, &[]).unwrap_err();
        assert!(err.message.contains("MAX_CHILD_DEPTH"));
    }

    #[test]
    fn drain_opponent_lowers_to_life_batch_and_rejects_invalid_shapes() {
        let effect = json!({
            "op": "drain_opponent",
            "target": "$target.0",
            "amount": 2,
        });

        // Positive: V6 card.second_draw battlefield trigger targeting an opponent (Zimone and Dina trigger:front:n1 shape).
        let (rec, mut prog) = make_ctx_data(
            "card.second_draw",
            "battlefield",
            Some("{1}{B}{G}{U}"),
            vec!["life.change.effect", "target.revalidate_resolution"],
            vec![effect.clone()],
        );
        prog.abilities[0]
            .coverage
            .push("current_ability_fragment_required".to_string());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        assert_eq!(
            lower_instruction(&ctx, &effect, &[TargetRequirement::OpponentPlayer]).unwrap(),
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(2),
                    losers: RecipientRef::AnnouncedTarget { slot: 0 },
                    gain: CompanionGain::Simultaneous {
                        amount: AmountExpr::Fixed(2),
                        recipient: RecipientRef::Controller,
                    },
                },
            }
        );

        // Positive: V6 resolving spell targeting any player.
        let spell_effect = json!({
            "op": "drain_opponent",
            "target": "$target.0",
            "amount": 3,
        });
        let (sp_rec, sp_prog) = make_ctx_data(
            "resolve",
            "stack",
            Some("{2}{B}"),
            vec!["life.change.effect", "target.revalidate_resolution"],
            vec![spell_effect.clone()],
        );
        let sp_base = LoweringContext::new(&sp_rec, &sp_prog, 6);
        let sp_ctx = sp_base.for_ability(&sp_prog.abilities[0]).unwrap().for_instruction(0);
        assert_eq!(
            lower_instruction(&sp_ctx, &spell_effect, &[TargetRequirement::Player]).unwrap(),
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(3),
                    losers: RecipientRef::AnnouncedTarget { slot: 0 },
                    gain: CompanionGain::Simultaneous {
                        amount: AmountExpr::Fixed(3),
                        recipient: RecipientRef::Controller,
                    },
                },
            }
        );

        // Reject: schema version < 6.
        let v5_base = LoweringContext::new(&sp_rec, &sp_prog, 5);
        let v5_ctx = v5_base.for_ability(&sp_prog.abilities[0]).unwrap().for_instruction(0);
        assert!(lower_instruction(&v5_ctx, &spell_effect, &[TargetRequirement::Player]).is_err());

        // Reject: battlefield occurrence trigger without current_ability_fragment_required.
        let (no_cov_rec, no_cov_prog) = make_ctx_data(
            "card.second_draw",
            "battlefield",
            Some("{1}{B}{G}{U}"),
            vec!["life.change.effect"],
            vec![effect.clone()],
        );
        let no_cov_base = LoweringContext::new(&no_cov_rec, &no_cov_prog, 6);
        let no_cov_ctx = no_cov_base
            .for_ability(&no_cov_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_instruction(&no_cov_ctx, &effect, &[TargetRequirement::OpponentPlayer]).is_err());

        // Reject: missing, non-player, or multiple targets.
        assert!(lower_instruction(&ctx, &effect, &[]).is_err());
        assert!(lower_instruction(&ctx, &effect, &[TargetRequirement::Creature]).is_err());
        assert!(
            lower_instruction(
                &ctx,
                &effect,
                &[TargetRequirement::OpponentPlayer, TargetRequirement::OpponentPlayer],
            )
            .is_err()
        );

        // Reject: wrong target slot, zero/negative amount, unexpected key.
        for bad in [
            json!({ "op": "drain_opponent", "target": "$target.1", "amount": 2 }),
            json!({ "op": "drain_opponent", "target": "$target.0", "amount": 0 }),
            json!({ "op": "drain_opponent", "target": "$target.0", "amount": -2 }),
            json!({ "op": "drain_opponent", "target": "$target.0", "amount": 2, "extra": true }),
        ] {
            assert!(
                lower_instruction(&ctx, &bad, &[TargetRequirement::OpponentPlayer]).is_err(),
                "expected rejection for {bad}"
            );
        }
    }

    #[test]
    fn wave7_counter_events_multi_target_and_occurrence_frames() {
        use crate::game::artifacts::instruction::CounterKind;
        let place_self = json!({
            "op": "place_counters",
            "card": "$source.zone_object",
            "counter": "+1/+1",
            "amount": 1,
            "source": "$source",
        });
        for event in [
            "damage.dealt.self",
            "damage.dealt",
            "damage.received",
            "card.leave_graveyard",
            "permanent.turned_face_up",
            "spell.cast_or_copy",
            "saga.chapter.1",
        ] {
            let (rec, prog) = make_ctx_data(event, "battlefield", Some("{2}{G}"), vec![], vec![place_self.clone()]);
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
            assert_eq!(
                lower_instruction(&ctx, &place_self, &[]).unwrap(),
                Operation::AddSourceCounters {
                    kind: CounterKind::PlusOnePlusOne,
                    count: 1,
                },
                "{event}"
            );
        }

        // V6 multi-target spell (Savage Stomp / Hunter's Edge): place_counters targets slot 0.
        let place_t0 = json!({
            "op": "place_counters",
            "card": "$target.0",
            "counter": "+1/+1",
            "amount": 1,
            "source": "$source",
        });
        let (sp_rec, sp_prog) = make_ctx_data("resolve", "stack", Some("{1}{G}"), vec![], vec![place_t0.clone()]);
        let sp_base = LoweringContext::new(&sp_rec, &sp_prog, 6);
        let sp_ctx = sp_base.for_ability(&sp_prog.abilities[0]).unwrap().for_instruction(0);
        assert_eq!(
            lower_instruction(
                &sp_ctx,
                &place_t0,
                &[TargetRequirement::Creature, TargetRequirement::Creature],
            )
            .unwrap(),
            Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            }
        );

        // Granted triggered ability + newly widened V6 battlefield occurrence events.
        for event in [
            "damage.dealt",
            "damage.dealt.self",
            "permanent.graveyard.self",
            "life.gained",
            "creature.blocks",
            "permanent.turned_face_up",
            "card.leave_graveyard",
            "card.discarded",
            "saga.chapter.3",
        ] {
            let (rec, mut prog) = make_ctx_data(event, "battlefield", Some("{2}{B}"), vec![], vec![]);
            prog.abilities[0]
                .coverage
                .push("granted_triggered_ability".to_string());
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
            assert!(require_resolving_source(&ctx, true, false).is_ok(), "{event}");
        }
        // Without occurrence coverage, battlefield trigger stays rejected.
        let (no_cov_rec, no_cov_prog) = make_ctx_data("damage.dealt", "battlefield", Some("{2}{B}"), vec![], vec![]);
        let no_cov_base = LoweringContext::new(&no_cov_rec, &no_cov_prog, 6);
        let no_cov_ctx = no_cov_base.for_ability(&no_cov_prog.abilities[0]).unwrap().for_instruction(0);
        assert!(require_resolving_source(&no_cov_ctx, true, false).is_err());
    }

    #[test]
    fn wave7_battlefield_group_exclude_source_and_pure_target_keyword_grant() {
        // V6 damage_fixed_set group with kind: "permanents", exclude_source: true, controller_relation: "actor".
        let group = json!({
            "kind": "permanents",
            "controller_relation": "actor",
            "target_controller": null,
            "exclude_source": true,
            "query": {
                "zones": ["battlefield"],
                "types_all": ["creature"],
                "types_any": [],
                "excluded_types": [],
                "subtypes_all": [],
                "supertypes_all": [],
                "colors_all": [],
                "colors_any": [],
                "keywords_all": [],
                "keywords_none": ["flying"],
                "controller": null,
                "owner": null,
                "tapped": null,
                "token": null,
                "exclude_ref": null,
                "include_phased_out": false,
                "known_to_actor": null,
            },
        });
        let recipient = lower_battlefield_group(&group, false, 6).unwrap();
        match recipient {
            RecipientRef::Battlefield { predicate } => {
                assert!(predicate.exclude_source);
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
                assert_eq!(predicate.keywords_none, vec![Keyword::Flying]);
            }
            other => panic!("expected Battlefield recipient, got {other:?}"),
        }
        // Pre-V6 still rejects exclude_source on non-destruction group.
        assert!(lower_battlefield_group(&group, false, 5).is_err());

        // Witch's Clinic: empty ability_fragments, exclude_source: false, printed_only: false.
        let clinic = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$target.0",
            "keywords": ["Lifelink"],
            "ability_fragments": [],
            "exclude_source": false,
            "printed_only": false,
            "schema_version": 7,
        });
        let (rec, prog) = make_ctx_data(
            "activate",
            "battlefield",
            None,
            vec!["continuous.resolution.fixed_characteristics_until_end_of_turn"],
            vec![clinic.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        assert_eq!(
            lower_instruction(&ctx, &clinic, &[TargetRequirement::Creature]).unwrap(),
            Operation::ModifyTarget {
                target: 0,
                modifier: Modifier {
                    power: 0,
                    toughness: 0,
                    keywords: vec![Keyword::Lifelink],
                },
                condition: None,
            }
        );

        // Non-empty ability_fragments or exclude_source: true stay rejected.
        let mut with_ex = clinic.clone();
        with_ex["exclude_source"] = json!(true);
        assert!(lower_instruction(&ctx, &with_ex, &[TargetRequirement::Creature]).is_err());
        let mut with_frag = clinic;
        with_frag["ability_fragments"] = json!([{ "kind": "granted_triggered" }]);
        assert!(lower_instruction(&ctx, &with_frag, &[TargetRequirement::Creature]).is_err());
    }

    #[test]
    fn wave4_optional_mana_payment_and_madness_corpus_shapes() {
        // Optional mana payment with payment.kind == "mana" + matching cost + declined_effects
        let omp = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 2,
            "cost": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0, "GENERIC": 1 },
            "payment": {
                "kind": "mana",
                "amount": 1,
                "predicate": null,
                "requirements": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0, "GENERIC": 1 },
                "schema_version": 2,
            },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
            "declined_effects": [{ "op": "draw", "player": "$controller", "count": 2, "private": true }],
        });
        let (rec, prog) = make_ctx_data("resolve", "stack", Some("{1}{R}"), vec![], vec![omp.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        assert!(matches!(
            lower_instruction(&ctx, &omp, &[]).unwrap(),
            Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller,
                then_body,
                else_body,
                ..
            } if then_body.len() == 1 && else_body.len() == 1
        ));

        // Mismatched cost vs payment.requirements rejected
        let mut mismatch = omp.clone();
        mismatch["cost"]["R"] = json!(2);
        assert!(lower_instruction(&ctx, &mismatch, &[]).is_err());

        // sv=3 sacrifice source lowers via w8_inst_sacrifice_opt (schema v6+)
        let sac_src = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object",
            "payment": {
                "kind": "mana",
                "amount": 1,
                "predicate": null,
                "requirements": { "W": 0, "U": 2, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 },
                "schema_version": 2,
            },
        });
        assert!(matches!(
            lower_instruction(&ctx, &sac_src, &[]).unwrap(),
            Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller,
                price: ManaCost { generic: 0, colored: [0, 2, 0, 0, 0, 0] },
                then_body,
                else_body,
            } if then_body.is_empty() && else_body == vec![Operation::SacrificeSource]
        ));

        // Corpus madness object (incl. {0}), keeping life-payment additional_costs rejected
        let madness = json!({
            "op": "madness_cast_choice",
            "madness": {
                "kind": "madness",
                "schema_version": 1,
                "mana_cost": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 },
            },
        });
        assert!(matches!(
            lower_instruction(&ctx, &madness, &[]).unwrap(),
            Operation::MadnessCastChoice { mana } if mana.generic == 0 && mana.colored == [0; 6]
        ));
        let madness_life = json!({
            "op": "madness_cast_choice",
            "madness": {
                "kind": "madness",
                "schema_version": 9,
                "additional_costs": [{ "kind": "life", "amount": 8 }],
                "mana_cost": { "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0, "GENERIC": 2 },
            },
        });
        assert!(lower_instruction(&ctx, &madness_life, &[]).is_err());
    }

    #[test]
    fn wave4_activated_source_untap_damage_and_bite_widening() {
        // require_resolving_source allows V6 battlefield activation without damage cap
        let (act_rec, act_prog) = make_ctx_data("activate", "battlefield", Some("{2}"), vec![], vec![]);
        let act_base = LoweringContext::new(&act_rec, &act_prog, 6);
        let act_ctx = act_base.for_ability(&act_prog.abilities[0]).unwrap().for_instruction(0);
        assert!(require_resolving_source(&act_ctx, false, true).is_ok());

        let v5_base = LoweringContext::new(&act_rec, &act_prog, 5);
        let v5_ctx = v5_base.for_ability(&act_prog.abilities[0]).unwrap().for_instruction(0);
        assert!(require_resolving_source(&v5_ctx, false, true).is_err());

        // UntapTarget widened for V6 spell/trigger/activation on any permanent
        let untap = json!({ "op": "untap", "card": "$target.0" });
        assert_eq!(
            lower_instruction(&act_ctx, &untap, &[TargetRequirement::Creature]).unwrap(),
            Operation::UntapTarget { target: 0 }
        );
        let (sp_rec, sp_prog) = make_ctx_data(
            "resolve",
            "stack",
            Some("{X}{R}"),
            vec!["damage.source.stack_current_or_lki"],
            vec![],
        );
        let sp_base = LoweringContext::new(&sp_rec, &sp_prog, 6);
        let sp_ctx = sp_base.for_ability(&sp_prog.abilities[0]).unwrap().for_instruction(0);
        assert_eq!(
            lower_instruction(&sp_ctx, &untap, &[TargetRequirement::Creature]).unwrap(),
            Operation::UntapTarget { target: 0 }
        );

        // Packet A: cast_x_effect_amount on targeted damage spell
        let dmg_x = json!({
            "op": "damage",
            "source": "$source",
            "target": "$target.0",
            "amount": {
                "kind": "cast_x_effect_amount",
                "coefficient": 1,
                "schema_version": 1,
            },
        });
        assert!(matches!(
            lower_instruction(&sp_ctx, &dmg_x, &[TargetRequirement::AnyTarget]).unwrap(),
            Operation::DamageAmount {
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                target: 0,
            }
        ));

        // Packet B1: V6 battlefield activation with damage cap admits mana-paying damage
        let (d_rec, d_prog) = make_ctx_data(
            "activate",
            "battlefield",
            Some("{R}"),
            vec!["damage.source.stack_current_or_lki"],
            vec![],
        );
        let d_base = LoweringContext::new(&d_rec, &d_prog, 6);
        let d_ctx = d_base.for_ability(&d_prog.abilities[0]).unwrap().for_instruction(0);
        let dmg_1 = json!({ "op": "damage", "source": "$source", "target": "$target.0", "amount": 1 });
        assert_eq!(
            lower_instruction(&d_ctx, &dmg_1, &[TargetRequirement::AnyTarget]).unwrap(),
            Operation::Damage { amount: 1, target: 0 }
        );

        // Bite with target_must_be_creature: true (2-target and 1-target self-bite)
        let bite_2 = json!({
            "op": "creature_power_damage",
            "kind": "bite",
            "source": "$target.0",
            "source_lki": null,
            "target": "$target.1",
            "target_must_be_creature": true,
        });
        assert_eq!(
            lower_instruction(
                &sp_ctx,
                &bite_2,
                &[TargetRequirement::Creature, TargetRequirement::Creature],
            )
            .unwrap(),
            Operation::CreaturePowerDamage {
                source: 0,
                recipient: 1,
                mode: CreatureDamageMode::OneSided,
            }
        );
        assert!(
            lower_instruction(
                &sp_ctx,
                &bite_2,
                &[TargetRequirement::Creature, TargetRequirement::AnyTarget],
            )
            .is_err()
        );
        let bite_self = json!({
            "op": "creature_power_damage",
            "kind": "bite",
            "source": "$target.0",
            "source_lki": null,
            "target": "$target.0",
            "target_must_be_creature": true,
        });
        assert_eq!(
            lower_instruction(&sp_ctx, &bite_self, &[TargetRequirement::Creature]).unwrap(),
            Operation::CreaturePowerDamage {
                source: 0,
                recipient: 0,
                mode: CreatureDamageMode::OneSided,
            }
        );

        // damage_fixed_set with players:all + permanents
        let quake = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 2,
            "groups": [
                {
                    "kind": "permanents",
                    "controller_relation": "any",
                    "target_controller": null,
                    "query": { "zones": ["battlefield"], "types_all": ["creature"] },
                },
                { "kind": "players", "relation": "all" },
            ],
        });
        assert!(matches!(
            lower_instruction(&sp_ctx, &quake, &[]).unwrap(),
            Operation::DamageBatch { batch } if matches!(batch.recipients.as_slice(), [RecipientRef::Battlefield { .. }, RecipientRef::AllPlayers])
        ));
    }

    #[test]
    fn wave7e_damage_fixed_set_all_players_v6_and_v5_gate() {
        // Flame Rift (resolving spell, players:all only).
        let flame_rift = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 4,
            "groups": [{ "kind": "players", "relation": "all" }],
        });
        let (sp_rec, sp_prog) = make_ctx_data(
            "resolve",
            "stack",
            Some("{1}{R}"),
            vec!["damage.source.stack_current_or_lki"],
            vec![flame_rift.clone()],
        );
        let sp_v6_base = LoweringContext::new(&sp_rec, &sp_prog, 6);
        let sp_v6_ctx = sp_v6_base.for_ability(&sp_prog.abilities[0]).unwrap().for_instruction(0);
        assert_eq!(
            lower_instruction(&sp_v6_ctx, &flame_rift, &[]).unwrap(),
            Operation::DamageBatch {
                batch: DamageBatch {
                    amount: AmountExpr::Fixed(4),
                    recipients: vec![RecipientRef::AllPlayers],
                },
            }
        );

        // V5 strictly rejects players:all (both standalone and paired with permanents).
        let sp_v5_base = LoweringContext::new(&sp_rec, &sp_prog, 5);
        let sp_v5_ctx = sp_v5_base.for_ability(&sp_prog.abilities[0]).unwrap().for_instruction(0);
        let v5_err = lower_instruction(&sp_v5_ctx, &flame_rift, &[]).unwrap_err();
        assert!(v5_err.message.contains("schema version 6+"), "got: {}", v5_err.message);
        let quake = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 2,
            "groups": [
                { "kind": "players", "relation": "all" },
                {
                    "kind": "permanents",
                    "controller_relation": "any",
                    "target_controller": null,
                    "query": { "zones": ["battlefield"], "types_all": ["creature"] },
                },
            ],
        });
        let quake_v5_err = lower_instruction(&sp_v5_ctx, &quake, &[]).unwrap_err();
        assert!(
            quake_v5_err.message.contains("schema version 6+"),
            "got: {}",
            quake_v5_err.message
        );

        // Reject exclude_source on player-only sets (group-level and top-level).
        let player_ex_true = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 4,
            "groups": [{ "kind": "players", "relation": "all", "exclude_source": true }],
        });
        assert!(lower_instruction(&sp_v6_ctx, &player_ex_true, &[]).is_err());
        let player_ex_false = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 4,
            "groups": [{ "kind": "players", "relation": "all", "exclude_source": false }],
        });
        assert!(lower_instruction(&sp_v6_ctx, &player_ex_false, &[]).is_err());
        let mut top_ex = flame_rift;
        top_ex["exclude_source"] = json!(true);
        assert!(lower_instruction(&sp_v6_ctx, &top_ex, &[]).is_err());

        // Spear Spewer (activated battlefield ability, players:all only).
        let spear_spewer = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 1,
            "groups": [{ "kind": "players", "relation": "all" }],
        });
        let (act_rec, act_prog) = make_ctx_data(
            "activate",
            "battlefield",
            None,
            vec!["damage.source.stack_current_or_lki"],
            vec![spear_spewer.clone()],
        );
        let act_v6_base = LoweringContext::new(&act_rec, &act_prog, 6);
        let act_v6_ctx = act_v6_base.for_ability(&act_prog.abilities[0]).unwrap().for_instruction(0);
        assert_eq!(
            lower_instruction(&act_v6_ctx, &spear_spewer, &[]).unwrap(),
            Operation::DamageBatch {
                batch: DamageBatch {
                    amount: AmountExpr::Fixed(1),
                    recipients: vec![RecipientRef::AllPlayers],
                },
            }
        );
        let act_v5_base = LoweringContext::new(&act_rec, &act_prog, 5);
        let act_v5_ctx = act_v5_base.for_ability(&act_prog.abilities[0]).unwrap().for_instruction(0);
        assert!(lower_instruction(&act_v5_ctx, &spear_spewer, &[]).is_err());
    }

    #[test]
    fn wave4_mill_impulse_library_selection_copy_spec_and_reanimate() {
        // Mill: $target.0, all_active_players, controller_opponents
        let (rec, prog) = make_ctx_data(
            "activate",
            "battlefield",
            Some("{1}{U}"),
            vec!["zone.mill.fixed", "zone.reanimate.fixed_target"],
            vec![],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);

        assert_eq!(
            lower_instruction(
                &ctx,
                &json!({ "op": "mill", "player": "$target.0", "count": 2 }),
                &[TargetRequirement::Player],
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 2,
                    player: MillPlayer::Target { slot: 0 },
                },
            }
        );
        assert_eq!(
            lower_instruction(
                &ctx,
                &json!({ "op": "mill", "scope": "all_active_players", "count": 1 }),
                &[],
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 1,
                    player: MillPlayer::AllActive,
                },
            }
        );
        assert_eq!(
            lower_instruction(
                &ctx,
                &json!({ "op": "mill", "scope": "controller_opponents", "count": 3 }),
                &[],
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 3,
                    player: MillPlayer::Opponents,
                },
            }
        );

        // Impulse: non-spell V6 count=1 until_end_of_turn
        assert_eq!(
            lower_instruction(
                &ctx,
                &json!({
                    "op": "fixed_impulse_access",
                    "player": "$controller",
                    "count": 1,
                    "duration": "until_end_of_turn",
                }),
                &[],
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 1,
                    graveyard_free: false,
                    duration: ImpulseDuration::ThisTurn,
                },
            }
        );

        // Fixed library selection on V6 permanent.enter.self
        let (etb_rec, etb_prog) = make_ctx_data(
            "permanent.enter.self",
            "battlefield",
            Some("{3}{U}"),
            vec!["zone.reanimate.fixed_target"],
            vec![],
        );
        let etb_base = LoweringContext::new(&etb_rec, &etb_prog, 6);
        let etb_ctx = etb_base.for_ability(&etb_prog.abilities[0]).unwrap().for_instruction(0);
        let lib_sel = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 2,
            "minimum": 1,
            "maximum": 1,
            "predicate_groups": [],
            "selection_policy": "fixed_any",
            "remainder_destination": "graveyard",
            "remainder_order": "chosen",
            "public_reveal": false,
            "selected_reveal": false,
        });
        assert!(matches!(
            lower_instruction(&etb_ctx, &lib_sel, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopToHandAndRest {
                        look: 2,
                        take: 1,
                        rest: LibraryRestDestination::Graveyard,
                    },
                },
            }
        ));

        // Simple copy_spec
        let copy_spec = json!({
            "op": "create_token",
            "controller": "$controller",
            "quantity": 1,
            "copy_spec": {
                "cleanup": "none",
                "exception": {
                    "add_ability_fragments": [],
                    "add_card_types": [],
                    "add_keywords": [],
                    "add_subtypes": [],
                    "colors": null,
                    "creature_subtypes": null,
                    "power": null,
                    "remove_legendary": false,
                    "schema_version": 1,
                    "toughness": null,
                },
                "keyword_duration": "zone_object",
                "origin": "target",
                "schema_version": 1,
                "temporary_keywords": [],
            },
        });
        assert!(matches!(
            lower_instruction(&ctx, &copy_spec, &[TargetRequirement::Creature]).unwrap(),
            Operation::CreateTokenCopy {
                target: 0,
                amount: AmountExpr::Fixed(1),
                cleanup: None,
                ..
            }
        ));

        // Reanimate basic 4-key widening on V6 activated ability with tapped: true
        let reanim = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "tapped": true,
        });
        assert_eq!(
            lower_instruction(
                &ctx,
                &reanim,
                &[TargetRequirement::AnyGraveyard {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    maximum_mana_value: None,
                }],
            )
            .unwrap(),
            Operation::ReanimateTargets {
                targets: vec![0],
                tapped: true,
                entry_counter: None,
            }
        );
    }

    #[test]
    fn wave7g_death_return_with_counter_and_populate() {
        use crate::game::artifacts::instruction::CounterKind;

        let persist = json!({
            "op": "death_return_with_counter",
            "card": "$source",
            "departure_counters": "$context.death_return_counter_snapshot",
            "entry_counter": "-1/-1",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "player": "$controller",
            "prohibited_counter": "-1/-1",
            "rule_id": "702.79a",
            "source": "$stack",
        });
        let undying = json!({
            "op": "death_return_with_counter",
            "card": "$source",
            "departure_counters": "$context.death_return_counter_snapshot",
            "entry_counter": "+1/+1",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "player": "$controller",
            "prohibited_counter": "+1/+1",
            "rule_id": "702.93a",
            "source": "$stack",
        });
        let (rec, prog) = make_ctx_data("resolve", "stack", Some("{1}{G}"), vec![], vec![]);
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);

        assert_eq!(
            lower_instruction(&ctx_v6, &persist, &[]).unwrap(),
            Operation::DeathReturnWithCounter {
                entry_counter: CounterKind::MinusOneMinusOne,
            }
        );
        assert_eq!(
            lower_instruction(&ctx_v6, &undying, &[]).unwrap(),
            Operation::DeathReturnWithCounter {
                entry_counter: CounterKind::PlusOnePlusOne,
            }
        );

        // Targets rejected.
        assert!(lower_instruction(&ctx_v6, &persist, &[TargetRequirement::Creature]).is_err());

        // Mismatched rule_id / counter pair rejected.
        let mut bad_pair = persist.clone();
        bad_pair["entry_counter"] = json!("+1/+1");
        bad_pair["prohibited_counter"] = json!("+1/+1");
        assert!(lower_instruction(&ctx_v6, &bad_pair, &[]).is_err());

        // Mismatched entry_counter / prohibited_counter rejected.
        let mut bad_prohibited = undying.clone();
        bad_prohibited["prohibited_counter"] = json!("-1/-1");
        assert!(lower_instruction(&ctx_v6, &bad_prohibited, &[]).is_err());

        // v5 rejected for both opcodes.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        assert!(lower_instruction(&ctx_v5, &persist, &[]).is_err());
        assert!(lower_instruction(&ctx_v5, &json!({ "op": "populate" }), &[]).is_err());

        // Populate: bare {"op": "populate"} accepted; extra keys fail closed.
        assert_eq!(
            lower_instruction(&ctx_v6, &json!({ "op": "populate" }), &[]).unwrap(),
            Operation::Populate
        );
        assert!(
            lower_instruction(&ctx_v6, &json!({ "op": "populate", "attacking": true }), &[])
                .is_err()
        );
    }

    #[test]
    fn wave7l_resolution_ordinal_null_and_rejects_non_null() {
        let base_effect = json!({
            "op": "apply_if_public_condition",
            "schema_version": 1,
            "player": "$controller",
            "condition": {
                "kind": "source_counter_at_least",
                "schema_version": 1,
                "counter_name": "+1/+1",
                "amount": 1
            },
            "effects": [
                {
                    "op": "draw",
                    "player": "$controller",
                    "count": 1,
                    "private": true
                }
            ],
            "mechanic_ids": [],
            "prefix_mechanic_ids": []
        });
        let (rec, prog) = make_ctx_data("resolve", "stack", Some("{1}{G}"), vec![], vec![]);
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);

        // Omitted resolution_ordinal succeeds.
        assert!(lower_instruction(&ctx_v6, &base_effect, &[]).is_ok());

        // resolution_ordinal: null succeeds.
        let mut with_null = base_effect.clone();
        with_null["resolution_ordinal"] = Value::Null;
        assert!(lower_instruction(&ctx_v6, &with_null, &[]).is_ok());

        // resolution_ordinal: 1 is rejected fail-closed.
        let mut with_one = base_effect.clone();
        with_one["resolution_ordinal"] = json!(1);
        assert!(lower_instruction(&ctx_v6, &with_one, &[]).is_err());

        // Non-integer non-null resolution_ordinal is also rejected.
        let mut with_str = base_effect;
        with_str["resolution_ordinal"] = json!("first");
        assert!(lower_instruction(&ctx_v6, &with_str, &[]).is_err());
    }

    #[test]
    fn wave7o_registers_goad_detain_suspect_manifest_opcodes() {
        let (rec, prog) = make_ctx_data("resolve", "stack", Some("{2}{W}"), vec![], vec![]);
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);

        assert_eq!(
            lower_instruction(
                &ctx_v6,
                &json!({ "op": "goad", "card": "$target.0" }),
                &[TargetRequirement::Creature],
            )
            .unwrap(),
            Operation::Goad {
                target: 0,
                rest_of_game: false,
            }
        );
        assert_eq!(
            lower_instruction(
                &ctx_v6,
                &json!({ "op": "goad", "card": "$target.0", "rest_of_game": true }),
                &[TargetRequirement::Creature],
            )
            .unwrap(),
            Operation::Goad {
                target: 0,
                rest_of_game: true,
            }
        );
        assert!(
            lower_instruction(
                &ctx_v6,
                &json!({ "op": "goad", "card": "$target.0", "following_declaration_rule": 1 }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );

        for op_name in ["detain", "detain_permanents"] {
            assert_eq!(
                lower_instruction(
                    &ctx_v6,
                    &json!({ "op": op_name, "card": "$target.0" }),
                    &[TargetRequirement::Creature],
                )
                .unwrap(),
                Operation::Detain { target: 0 }
            );
            assert!(
                lower_instruction(
                    &ctx_v6,
                    &json!({ "op": op_name, "card": "$target.0", "maximum_mana_value": 2 }),
                    &[TargetRequirement::Creature],
                )
                .is_err()
            );
        }

        for op_name in ["suspect", "suspect_permanent"] {
            assert_eq!(
                lower_instruction(
                    &ctx_v6,
                    &json!({ "op": op_name, "card": "$target.0" }),
                    &[TargetRequirement::Creature],
                )
                .unwrap(),
                Operation::Suspect { target: 0 }
            );
            assert!(
                lower_instruction(
                    &ctx_v6,
                    &json!({ "op": op_name, "card": "$target.0", "clear": true }),
                    &[TargetRequirement::Creature],
                )
                .is_err()
            );
        }

        for op_name in ["manifest", "manifest_card"] {
            assert_eq!(
                lower_instruction(
                    &ctx_v6,
                    &json!({ "op": op_name, "mode": "top", "player": "$controller" }),
                    &[],
                )
                .unwrap(),
                Operation::ManifestTop
            );
            assert!(
                lower_instruction(
                    &ctx_v6,
                    &json!({ "op": op_name, "mode": "dread", "player": "$controller" }),
                    &[],
                )
                .is_err()
            );
        }
    }

    #[test]
    fn wave7o_statute_of_denial_conditional_and_targeted_hand_discard() {
        let discard_effect = json!({
            "actor": "$controller",
            "count": 1,
            "hidden": true,
            "op": "choose_cards_apnap",
            "players": ["$controller"],
            "predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [],
                "types_any": [],
                "zones": ["hand"]
            },
            "prompt": "Choose the required card(s) to discard.",
            "then": "discard",
            "zone": "hand"
        });
        let conditional_effect = json!({
            "condition": {
                "amount": 1,
                "counter_name": null,
                "kind": "query_count_at_least",
                "predicate": null,
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "query": {
                        "colors_all": ["U"],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": null,
                        "owner": null,
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": ["creature"],
                        "types_any": [],
                        "zones": ["battlefield"]
                    },
                    "schema_version": 1,
                    "scope": "controller_zone"
                },
                "schema_version": 2
            },
            "effects": [
                { "count": 1, "op": "draw", "player": "$controller", "private": true },
                discard_effect.clone()
            ],
            "mechanic_ids": [
                "fixed-controller-effect-sequence",
                "cr-121-drawing-a-card",
                "fixed-affected-player-discard",
                "cr-402-hand",
                "fixed-controller-card-discard"
            ],
            "op": "apply_if_public_condition",
            "player": "$controller",
            "prefix_mechanic_ids": ["counter", "cr-115-targets"]
        });
        let stack_target = vec![TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: None,
        }];
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            Some("{2}{U}{U}"),
            vec![],
            vec![
                json!({ "op": "counter_stack_target", "stack": "$target.0" }),
                conditional_effect.clone(),
            ],
        );

        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap().for_instruction(1);
        let lowered = lower_instruction(&ctx_v6, &conditional_effect, &stack_target)
            .expect("Statute of Denial conditional branch should lower on schema v6");
        match lowered {
            Operation::Conditional {
                condition: EffectCondition::PublicCondition(_),
                then_body,
                else_body,
            } => {
                assert!(else_body.is_empty());
                assert_eq!(
                    then_body,
                    vec![
                        Operation::Draw { amount: 1 },
                        Operation::SelectFromHand {
                            instruction: HandSelection::Discard { count: 1 },
                        },
                    ]
                );
            }
            other => panic!("expected PublicCondition conditional, got {other:?}"),
        }

        // Direct fast path accepts parent targets on schema v6+.
        assert_eq!(
            lower_instruction(&ctx_v6, &discard_effect, &stack_target).unwrap(),
            Operation::SelectFromHand {
                instruction: HandSelection::Discard { count: 1 },
            }
        );

        // Schema v5 keeps strict targets.is_empty() rejection.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap().for_instruction(1);
        assert!(lower_instruction(&ctx_v5, &discard_effect, &stack_target).is_err());

        // Non-hand controller sacrifice with parent targets still fails closed.
        let sacrifice_effect = json!({
            "actor": "$controller",
            "count": 2,
            "op": "choose_cards_apnap",
            "players": ["$controller"],
            "predicate": { "zones": ["battlefield"], "types_all": ["creature"] },
            "prompt": "Choose the required permanent(s) to sacrifice.",
            "then": "sacrifice",
            "zone": "battlefield"
        });
        assert!(
            lower_instruction(&ctx_v6, &sacrifice_effect, &[TargetRequirement::OpponentPlayer])
                .is_err()
        );
    }

    #[test]
    fn wave8_apply_if_public_condition_verifies_target_and_source_bindings() {
        let target_schema = json!({
            "categories": ["permanent"],
            "count": 1,
            "types_any": ["creature"],
            "zones": ["battlefield"]
        });
        let cond = json!({
            "kind": "source_counter_at_least",
            "schema_version": 1,
            "counter_name": "+1/+1",
            "amount": 1
        });
        let tb_effect = json!({
            "op": "apply_if_public_condition",
            "schema_version": 8,
            "player": "$controller",
            "target_binding": target_schema.clone(),
            "condition": cond.clone(),
            "effects": [
                { "op": "damage", "source": "$source", "target": "$target.0", "amount": 3 }
            ],
            "otherwise_effects": [
                { "op": "damage", "source": "$source", "target": "$target.0", "amount": 2 }
            ],
            "mechanic_ids": ["cr-120-damage", "cr-115-targets"],
            "prefix_mechanic_ids": [],
            "otherwise_mechanic_ids": ["cr-120-damage", "cr-115-targets"]
        });
        let (rec, mut prog) = make_ctx_data(
            "resolve",
            "stack",
            Some("{R}"),
            vec!["damage.amount.positive", "damage.source.stack_current_or_lki"],
            vec![tb_effect.clone()],
        );
        prog.abilities[0].target_schema = Some(target_schema.clone());
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);

        match lower_instruction(&ctx_v6, &tb_effect, &[TargetRequirement::Creature])
            .expect("matching schema_version 8 target_binding should lower")
        {
            Operation::Conditional {
                condition: EffectCondition::PublicCondition(_),
                then_body,
                else_body,
            } => {
                assert_eq!(then_body, vec![Operation::Damage { amount: 3, target: 0 }]);
                assert_eq!(else_body, vec![Operation::Damage { amount: 2, target: 0 }]);
            }
            other => panic!("expected PublicCondition conditional, got {other:?}"),
        }

        // Empty targets slice fails closed.
        assert!(lower_instruction(&ctx_v6, &tb_effect, &[]).is_err());

        // Mismatched target_binding fails closed.
        let mut mismatched_tb = tb_effect.clone();
        mismatched_tb["target_binding"] = json!({
            "categories": ["player"],
            "count": 1,
            "zones": ["player"]
        });
        assert!(
            lower_instruction(&ctx_v6, &mismatched_tb, &[TargetRequirement::Creature]).is_err()
        );

        // Wrong schema_version for target_binding fails closed.
        let mut bad_tb_ver = tb_effect.clone();
        bad_tb_ver["schema_version"] = json!(7);
        assert!(lower_instruction(&ctx_v6, &bad_tb_ver, &[TargetRequirement::Creature]).is_err());

        // Untargeted ability (missing target_schema) rejects target_binding.
        let (untargeted_rec, untargeted_prog) = make_ctx_data(
            "resolve",
            "stack",
            Some("{R}"),
            vec!["damage.amount.positive", "damage.source.stack_current_or_lki"],
            vec![tb_effect.clone()],
        );
        let base_untargeted = LoweringContext::new(&untargeted_rec, &untargeted_prog, 6);
        let ctx_untargeted = base_untargeted
            .for_ability(&untargeted_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_instruction(&ctx_untargeted, &tb_effect, &[TargetRequirement::Creature]).is_err()
        );

        // source_binding: "$source" on schema_version 9 lowers faithfully.
        let sb_effect = json!({
            "op": "apply_if_public_condition",
            "schema_version": 9,
            "player": "$controller",
            "source_binding": "$source",
            "condition": cond.clone(),
            "effects": [
                { "op": "draw", "player": "$controller", "count": 2, "private": true }
            ],
            "otherwise_effects": [
                { "op": "draw", "player": "$controller", "count": 1, "private": true }
            ],
            "mechanic_ids": ["cr-121-drawing-a-card"],
            "prefix_mechanic_ids": [],
            "otherwise_mechanic_ids": ["cr-121-drawing-a-card"]
        });
        match lower_instruction(&ctx_untargeted, &sb_effect, &[])
            .expect("schema_version 9 source_binding=$source should lower")
        {
            Operation::Conditional {
                condition: EffectCondition::PublicCondition(_),
                then_body,
                else_body,
            } => {
                assert_eq!(then_body, vec![Operation::Draw { amount: 2 }]);
                assert_eq!(else_body, vec![Operation::Draw { amount: 1 }]);
            }
            other => panic!("expected PublicCondition conditional, got {other:?}"),
        }

        // Non-source source_binding and wrong schema_version fail closed.
        let mut bad_sb = sb_effect.clone();
        bad_sb["source_binding"] = json!("$target.0");
        assert!(lower_instruction(&ctx_untargeted, &bad_sb, &[]).is_err());
        let mut bad_sb_ver = sb_effect.clone();
        bad_sb_ver["schema_version"] = json!(8);
        assert!(lower_instruction(&ctx_untargeted, &bad_sb_ver, &[]).is_err());

        // Unsupported condition_target and non-kicked cast_fact remain fail-closed.
        let mut with_ct = sb_effect.clone();
        with_ct["condition_target"] = json!("$target.0");
        assert!(lower_instruction(&ctx_untargeted, &with_ct, &[]).is_err());
        let mut with_cf = sb_effect;
        with_cf["cast_fact"] = json!("$context.main_phase_cast");
        assert!(lower_instruction(&ctx_untargeted, &with_cf, &[]).is_err());
    }

    #[test]
    fn wave8g_sacrifice_opt_wiring_and_fail_closed_gates() {
        let phantasmal = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object",
            "payment": {
                "kind": "mana",
                "amount": 1,
                "predicate": null,
                "requirements": { "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 },
                "schema_version": 2,
            },
        });
        let (rec, prog) =
            make_ctx_data("resolve", "stack", Some("{U}"), vec![], vec![phantasmal.clone()]);
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        assert!(matches!(
            lower_instruction(&ctx_v6, &phantasmal, &[]).unwrap(),
            Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller,
                price: ManaCost { generic: 0, colored: [0, 1, 0, 0, 0, 0] },
                then_body,
                else_body,
            } if then_body.is_empty() && else_body == vec![Operation::SacrificeSource]
        ));

        // Schema v5 gate stays fail-closed.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        assert!(lower_instruction(&ctx_v5, &phantasmal, &[]).is_err());

        // Non-empty targets, extra keys, and zero mana cost fail closed.
        assert!(lower_instruction(&ctx_v6, &phantasmal, &[TargetRequirement::Player]).is_err());
        let mut with_extra = phantasmal.clone();
        with_extra["extra"] = json!(true);
        assert!(lower_instruction(&ctx_v6, &with_extra, &[]).is_err());
        let mut zero_cost = phantasmal;
        zero_cost["payment"]["requirements"]["U"] = json!(0);
        assert!(lower_instruction(&ctx_v6, &zero_cost, &[]).is_err());

        // Unimplemented runtime upkeep variant fails closed with exact diagnostic.
        let alt_mana = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 9,
            "source": "$source.zone_object",
            "alternative_mana_price": { "colors": ["W", "U"], "schema_version": 1 },
        });
        let alt_err = lower_instruction(&ctx_v6, &alt_mana, &[]).unwrap_err();
        assert!(alt_err.message.contains("alternative_mana_price"));
    }

    #[test]
    fn wave8z1_source_modifier_optional_targets_fail_closed() {
        let eff = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "cards": "$targets",
            "maximum_targets": 1,
            "power": 1,
            "toughness": 1,
            "keywords": ["Lifelink"],
            "schema_version": 6,
        });
        let targets = [TargetRequirement::Creature];

        // Mandatory single target (`count: 1`, no optional schema keys) lowers cleanly.
        let (rec, mut prog) = make_ctx_data(
            "activate",
            "battlefield",
            None,
            vec!["continuous.resolution.fixed_characteristics_until_end_of_turn"],
            vec![eff.clone()],
        );
        prog.abilities[0].target_schema = Some(json!({
            "categories": ["permanent"],
            "types_any": ["creature"],
            "count": 1,
            "zones": ["battlefield"],
        }));
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        assert!(matches!(
            lower_instruction(&ctx_v6, &eff, &targets).unwrap(),
            Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: None,
            } if modifier.power == 1
                && modifier.toughness == 1
                && modifier.keywords == vec![Keyword::Lifelink]
        ));

        // Optional `up_to: 1`, `count_parameter`, and `support_source_context` MUST fail closed
        // instead of falling through to `w7_inst_modifiers_pump` -> `w8_inst_modify_multi`.
        for (opt_key, opt_val) in [
            ("up_to", json!(1)),
            ("count_parameter", json!({ "kind": "any_number" })),
            ("support_source_context", json!(true)),
        ] {
            let mut opt_prog = prog.clone();
            let mut ts = json!({
                "categories": ["permanent"],
                "types_any": ["creature"],
                "zones": ["battlefield"],
            });
            ts[opt_key] = opt_val;
            opt_prog.abilities[0].target_schema = Some(ts);
            let opt_base = LoweringContext::new(&rec, &opt_prog, 6);
            let opt_ctx = opt_base
                .for_ability(&opt_prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            let e = lower_instruction(&opt_ctx, &eff, &targets).unwrap_err();
            assert!(
                e.message.contains(opt_key),
                "expected `{opt_key}` fail-closed error, got: {}",
                e.message
            );
        }

        // Unsupported W8W-7 shapes remain strictly fail-closed on v6.
        for bad in [
            // Dwarven Thaumaturgist: P/T switch (schema_version 12)
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$target.0",
                "schema_version": 12,
            }),
            // Indigo Faerie: color override (schema_version 22)
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$target.0",
                "color_mode": "add",
                "colors": ["U"],
                "duration": "until_end_of_turn",
                "schema_version": 22,
            }),
            // Keldon Mantle: source_attachment (enchanted_object)
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": {
                    "kind": "source_attachment",
                    "relation": "enchanted_object",
                    "required_card_type": "permanent",
                    "schema_version": 2,
                },
                "power": 0,
                "toughness": 0,
                "keywords": ["Trample"],
                "base_power": null,
                "base_toughness": null,
                "set_card_types": null,
                "set_subtypes": null,
                "set_colors": null,
            }),
            // Primal Forcemage: $event.entry_object
            json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$event.entry_object",
                "power": 3,
                "toughness": 3,
                "keywords": [],
                "base_power": null,
                "base_toughness": null,
                "set_card_types": null,
                "set_subtypes": null,
                "set_colors": null,
            }),
        ] {
            assert!(lower_instruction(&ctx_v6, &bad, &targets).is_err());
        }
    }
}
