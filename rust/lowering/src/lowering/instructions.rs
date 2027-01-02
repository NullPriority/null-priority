//! Unified table-driven Rust V6 instruction lowerer.
//!
//! Consolidates the eight Python lowering modules (`instructions.py`,
//! `ordered.py`, `recipients.py`, `target_followon.py`, `allocated_damage.py`,
//! `library.py`, `private_sequence.py`, `public_zone.py`) into one cohesive
//! dispatcher that constructs `np_card_program::artifacts::*` values directly with
//! zero mirror structs, zero card-name dispatch, and zero silent fallbacks.
//!
//! Primary entrypoint matches `lowering::mod`:
//! - `pub fn lower_instruction(ctx: &LoweringContext<'_>, effect: &Value, targets: &[TargetRequirement]) -> LoweringResult<Operation>`
//! Derivative-collecting entrypoint:
//! - `pub fn lower_instruction_with_derivatives(ctx: &LoweringContext<'_>, effect: &Value, targets: &[TargetRequirement], derivatives: &mut Vec<TokenDefinition>) -> LoweringResult<Operation>`



use serde_json::{Map, Value};
#[allow(unused_imports)]
use np_card_program::{OperationValidateExt, TokenValidateExt};
use np_card_program::artifacts::action_targets::{TargetCount, TargetGroup, TargetRequirement};
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::TokenDefinition;
use super::context::{LoweringContext, LoweringResult, err, str_field};
pub use super::quantities::lower_counter_kind;

pub(crate) mod control_stack_turns;
pub(super) mod creature_modifiers;
pub mod counters_tokens;
pub(crate) use np_lower_inst_helpers::public_count_draw;
mod scheduled_blight;
pub(crate) mod damage_life;
pub(crate) mod give_control;
mod helpers;
pub(crate) mod library_hand;
use np_lower_inst_helpers::hand_sequences;
pub(super) use hand_sequences::lower as lower_hand_sequence;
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
    ("p2_b6_41_compleat_devotion", creature_modifiers::lower_fixed_creature_modifier),
    ("p2_b6_43_enlarge", creature_modifiers::lower_fixed_creature_modifier),
    ("p2_b5_24_thwip", creature_modifiers::lower_fixed_creature_modifier),
    ("p2_b7_11_flunk", creature_modifiers::lower_fixed_creature_modifier),
    ("p2_b6_02_bleed_dry", creature_modifiers::lower_fixed_creature_modifier),
    ("p2_b6_46_ob_nixiliss_cruelty", creature_modifiers::lower_fixed_creature_modifier),
    ("p2_b6_03_necrotic_wound", creature_modifiers::lower_fixed_creature_modifier),
    ("p2_b7_30_growth_cycle", creature_modifiers::lower_fixed_creature_modifier),
    ("p2_b5_59_joraga_invocation", creature_modifiers::lower_fixed_creature_modifier),
    ("p2_b7_01_take_to_the_streets", creature_modifiers::lower_fixed_creature_modifier),
    ("damage", lower_damage),
    ("p2_b7_31_pack_mastiff", modifiers_keywords::lower_named_creature_cohort_pump),
    ("p2_b3_30_muzzio_look_x", library_hand::selection::lower_artifact_scaled_library_selection),
    ("p2_b5_27_doorman", modifiers_keywords::lower_blocker_filter_activation),
    ("attacker_blocker_burn_freeze_activate", damage_life::lower_combat_damage_and_source_untap_lock),
    ("crown_of_empires_tap_or_steal", crate::lowering::gain_control::lower_tap_or_control_activation),
    ("p2_b7_03_burning_hands", damage_life::conditional_damage::lower),
    ("p2_b6_42_hexgold_slash", damage_life::conditional_damage::lower),
    ("p2_b6_44_coalborn_entity", damage_life::lower_token_or_planeswalker_damage),
    ("etb_damage_and_tap_matching_permanents", damage_life::entrant_damage_cohort::lower),
    ("rakshasa_vizier_graveyard_exile_growth", counters_tokens::lower_graveyard_exile_counter_growth),
    ("damage_each_opponent", lower_damage_batch),
    ("damage_fixed_set", lower_damage_fixed_set),
    ("creature_power_damage", lower_creature_power_damage),
    // Life & drain
    ("life", lower_life),
    ("etb_each_opponent_party_drain", damage_life::entry_party_drain::lower),
    ("lose_life", lower_lose_life),
    ("drain_each_opponent", lower_life_batch),
    ("drain_opponent", lower_drain_opponent),
    ("lose_life_each_opponent", lower_life_batch),
    ("modify_pt_per_blocker_beyond_first_eot", permanent_state::lower_extra_blocker_shrink),
    ("foul_tongue_shriek_attacking_drain", damage_life::recipient_sets::lower_attacking_creature_drain),
    ("life_loss_then_gain_actual", lower_life_batch),
    // Draw
    ("p2_b6_02_recruitment_officer", library_hand::selection::lower_printed_paid_library_lookup),
    ("draw", lower_draw),
    ("blight", scheduled_blight::lower),
    ("draw_with_actions", damage_life::lower_draw_reveal_discard_nonland),
    ("draw_each_player", lower_draw_each_player),
    ("ophidian_unblocked_optional_draw_no_combat_damage", control_stack_turns::lower_unblocked_optional_draw),
    ("p2_b7_35_rubblebelt_raiders", crate::lowering::triggers::combat::legacy_attack_results::lower_effect),
    ("p2_b6_14_brazen_blademaster_attack", crate::lowering::triggers::combat::legacy_attack_results::lower_effect),
    ("p2_b7_28_cavalcade_of_calamity", crate::lowering::triggers::combat::legacy_attack_results::lower_effect),
    // Destroy / bounce / exile / reanimate / shuffle-target
    ("destroy", lower_destroy),
    (
        "upkeep_destroy_least_power_self_sac",
        zone_moves::sacrifice_removal_sac::lower_upkeep_destroy_least_power_self_sac_guard,
    ),
    ("destroy_all", lower_destroy_all),
    ("leyline_phantom_combat_damage_return_to_hand", zone_moves::lower_self_combat_return_to_hand),
    ("bounce", lower_bounce),
    (
        "etb_if_madness_paid_return_gy",
        zone_moves::lower_madness_paid_return,
    ),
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
    (
        "exile_self_and_nonflying_attacker",
        zone_moves::exile::lower_exile_source_with_attacker,
    ),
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
    (
        "exile_public_graveyard_card_for_token",
        zone_moves::exile::lower_exile_public_graveyard_card_for_token,
    ),
    ("reanimate", lower_reanimate),
    ("etb_mana_spent_graveyard_return", zone_moves::lower_self_entry_spent_graveyard_return),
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
    ("p2_b2_21_leela_add_counter", counters_tokens::placement_counters::lower_opponent_extra_draw_counter),
    ("adjust_each_counter_kind_on_target", counters_tokens::lower_adjust_target_counter_kinds),
    ("adjust_time_counter_choice", counters_tokens::time_travel::lower_single_counter_adjustment),
    ("sacrifice_source_if_event_counter_threshold",
        crate::lowering::triggers::combat::attached_attack_counters::lower_sacrifice),
    ("place_counters_then_grant_captured_keyword", counters_tokens::lower_captured_counter_set),
    ("entered_this_turn_counters_draw", counters_tokens::lower_entered_creature_counter_draw),
    ("put_self_counter_if_damaged_opponent_this_turn", counters_tokens::lower_end_step_damage_counter),
    ("station", lower_station_instruction),
    ("place_counters_on_set", lower_place_counters_on_set),
    (
        "place_controller_power_above_base_counters",
        counters_tokens::placement_counters::lower_controller_power_above_base_counters,
    ),
    ("place_player_counters", lower_place_player_counters),
    ("remove_chosen_counter", counters_tokens::lower_remove_chosen_counter),
    ("remove_all_counters", lower_remove_all_counters),
    // Tokens & Living Weapon
    ("create_token", lower_create_token),
    ("p2_b2_23_dinosaurs_token", counters_tokens::lower_exile_time_counter_token),
    ("create_tokens_per_opponent_less_life", counters_tokens::lower_tokens_for_lower_life),
    ("create_role_token", crate::lowering::tokens::roles::lower_create_role_token),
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
    ("grant_zone_object_keyword", modifiers_keywords::lower_zone_object_keyword),
    // Tap / untap / regenerate / combat declaration restrictions
    ("tap", lower_tap),
    ("untap", lower_untap),
    ("clear_named_counters_then_untap_source", permanent_state::counter_reset::lower_clear_named_counters_then_untap_source),
    ("untap_targets", permanent_state::untap::lower_untap_targets),
    ("regenerate", lower_regenerate),
    ("resolve_fixed_object_action", control_stack_turns::combat_steps::lower_become_blocked),
    (
        "remove_from_combat",
        control_stack_turns::combat_steps::lower_remove_from_combat,
    ),
    (
        "grant_declaration_restriction_until_end_of_turn",
        lower_declaration_restriction,
    ),
    // Library & hand selection
    (
        "etb_any_player_sac_land_top_library",
        library_hand::selection::lower_any_player_land_sacrifice,
    ),
    ("reveal_each_library_top", library_hand::parley::lower),
    ("public_library_piles", library_hand::selection_lib_impulsive::lower_public_library_piles),
    ("scry", lower_scry),
    ("surveil", lower_surveil),
    (
        "p2_b2_32_concoct_reanimate",
        zone_moves::graveyard_return::lower_after_surveil_creature_return,
    ),
    ("mill", lower_mill),
    ("explore", lower_explore),
    (
        "discover",
        crate::lowering::instructions::library_hand::selection::lower_discover,
    ),
    ("search", lower_search),
    ("search_opp_lib_onto_bf", lower_search),
    ("search_lib_any_number_exile", lower_search),
    ("order_library_top", lower_order_library_top),
    (
        "choose_owner_library_position",
        library_hand::top_order::lower_choose_owner_library_position,
    ),
    ("fixed_library_selection", lower_fixed_library_selection),
    (
        "etb_look_top_keep_one_mill_rest",
        library_hand::selection::lower_keep_one_mill_rest,
    ),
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
    ("put_cards_from_hand", library_hand::lower_put_cards_from_hand),
    ("discard_all", lower_discard_all),
    // Public zone sets / control flow / attachments / stack / turns / resources
    ("turn_died_gy_batch_return", zone_moves::graveyard_history::lower_optional_creatures_to_hand),
    ("move_public_zone_set", lower_move_public_zone_set),
    (
        "remove_ability_fragment",
        zone_moves::destruction_removal_sac::lower_remove_ability_fragment_guard,
    ),
    ("choose_creature_mana_parity_exile", crate::lowering::choose_option::zone_set::lower_parity_exile),
    ("offer_optional_effect", lower_offer_optional_effect),
    ("offer_draw", lower_offer_draw),
    ("sequence", lower_sequence),
    ("apply_if_public_condition", lower_conditional),
    ("each_player_reveal_mv_loss", library_hand::selection::lower_upkeep_reveal_mana_value),
    ("offer_soulbond_pair", lower_soulbond_choice),
    (
        "choose_controlled_attachment_set",
        lower_controlled_attachment_set,
    ),
    ("attach", lower_attach_source),
    ("unattach", lower_unattach),
    ("counter_stack_target", lower_counter_stack_target),
    ("p2_b5_41_study_the_classics", counters_tokens::counter_growth::lower),
    ("counter_opponent_abilities", super::instructions::zone_moves::stack_exile::lower_opponent_abilities),
    ("counter_unless_pay", lower_counter_unless_pay),
    ("offer_optional_whole_hand_redraw", library_hand::lower_optional_whole_hand_redraw),
    ("echo_upkeep", lower_echo),
    ("extra_turn", lower_extra_turn),
    ("schedule_turn_skip", lower_skip_next_turn),
    ("grant_cast_permission", lower_grant_cast_permission),
    ("grant_target_graveyard_flashback", super::cast_permissions::graveyard::lower_graveyard_flashback),
    ("grant_graveyard_spell_set_flashback", super::cast_permissions::graveyard::lower_graveyard_flashback),
    ("grant_owned_graveyard_turn_play", crate::lowering::cast_permissions::graveyard::lower_grant_owned_graveyard_turn_play),
    ("add_one_mana", lower_add_one_mana),
    // V6 lowered opcodes (fail closed on unsupported sub-shapes)
    ("linked_exile_return", lower_linked_exile_return),
    ("return_linked_exiled_objects", lower_linked_exile_return),
    (
        "flip_source_permanent",
        super::transform_layouts::transform::lower_flip_source_permanent,
    ),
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
    ("proliferate_for_controlled_nontoken_arrivals", super::batch_ops::lower_arrival_proliferate),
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
        "etb_hand_exile_until_ltb",
        super::linked_exile::hand::lower_etb_hand_exile_until_ltb,
    ),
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
    ("verse_counter_sacrifice_resolve", zone_moves::sacrifice::lower_verse_sacrifice),
    ("etb_sacrifice_unless_random_discard", zone_moves::sacrifice::lower_entry_random_discard),
    ("etb_opponent_sacrifice_unless_pay", zone_moves::sacrifice::lower_opponent_entry_payment),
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
    (
        "abzan_beastmaster_greatest_toughness_draw",
        crate::lowering::triggers::steps_and_draw::greatest_stat_draw::lower,
    ),
    (
        "dragonscale_general_end_step_bolster",
        counters_tokens::bolster::lower_tapped_creature_count,
    ),
    ("fixed_bolster", counters_tokens::bolster::lower_bolster),
    ("bolster", counters_tokens::bolster::lower_bolster),
    (
        "fixed_self_counter_keyword_action",
        counters_tokens::adapt::lower_adapt,
    ),
    ("adapt", counters_tokens::adapt::lower_adapt),
    (
        "place_departure_counters",
        counters_tokens::sets::lower_place_counter_batch,
    ),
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
    ("double_counters_on_controller", counters_tokens::sets::lower_double_controller_counters),
    ("increment_each_counter_kind_on_target", counters_tokens::sets::lower_increment_counter_kinds),
    ("p2_b5_31_powerful_broker", counters_tokens::sets::lower_activated_increment_counter_kinds),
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
    ("target_creature_become_prepared", lower_prepare_target_adapter),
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
    ("cloak_library_cards", library_hand::manifest::lower_cloak),
    ("p2_b6_53_tragic_lesson_draw", library_hand::draw_land_or_discard::lower),
    ("p2_b6_53_tragic_lesson_choose", library_hand::draw_land_or_discard::lower),
    ("connive", library_hand::connive::lower_connive),
    ("equipped_combat_damage_connive_x", library_hand::connive::lower_equipped_combat_connive),
    ("p2_b2_07_whispering_snitch_first_surveil_drain", library_hand::connive::lower_first_surveil_damage_and_life),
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
        "choose_untap_creature",
        crate::lowering::instructions::permanent_state::tap::lower_dungeon_creature_untap,
    ),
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
    ("fixed_hand_putback", lower_fixed_hand_putback),
    (
        "fixed_hand_inspection",
        crate::lowering::instructions::library_hand::inspection_draw_hand::lower_fixed_hand_inspection_delegate,
    ),
    ("next_spell_uncounterable", lower_next_uncounterable),
    ("hand_library_redraw", lower_hand_shuffle),
    ("grant_controller_no_maximum_hand_size", library_hand::persistent_hand_size::lower_grant),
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
        "give_control_set",
        super::gain_control::transfer::lower_give_control_set,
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
    ("encode_cipher", crate::lowering::cast_permissions::cipher::lower_encode_cipher),
    ("win_game", crate::lowering::instructions::control_stack_turns::outcome_misc_tail::lower_win_game),
    (
        "grant_next_spell_cost_reduction",
        crate::lowering::costs::reductions::lower_grant_next_spell_cost_reduction,
    ),
    ("adjust_time_counters", crate::lowering::instructions::counters_tokens::time_travel::lower_adjust_time_counters),
    ("return_nonland_or_suspended", crate::lowering::instructions::counters_tokens::time_travel::lower_return_nonland_or_suspended),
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
        crate::lowering::instructions::control_stack_turns::outcome_life::lower_cumulative_upkeep_life,
    ),
    ("lose_game", crate::lowering::instructions::control_stack_turns::outcome_life::lower_lose_game),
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
        super::gain_control::transfer::lower_choose_control_recipient,
    ),
    (
        "choose_card_name",
        super::choose_option::modes::lower_unsupported_modal_choice_opcode,
    ),
    (
        "prohibit_casting_until_end_of_turn",
        crate::lowering::cast_permissions::restrictions::lower_prohibit_casting_until_end_of_turn,
    ),
    (
        "add_subtype",
        crate::lowering::instructions::modifiers_keywords::type_grants_modifiers_pump::lower_add_subtype_fail_closed,
    ),
    (
        "slaughter_the_strong_keep_power",
        crate::lowering::choose_option::keep_permanents::lower_keep_creatures_by_power,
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
        "opponent_land_prefix_to_graveyard",
        library_hand::recycle::lower_opponent_land_prefix_to_graveyard,
    ),
    (
        "recycle_graveyards_into_libraries",
        crate::lowering::instructions::library_hand::recycle_gy_exact_ops::lower_recycle_graveyards_into_libraries,
    ),
    (
        "return_random_graveyard_cards",
        crate::lowering::instructions::zone_moves::graveyard_return_gy_exact_ops::lower_return_random_graveyard_cards,
    ),
    ("ascend", lower_spell_ascend),
    ("etb_mill_return_type_or_counter", lower_mill_return_or_counter),
    ("recruit", lower_recruit),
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
    if ctx.current_ability.is_some_and(|ability| crate::lowering::enlist::is_event(&ability.event)) {
        return crate::lowering::enlist::lower_effect(ctx, effect, targets);
    }
    if let Some(ability) = ctx.current_ability
        && let Some((_, operation)) = super::explore_result_trigger(ability)
        && ability.effects.as_slice() == std::slice::from_ref(effect)
    {
        if ctx.schema_version != 6 || !targets.is_empty() || ctx.instruction_child_depth != 0
            || ctx.current_mode.is_some()
        {
            return Err(err("explore result requires an untargeted triggered instruction"));
        }
        return Ok(operation);
    }
    let map = effect
        .as_object()
        .ok_or_else(|| err("effect instruction must be a JSON object"))?;
    let op = map
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| err("effect instruction lacks a string `op` field"))?;

    if matches!(op, "choose_objects" | "exile_until_nonland_then_cast" | "exile_fixed_library_tops_and_cast")
        && let Some(plan) = crate::lowering::choose_option::top_library_cast::lower(ctx, effect, targets)?
    {
        return Ok(plan);
    }
    if op == "p2_b1_24_serene_sleuth_combat_investigate_ungoad" {
        return counters_tokens::lower_combat_investigation_ungoad(ctx, effect, targets, derivatives);
    }
    if ctx.schema_version == 6 && targets.is_empty()
        && ctx.has_capability("keyword_action.investigate.fixed")
        && super::keyword_dispatch::is_fixed_clue_investigation(effect)
    {
        let normalized = serde_json::json!({"op":"investigate_sequential","schema_version":1,
            "controller":"$controller","count":1});
        return lower_investigate_sequential(ctx, normalized.as_object().unwrap(), targets, derivatives);
    }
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
    if ctx.schema_version >= 6 && targets.is_empty()
        && ctx.current_ability.is_some_and(crate::lowering::choose_option::tap_state::has_distinct_pair)
        && effect.get("op").and_then(Value::as_str) == Some("choose_option")
    {
        return crate::lowering::choose_option::tap_state::lower_pair_choice(
            ctx, effect.as_object().ok_or_else(|| err("Expected tap-state choice"))?, target_groups,
        );
    }
    if let Some(operation) = modifiers_keywords::stat_changes_modifiers_pump::source_land_animation::lower_announced_land(
        ctx, effect, targets, target_groups,
    )? {
        return Ok(operation);
    }
    if let Some(operation) = modifiers_keywords::stat_switch::lower_announced_creature_group(
        ctx, effect, targets, target_groups,
    )? {
        return Ok(operation);
    }
    if let Some(operation) = give_control::lower_paid_x_control_cohort(ctx, effect, targets, target_groups)? {
        return Ok(operation);
    }
    if let Some(operation) = permanent_state::group_restrictions::lower(ctx, effect, targets, target_groups)? {
        return Ok(operation);
    }
    if effect.get("op").and_then(Value::as_str) == Some("exile_public_graveyard_card_for_token")
        && ctx.current_ability.and_then(zone_moves::graveyard_exile_results::copies).is_some()
    {
        return zone_moves::graveyard_exile_results::lower_copies(ctx, effect, targets, target_groups);
    }
    if effect.get("op").and_then(Value::as_str) == Some("move_public_zone_set")
        && effect.pointer("/set/target_seats").is_some()
    {
        let map = effect.as_object().ok_or_else(|| err("graveyard effect lacks its typed object"))?;
        return zone_moves::lower_announced_player_graveyards(ctx, map, targets, target_groups);
    }
    if effect.get("op").and_then(Value::as_str) == Some("life")
        && effect.get("players").and_then(Value::as_str) == Some("$targets")
    {
        return damage_life::recipient_sets::lower_selected_player_gain(ctx, effect, targets, target_groups);
    }
    if ctx.schema_version >= 6 && targets.is_empty() && !target_groups.is_empty()
        && ctx.current_ability.is_some_and(crate::lowering::tokens::roles::has_optional_wicked_role)
    {
        return crate::lowering::tokens::roles::lower_optional_wicked_role(ctx, effect, target_groups, derivatives);
    }
    if !target_groups.is_empty()
        && effect.get("op").and_then(Value::as_str) == Some("exile_all")
        && effect.get("airbend_selected_permanents").is_some()
    {
        return zone_moves::exile::lower_airbend_groups(ctx, effect, targets, target_groups);
    }
    if let Some(grant) = crate::lowering::activations::temporary_bounce::lower_spell(
        ctx, effect, targets, target_groups,
    )? {
        return Ok(grant);
    }
    if let Some(grant) = crate::lowering::activations::temporary_mana::lower_spell(ctx, effect)? {
        if !targets.is_empty() || !target_groups.is_empty() {
            return Err(err("temporary land mana grant has no announced targets"));
        }
        return Ok(grant);
    }
    if ctx.schema_version >= 6 && targets.is_empty() && !target_groups.is_empty()
        && ctx.current_ability.is_some_and(crate::lowering::tokens::roles::has_grouped_wicked_role)
    {
        return crate::lowering::tokens::roles::lower_grouped_wicked_role(ctx, effect, target_groups, derivatives);
    }

        if target_groups.iter().any(|g| g.count == TargetCount::OpponentsAttackedThisTurn) {
            let ability = ctx.current_ability.ok_or_else(|| err("missing attack trigger"))?;
            if ctx.schema_version < 6 || !targets.is_empty() || ability.event != "creature.attacks"
                || ability.active_zone != "battlefield" || ability.effects.as_slice() != std::slice::from_ref(effect)
                || !ability.has_capability("quantity_expression.opponents_attacked_this_turn")
            {
                return Err(err("opponents-attacked targets require one battlefield attack trigger"));
            }
            if target_groups == [TargetGroup::attack_history_creatures(true)]
                && effect == &serde_json::json!({
                    "amount":1,"announced_target_count":true,"cards":"$targets","counter":"+1/+1",
                    "maximum_targets":{"kind":"selected_target_count","schema_version":1},
                    "op":"place_counters_on_targets","schema_version":2,"source":"$source"
                })
            {
                return Ok(Operation::AddCountersToTargets {
                    targets:vec![], kind:np_card_program::artifacts::CounterKind::PlusOnePlusOne,
                    count:np_card_program::artifacts::instruction::MultiTargetCounterAmount::Fixed(1),
                    up_to:None, support_source_context:None, announced_target_count:true,
                });
            }
            if target_groups == [TargetGroup::attack_history_creatures(false)]
                && effect == &serde_json::json!({"attack_history_targets":1,"cards":"$targets","op":"goad"})
            {
                return Ok(Operation::GoadAttackTargets);
            }
            return Err(err("attack group differs from the exact counter or goad result"));
        }
    if !target_groups.is_empty() && effect.get("stack_spell_exile").is_some() {
        return zone_moves::stack_exile::lower_announced(ctx, effect, targets, target_groups);
    }
    if !target_groups.is_empty()
        && ctx.current_ability.is_some_and(control_stack_turns::extra_turn::has_grouped_turn_and_return)
    {
        return control_stack_turns::extra_turn::lower_grouped_turn_and_return(ctx,effect,targets,target_groups);
    }
    if effect.pointer("/condition/kind").and_then(Value::as_str) == Some("announced_x_creature_control_copy") {
        return counters_tokens::token_batch::lower_announced_x_creature_control_copy(
            ctx, effect, targets, target_groups,
        );
    }
    if effect.pointer("/copy_batch/kind").and_then(Value::as_str) == Some("announced_opponent_creatures") {
        return counters_tokens::token_batch::lower_announced_opponent_copy_batch(ctx, effect, targets, target_groups);
    }
    if effect.get("op").and_then(Value::as_str) == Some("apply_if_public_condition")
        && effect.pointer("/condition/kind").and_then(Value::as_str) == Some("announced_x_additional_tokens")
    {
        return counters_tokens::token_batch::lower_announced_x_token_threshold(
            ctx, effect, targets, target_groups, derivatives,
        );
    }
    if let Some(operation) = counters_tokens::token_batch::lower_selected_copy_batch(
        ctx, effect, targets, target_groups,
    )? {
        return Ok(operation);
    }
    if matches!(target_groups.first().map(|g| g.count), Some(TargetCount::Fixed(1..=3)))
        && ctx.current_ability.is_some_and(|ability| ability.effects.first()
            .and_then(|first| first.get("op")).and_then(Value::as_str)
            == Some("return_opposing_graveyard_targets_to_owner_hand"))
    {
                let ab = ctx.current_ability.ok_or_else(|| err("missing return ability"))?;
                let [first, followup] = np_card_program::artifacts::target_plan::opposing_return_body(target_groups)
                    .ok_or_else(|| err("opposing return needs two exact target groups"))?;
                let max = match &followup {
                    Operation::Destroy { target } | Operation::Reanimate { target, .. }
                    | Operation::AddCounters { target, .. } => *target,
                    _ => return Err(err("unrecognized return followup")),
                };
                let groups = ab.target_schema.as_ref().and_then(|schema| schema.get("groups"))
                    .and_then(Value::as_array).ok_or_else(|| err("missing opposing return group labels"))?;
                let result = if max == 1 {
                    if !ab.has_capability("counter.producer.fixed_effect")
                        || ab.template_id() != Some("opposing-graveyard-return-then-targeted-result-v1")
                        || !ab.cost_schema.as_ref().is_some_and(|cost| cost["text"] == "{T}")
                    {
                        return Err(err("opposing return lacks its exact paid source and independent counter placement"));
                    }
                    serde_json::json!({"op":"place_counters","card":"$target_group.clause_1.0",
                        "counter":"+1/+1","amount":1,"source":"$source"})
                } else if max == 2 {
                    serde_json::json!({"op":"destroy","card":"$target_group.clause_1.0"})
                } else {
                    serde_json::json!({"op":"reanimate","card":"$target_group.clause_1.0",
                                       "controller":"$controller","tapped":false})
                };
                if ctx.schema_version < 6 || !targets.is_empty() || !ab.modes.is_empty()
                    || ab.event != "activate" || ab.active_zone != "battlefield"
                    || !ab.has_capability("card.return.opponent_graveyard_to_owner_hand")
                    || !ab.has_capability("target.revalidate_resolution")
                    || groups.len() != 2
                    || groups[0].get("id").and_then(Value::as_str) != Some("clause_0")
                    || groups[1].get("id").and_then(Value::as_str) != Some("clause_1")
                    || ab.effects != [serde_json::json!({
                        "op":"return_opposing_graveyard_targets_to_owner_hand",
                        "cards":"$target_group.clause_0","maximum_targets":max
                    }),result]
                {
                    return Err(err("opposing graveyard return does not match its ordered clauses"));
                }
                return match ctx.current_instruction_index {
                    Some(0) if effect == &ab.effects[0] => Ok(first),
                    Some(1) if effect == &ab.effects[1] => Ok(followup),
                    _ => Err(err("opposing graveyard return instruction index differs")),
                };
            }
    if !target_groups.is_empty() && effect.get("op").and_then(Value::as_str)
        == Some("return_cycling_permanent_cards_from_graveyard")
    {
        return Err(err("simultaneous cycling permanent returns need precommit Aura attachment choices"));
    }
    if !target_groups.is_empty() && ctx.current_ability.is_some_and(|ability|
        ability.target_schema.as_ref().is_some_and(|schema|
            damage_life::grouped_drain::has_drain_and_creature_clauses(schema, &ability.effects)))
    {
        return damage_life::grouped_drain::lower(ctx, effect, targets, target_groups);
    }
    if !target_groups.is_empty() {
        if ctx.current_ability.is_some_and(|ability|
            zone_moves::destruction_destroy_regen::optional_destroy_player_mill_shape(&ability.effects))
        {
            return zone_moves::destruction_destroy_regen::lower_optional_destroy_player_mill(
                ctx, effect, targets, target_groups,
            );
        }
        if let Some(operation) = zone_moves::exile_exile_phase::lower_optional_exile_power_life(
            ctx, effect, targets, target_groups,
        )? {
            return Ok(operation);
        }
        let map = effect
            .as_object()
            .ok_or_else(|| err("effect instruction must be a JSON object"))?;
        let op = map
            .get("op")
            .and_then(Value::as_str)
            .ok_or_else(|| err("effect instruction lacks a string `op` field"))?;
        if target_groups.len() == 2 && ctx.current_ability.is_some_and(|ability| {
            ability.effects.iter().any(|item| item.get("op").and_then(Value::as_str)
                == Some("place_counters_on_targets") && item.get("cards").and_then(Value::as_str)
                .is_some_and(|value| value.starts_with("$target_group.")))
        }) {
            return counters_tokens::sets::lower_counter_clause(
                ctx, effect, targets, target_groups, derivatives,
            );
        }
        match op {
            "place_counters" | "counter_unless_pay" if ctx.current_ability
                .is_some_and(counters_tokens::sets::has_counter_power_tax) =>
            {
                return counters_tokens::sets::lower_counter_power_tax(ctx, effect, targets, target_groups);
            }
            "scaled_counters_incremental_growth" => {
                return counters_tokens::sets::lower_three_scaled_creature_roles(
                    ctx, effect, targets, target_groups,
                );
            }
            "damage_fixed_set" if map.contains_key("fixed_target_role_damage") && ctx.current_mode.is_some() =>
                return damage_life::scoped_damage::lower_modal_fixed_roles(ctx, map, targets, target_groups),
            "damage_fixed_set" if map.get("spell_x_each_target_version").and_then(Value::as_u64) == Some(1) =>
                return damage_life::scoped_damage::lower_bounded_spell_x_damage(ctx, map, targets, target_groups),
            "reanimate_targets" if ctx.has_capability("zone.reanimate.returned_creature_counters") => {
                return zone_moves::lower_small_graveyard_creatures_then_counter(ctx, map, targets, target_groups);
            }
            "reanimate" if map.get("controller").and_then(Value::as_str) == Some("$target.owner.0") => {
                return zone_moves::lower_optional_target_owner_reanimation(ctx, map, targets, target_groups);
            }
            "bounce" | "destroy" | "return_graveyard_card_to_owner_hand" | "return_graveyard_targets_to_owner_hand"
                if ctx.current_ability.is_some_and(|ability| {
                    zone_moves::uses_battlefield_then_own_graveyard_return(&ability.effects)
                }) =>
            {
                return zone_moves::lower_battlefield_then_own_graveyard_return(
                    ctx, effect, targets, target_groups,
                );
            }
            "tap" if map.contains_key("controlled_source_untap_restraint_version") => {
                return permanent_state::lower_controlled_tap(ctx, map, targets, target_groups);
            }
            "verse_counter_sacrifice_resolve" => {
                ctx.require_version(6, "verse destruction")?;
                let source = ctx.current_ability.ok_or_else(|| err("missing verse activation"))?;
                let (expected, regeneration) = zone_moves::sacrifice::verse_destruction(source)?;
                if !targets.is_empty() || target_groups != [expected] || &source.effects[0] != effect {
                    return Err(err("verse destruction must use the exact declared group"));
                }
                return Ok(Operation::DestroyTargets {
                    targets: vec![], regeneration, announced_target_count:true,
                });
            }
            "place_counters" if map.contains_key("cards") => {
                return counters_tokens::lower_fixed_counter_groups(ctx, map, targets, target_groups);
            }
            "move_fixed_counter" if str_field(map, "form") == Some("chosen_permanent_targets") => {
                let ability = ctx.current_ability.ok_or_else(|| err("missing counter transfer ability"))?;
                let schema = serde_json::json!({"globally_distinct":true,"groups":[
                    {"id":"donor","categories":["permanent"],"controller_relation":"you","count":1,"zones":["battlefield"]},
                    {"id":"recipient","categories":["permanent"],"count":1,"zones":["battlefield"]}
                ]});
                if ctx.schema_version < 6 || !targets.is_empty()
                    || ability.event != "activate" || ability.active_zone != "battlefield"
                    || ability.effects.as_slice() != std::slice::from_ref(effect)
                    || !["counter.placement.quantity_replacement","counter.producer.chosen_movement",
                        "counter.producer.fixed_movement","counter.producer.fixed_effect","target.revalidate_resolution"]
                        .iter().all(|cap| ability.has_capability(cap))
                    || ability.target_schema.as_ref() != Some(&schema)
                    || target_groups != super::targets::lower_target_groups(ctx,&schema)?.as_slice()
                    || effect != &serde_json::json!({"op":"move_fixed_counter","form":"chosen_permanent_targets",
                        "from_ref":"$target.0","to_ref":"$target.1","player":"$controller","schema_version":2})
                {
                    return Err(err("unsupported chosen counter transfer"));
                }
                return Ok(Operation::MoveCounters {
                    from:Some(0), to:Some(1), kind:None, count:Some(1), optional:false,
                });
            }
            "double_counters_on_targets" if map.get("maximum_targets").and_then(Value::as_u64) == Some(2) => {
                let [group] = target_groups else { return Err(err("expected one counter target group")) };
                let Some(ability) = ctx.current_ability else { return Err(err("missing counter ability")) };
                if ctx.schema_version < 6 || !targets.is_empty()
                    || ability.event != "activate" || ability.active_zone != "battlefield"
                    || !ability.has_capability("counter.producer.all_kind_doubling")
                    || !ability.has_capability("target.revalidate_resolution")
                    || ability.effects.as_slice() != std::slice::from_ref(effect)
                    || !group.requirement.is_battlefield_object()
                    || !matches!(group.count, TargetCount::UpTo(2) | TargetCount::Range {
                        minimum: 0, maximum: 2,
                    })
                    || group != &TargetGroup::new(
                        np_card_program::artifacts::action_targets::TargetGroupId(0),
                        group.requirement.clone(), group.count)
                    || effect != &serde_json::json!({"op":"double_counters_on_targets","cards":"$targets",
                        "maximum_targets":2,"schema_version":1,"source":"$source"})
                {
                    return Err(err("invalid up-to-two counter target group"));
                }
                return Ok(Operation::DoubleCountersOnTargets {
                    targets: vec![], kind: None, announced_target_count: true,
                });
            }
            "phase_out_permanent" if targets.is_empty() => {
                return permanent_state::phasing::lower_phase_out_group(ctx, target_groups, effect);
            }
            "return_graveyard_targets_to_owner_hand" if ctx.current_ability
                .is_some_and(crate::lowering::choose_option::dungeon::has_optional_creature_return_and_venture) => {
                if ctx.schema_version != 6 || !targets.is_empty() || ctx.current_instruction_index != Some(0)
                    || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
                    || !np_card_program::artifacts::TargetGroup::optional_owned_graveyard_creature(target_groups)
                {
                    return Err(err("optional creature return changed its Venture target group"));
                }
                return Ok(Operation::ReturnAnnouncedGraveyardTargetsToHand);
            }
            "return_graveyard_targets_to_owner_hand" if ctx.has_capability("card.return.own_graveyard_per_color") => {
                if ctx.schema_version < 6 || !targets.is_empty()
                    || !np_card_program::artifacts::TargetGroup::own_graveyard_per_color(target_groups)
                    || !crate::lowering::context::is_spell_source(ctx) || ctx.has_instruction_children()
                    || ctx.current_ability.and_then(|ability| ability.destination.as_deref()) != Some("exile")
                    || effect != &serde_json::json!({"op":"return_graveyard_targets_to_owner_hand",
                        "cards":"$targets","maximum_targets":5})
                    || !helpers::has_all_caps(ctx, &["target.revalidate_resolution",
                        "resolution.effect.fixed_homogeneous_target_set","zone.exile.resolving_spell"])
                {
                    return Err(err("per-color graveyard return differs from its announced optional positions"));
                }
                return Ok(Operation::ReturnAnnouncedGraveyardTargetsToHand);
            }
            "return_graveyard_targets_to_owner_hand" | "damage_fixed_set"
                if ctx.current_ability.is_some_and(|ability| ability.target_schema.as_ref()
                    .and_then(|schema| schema.pointer("/count_parameter/parameter"))
                    .and_then(Value::as_str) == Some("x")) =>
            {
                use np_card_program::artifacts::allocated_damage::AllocatedDamage;
                use np_card_program::artifacts::quantity::{AmountArithmetic, AmountExpr, BoundAmountRef};
                let [group] = target_groups else { return Err(err("X requires one target group")) };
                let TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to } = group.count
                else { return Err(err("expected an exact or up-to-X group")) };
                if ctx.schema_version < 6 || !crate::lowering::context::is_spell_source(ctx)
                    || !targets.is_empty() || ctx.current_instruction_index != Some(0)
                    || ctx.has_instruction_children() || group.division.is_some() || group.division_spec.is_some()
                    || !ctx.has_capability("target.cardinality.mana_announced_x")
                    || !ctx.has_capability("target.revalidate_resolution")
                {
                    return Err(err("invalid announced X group"));
                }
                helpers::require_announced_x(ctx)?;
                if op == "return_graveyard_targets_to_owner_hand" {
                    if !matches!(group.requirement, TargetRequirement::OwnGraveyard { .. })
                        || !ctx.has_capability("card.return.own_graveyard_to_owner_hand")
                        || !ctx.has_capability("quantity_expression.declared_effect_amount")
                        || !ctx.has_capability("resolution.effect.fixed_homogeneous_target_set")
                        || effect != &serde_json::json!({"op":"return_graveyard_targets_to_owner_hand",
                            "cards":"$targets","announced_target_count":true,
                            "maximum_targets":{"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1}})
                    {
                        return Err(err("invalid own graveyard X return"));
                    }
                    return Ok(Operation::ReturnAnnouncedGraveyardTargetsToHand);
                }
                if group.requirement != TargetRequirement::AnyTarget
                    || !ctx.has_capability("damage.batch.fixed_set")
                    || !ctx.has_capability("damage.source.stack_current_or_lki")
                {
                    return Err(err("uniform X damage requires a damageable group"));
                }
                let amount = if !up_to && effect == &serde_json::json!({"op":"damage_fixed_set",
                    "source":"$source","scaled_announced_target_damage_version":2,"amount":4})
                {
                    AmountExpr::Fixed(4)
                } else if up_to && ctx.has_capability("damage.batch.scaled_announced_x_each_target")
                    && ctx.has_capability("quantity_expression.declared_effect_amount")
                    && effect == &serde_json::json!({"op":"damage_fixed_set","source":"$source",
                        "scaled_announced_target_damage_version":1,
                        "amount":{"coefficient":5,"kind":"cast_x_effect_amount","schema_version":4}})
                {
                    AmountExpr::Adjusted {
                        expr: Box::new(AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
                        arithmetic: AmountArithmetic { multiplier: 5, offset: 0, divisor: None, rounding: None },
                    }
                } else {
                    return Err(err("unsupported X damage amount or cardinality"));
                };
                return Ok(Operation::AllocatedDamage {
                    allocation: AllocatedDamage::EachTarget { group: group.id, amount },
                });
            }
            "untap_targets" if map.contains_key("announced_target_count") => {
                return permanent_state::untap::lower_announced_tap_state(
                    ctx, effect, targets, target_groups,
                );
            }
            "schedule_turn_skip" | "tap_targets"
                if ctx.current_ability.is_some_and(control_stack_turns::skip::has_targeted_untap_skip_and_tap) =>
            {
                return control_stack_turns::skip::lower_targeted_untap_skip_and_tap(
                    ctx, effect, targets, target_groups,
                );
            }
            "tap_targets" if map.contains_key("announced_target_count") => {
                return permanent_state::tap::lower_announced_tap(ctx, map, targets, target_groups);
            }
            "return_graveyard_card_to_owner_hand" | "move_public_zone_set"
                if target_groups.iter().any(|group| matches!(&group.requirement,
                    TargetRequirement::OwnGraveyard { predicate, .. }
                        if predicate.target_predicate == Some(np_card_program::artifacts::object_predicate::TargetPredicateFilter::CurrentTurnBattlefieldArrival))) =>
            {
                return zone_moves::graveyard_return_gy_exact_ops::lower_recent_group(
                    ctx, effect, targets, target_groups,
                );
            }
            "shuffle_target_player_selected_graveyard" => {
                return zone_moves::put_graveyard_targets_in_library::lower_shuffle_target_player(
                    ctx, effect, targets, target_groups,
                );
            }
            "remove_all_counters" if ctx.current_ability
                .is_some_and(counters_tokens::has_optional_creature_counter_removal) =>
            {
                return counters_tokens::lower_optional_creature_counter_removal(
                    ctx, effect, targets, target_groups,
                );
            }
            "destroy_targets" if ctx.current_mode.is_some()
                && zone_moves::destruction_removal_sac::is_paid_modal_relic_destruction(effect) =>
            {
                return zone_moves::destruction_removal_sac::lower_paid_modal_relic_destruction(
                    ctx,effect,targets,target_groups,
                );
            }
            "exile_public_graveyard_targets" if ctx.current_mode.is_some()
                && zone_moves::announced_move::is_modal_twice_x_graveyard_exile(effect) =>
            {
                return zone_moves::announced_move::lower_modal_twice_x_graveyard_exile(
                    ctx, effect, targets, target_groups,
                );
            }
            "exile_public_graveyard_targets" if ctx.current_ability
                .and_then(zone_moves::graveyard_exile_results::outcome).is_some() =>
            {
                return zone_moves::graveyard_exile_results::lower(ctx, effect, targets, target_groups, derivatives);
            }
            "exile_public_graveyard_targets" if effect.pointer("/followup/outcome")
                .and_then(Value::as_str) == Some("drain_two_once") =>
            {
                return zone_moves::exile_gy_exact_ops::lower_same_graveyard_exile_with_drain(
                    ctx, effect, targets, target_groups,
                );
            }
            "exile_public_graveyard_targets" if !ctx.current_ability
                .is_some_and(zone_moves::announced_move::has_announced_target_move) => {
                let slots = crate::lowering::targets::same_owner_graveyard_exile_slots(
                    ctx, effect, targets, target_groups,
                )?;
                return Ok(Operation::ExileTargets { targets: slots });
            }
            "offer_optional_effect" => {
                if let Some(op) = zone_moves::bounce_bounce_multi::try_lower_optional_group_bounce(
                    ctx, map, targets, target_groups, derivatives,
                )? {
                    return Ok(op);
                }
            }
            "return_permanent_targets_to_owner_hand" | "exile_permanent_targets"
            | "exile_public_graveyard_targets" | "reanimate_targets"
                if ctx.current_ability.is_some_and(|ability| zone_moves::announced_move::has_announced_target_move(ability)
                    || zone_moves::announced_move::is_activated_creature_return(ability)) =>
            {
                return zone_moves::announced_move::lower(ctx, effect, targets, target_groups);
            }
            "return_permanent_targets_to_owner_hand" => {
                return crate::lowering::instructions::zone_moves::bounce_bounce_multi::lower_return_permanent_targets_with_group(
                    ctx,
                    map,
                    targets,
                    target_groups,
                    derivatives,
                );
            }
            "creature_power_damage"
                if map.get("source").and_then(Value::as_object).and_then(|source| str_field(source, "kind")) == Some("source_attachment") =>
            {
                return damage_life::lower_enchanted_fight(ctx, map, targets, target_groups);
            }
            "apply_source_characteristics_until_end_of_turn"
                if map.contains_key("subtype_set_result") =>
            {
                return modifiers_keywords::lower_creature_subtype_set(ctx, map, targets, target_groups);
            }
            "apply_source_characteristics_until_end_of_turn"
                if modifiers_keywords::stat_changes_modify_multi::has_announced_fixed_modifier(effect) =>
            {
                return modifiers_keywords::stat_changes_modify_multi::lower_announced_fixed_modifier(
                    ctx, effect, targets, target_groups,
                );
            }
            "apply_source_characteristics_until_end_of_turn"
                if map.get("until_controller_next_turn").and_then(Value::as_bool) == Some(true)
                    && targets.is_empty() =>
            {
                if map.get("schema_version").and_then(Value::as_u64) == Some(6) {
                    return modifiers_keywords::lower_optional_creature_next_turn(ctx, map, target_groups);
                }
                return modifiers_keywords::stat_changes_modifiers_pump::lower_optional_artifact_animation(
                    ctx, map, target_groups,
                );
            }
            "apply_source_characteristics_until_end_of_turn"
                if str_field(map, "cards") == Some("$targets") =>
            {
                if map.contains_key("color_mode") {
                    return modifiers_keywords::lower_target_group_color(ctx, map, targets, target_groups);
                }
                if map.get("maximum_targets").and_then(Value::as_u64) == Some(7) {
                    return modifiers_keywords::stat_changes_modify_multi::lower_targeted_attack_flying(
                        ctx, map, targets, target_groups,
                    );
                }
                return crate::lowering::instructions::modifiers_keywords::stat_changes_modify_multi::lower_multi_target_modifier_with_group(
                    map,
                    targets,
                    target_groups,
                    ctx.schema_version,
                );
            }
            "grant_declaration_restriction_until_end_of_turn"
                if targets.is_empty() && str_field(map, "cards") == Some("$targets") =>
            {
                let [group] = target_groups else {
                    return Err(err("group block restriction requires one creature group"));
                };
                let TargetCount::Range { minimum: 0, maximum: maximum @ (2 | 3) } = group.count else {
                    return Err(err("expected one bounded optional creature group"));
                };
                if ctx.schema_version < 6 || ctx.current_instruction_index != Some(1)
                    || !super::context::is_spell_source(ctx)
                    || group.id.0 != 0 || group.division.is_some() || group.division_spec.is_some()
                    || !crate::lowering::targets::is_creature_target_list(std::slice::from_ref(&group.requirement))
                    || !ctx.has_capability("continuous.resolution.declaration_rules_until_end_of_turn")
                    || !ctx.has_capability("damage.batch.fixed_target_roles")
                    || effect != &serde_json::json!({"op":"grant_declaration_restriction_until_end_of_turn",
                        "cards":"$targets","restriction":"cant_block"})
                    || !ctx.current_ability.is_some_and(|ab| matches!(ab.effects.as_slice(),
                        [first, second] if second == effect && first == &serde_json::json!({
                            "op":"damage_fixed_set","source":"$source","amount":maximum,
                            "fixed_target_role_damage":{"amounts":[1],"maximums":[maximum],
                                "minimums":[0],"schema_version":2}
                        })))
                {
                    return Err(err("block restriction requires the same optional fixed damage group"));
                }
                return Ok(Operation::ProhibitDamageGroupBlocking);
            }
            "tap_targets" if targets.is_empty() => {
                let [group] = target_groups else {
                    return Err(err("tap_targets requires one declared group"));
                };
                if let Some(op) = counters_tokens::sets::lower_entry_tap_then_stun(ctx, effect, group)? {
                    return Ok(op);
                }
                if ctx.schema_version < 6
                    || !matches!(group.count, TargetCount::UpTo(2)
                        | TargetCount::Range { minimum: 0 | 1, maximum: 2 })
                    || group.division.is_some()
                    || group.division_spec.is_some()
                    || !group.requirement.is_battlefield_object()
                    || !ctx.current_ability.is_some_and(|ab| super::tap_then_stun_group(&ab.effects))
                    || effect != &serde_json::json!({"op":"tap_targets","cards":"$targets","maximum_targets":2})
                {
                    return Err(err("unsupported declared tap target group"));
                }
                return Ok(Operation::SetAnnouncedTargetsTapped { tapped: true });
            }
            "create_token" if map.get("quantity").and_then(|raw| raw.get("kind"))
                .and_then(Value::as_str) == Some("selected_opponent_creature_count") =>
            {
                return counters_tokens::lower_announced_opponent_count_tokens(
                    ctx, map, targets, target_groups, derivatives,
                );
            }
            "put_counters_on_grouped_targets" => {
                return counters_tokens::sets::lower_typed_counter_groups(ctx, effect, targets, target_groups);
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
            "draw_each_player" if ctx.current_ability
                .is_some_and(crate::lowering::choose_option::selected_players::uses_announced_players) =>
            {
                return crate::lowering::choose_option::selected_players::lower_whole_hand_then_fixed_draw(
                    ctx, map, targets,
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
            "damage" | "destroy" | "draw"
                if targets.is_empty()
                    && (op != "draw"
                        || (map.get("count").is_some_and(Value::is_object)
                            && str_field(map, "player").is_some_and(|s| s.starts_with("$target.")))
                        || str_field(map, "player").is_some_and(|s| s.starts_with("$target_group."))) =>
            {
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

fn lower_hand_shuffle(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use library_hand::selection_hand_inspection::{
        HandLibraryRedrawPlacement, HandLibraryRedrawScope, HandLibraryRedrawSelection,
        validate_hand_library_redraw,
    };
    let spec = validate_hand_library_redraw(map, ctx.schema_version)?;
    let ability = ctx.current_ability.ok_or_else(|| err("hand shuffle needs an enclosing ability"))?;
    if !targets.is_empty()
        || ability.target_schema.is_some()
        || ability.effects.len() != 1
        || ability.effects[0].as_object() != Some(map)
        || !ability.coverage.iter().any(|tag| tag == "hand-library-redraw")
        || !["zone.hand.library_redraw", "zone.change.destination_replacement",
             "zone.draw.library_to_hand"].iter().all(|cap| ability.has_capability(cap))
    {
        return Err(err("hand shuffle requires its complete untargeted single-effect authority"));
    }
    if spec.placement == HandLibraryRedrawPlacement::Bottom {
        let (all, event_player, draw_offset) = match (
            spec.scope, spec.selection, spec.draw_offset, ability.event.as_str(), ability.active_zone.as_str(),
        ) {
            (HandLibraryRedrawScope::Controller, HandLibraryRedrawSelection::Any, 1, "resolve", "stack") =>
                (false, false, 1),
            (HandLibraryRedrawScope::Controller, HandLibraryRedrawSelection::All, 0, "spell.cast", "battlefield")
                if ability.has_capability("trigger.event.normalized_spell_cast")
                    && ability.has_capability("trigger.placement.apnap")
                    && ability.event_condition.as_ref() == Some(&serde_json::json!({
                        "field":"controller","op":"eq","value":"$source.controller"
                    })) => (true, false, 0),
            (HandLibraryRedrawScope::EventPlayer, HandLibraryRedrawSelection::All, 0, "step.begin", "battlefield")
                if ability.has_capability("trigger.event.scheduled_player_result")
                    && ability.has_capability("trigger.placement.apnap")
                    && ability.event_condition.as_ref() == Some(&serde_json::json!({
                        "all":[{"field":"step","op":"eq","value":"draw"}]
                    })) => (true, true, 0),
            _ => return Err(err("unsupported ordered hand redraw scope or event binding")),
        };
        return Ok(Operation::SelectFromHand {
            instruction: np_card_program::artifacts::HandSelection::BottomThenDraw {
                all, event_player, draw_offset,
            },
        });
    }
    if spec.placement == HandLibraryRedrawPlacement::Shuffle
        && spec.scope == HandLibraryRedrawScope::Controller
        && spec.selection == HandLibraryRedrawSelection::Any && spec.draw_offset == 0
        && ability.event == "activate" && ability.active_zone == "battlefield"
        && ability.has_capability("activation.source_zone_change.fixed")
        && ability.cost_schema.as_ref().and_then(|cost| cost.get("sacrifice_source")) == Some(&Value::Bool(true))
    {
        return Ok(Operation::SelectFromHand {
            instruction: np_card_program::artifacts::HandSelection::ShuffleSelectedThenDraw,
        });
    }
    if spec.placement != HandLibraryRedrawPlacement::Shuffle
        || spec.selection != HandLibraryRedrawSelection::All
        || spec.draw_offset != 0
    {
        return Err(err(spec.missing_operation_diagnostic()));
    }
    let all_players = match (spec.scope, ability.event.as_str(), ability.active_zone.as_str()) {
        (HandLibraryRedrawScope::Controller, "permanent.enter.self" | "creature.dies.self", "battlefield")
            if ability.has_capability("trigger.event.normalized_zone_change")
                && ability.has_capability("trigger.placement.apnap") => false,
        (HandLibraryRedrawScope::AllPlayers, "resolve", "stack") => true,
        (HandLibraryRedrawScope::AllPlayers, "activate", "battlefield")
            if ability.has_capability("activation.source_zone_change.fixed") => true,
        _ => return Err(err("unsupported hand shuffle scope or event binding")),
    };
    Ok(Operation::ShuffleHandThenDraw { all_players })
}

#[test]
fn bounded_counter_groups_preserve_optional_counts_and_distinct_roles() {
    use crate::lowering::input::{AbilityIR,CardProgram,CardRecord};
    use serde_json::json;
    let record=CardRecord::default();
    let program=CardProgram::default();
    let base=LoweringContext::new(&record,&program,6);
    // Captured target and effect nodes from Zimone, Paradox Sculptor and Nesting Grounds.
    for (schema, effect, expected) in [
        (json!({"categories":["permanent"],"controller_relation":"you","types_any":["artifact","creature"],
            "up_to":2,"zones":["battlefield"]}),
            json!({"cards":"$targets","maximum_targets":2,"op":"double_counters_on_targets",
                "schema_version":1,"source":"$source"}),
            Operation::DoubleCountersOnTargets{targets:vec![],kind:None,announced_target_count:true}),
        (json!({"globally_distinct":true,"groups":[
            {"categories":["permanent"],"controller_relation":"you","count":1,"id":"donor","zones":["battlefield"]},
            {"categories":["permanent"],"count":1,"id":"recipient","zones":["battlefield"]}]}),
            json!({"op":"move_fixed_counter","form":"chosen_permanent_targets","from_ref":"$target.0",
                "to_ref":"$target.1","player":"$controller","schema_version":2}),
            Operation::MoveCounters{from:Some(0),to:Some(1),kind:None,count:Some(1),optional:false}),
    ] {
        let ab=AbilityIR {
            event:"activate".into(),active_zone:"battlefield".into(),effects:vec![effect.clone()],
            target_schema:Some(schema.clone()), capability_dependencies:[
                "target.revalidate_resolution","counter.producer.all_kind_doubling",
                "counter.placement.quantity_replacement","counter.producer.chosen_movement",
                "counter.producer.fixed_movement","counter.producer.fixed_effect",
            ].map(str::to_owned).to_vec(),..Default::default()
        };
        let mut ctx=base.for_instruction(0);
        ctx.current_ability=Some(&ab);
        let mut groups=crate::lowering::targets::lower_target_groups(&ctx,&schema).unwrap();
        let lower=|groups:&[TargetGroup]| lower_instruction_with_groups(&ctx,&effect,&[],groups,&mut vec![]);
        assert_eq!(lower(&groups).unwrap(),expected);
        if schema.get("up_to").is_some() {
            assert_eq!(groups[0].count, TargetCount::up_to(2));
        } else {
            assert_eq!(groups.len(), 2);
            assert!(groups.iter().all(|group| group.globally_distinct));
        }
        groups[0].count=TargetCount::Fixed(2);
        assert!(lower(&groups).is_err());
    }
}

#[test]
fn selected_counter_target_count_preserves_any_number_reflexive_group() {
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;

    let record = CardRecord::default();
    let program = CardProgram::default();
    let schema = json!({"categories":["permanent"], "controller_relation":"you",
        "count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"},
        "zones":["battlefield"]});
    let mut effect = json!({"op":"double_counters_on_targets", "announced_target_count":true,
        "cards":"$targets", "maximum_targets":{"kind":"selected_target_count","schema_version":1},
        "schema_version":1, "source":"$source"});
    let ability = AbilityIR {
        event: "creature.attacks".into(),
        active_zone: "battlefield".into(),
        target_schema: Some(schema.clone()),
        capability_dependencies: ["counter.producer.all_kind_doubling", "target.cardinality.any_number",
            "target.revalidate_resolution"].map(str::to_owned).to_vec(),
        ..Default::default()
    };
    let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
    ctx.current_ability = Some(&ability);
    let groups = crate::lowering::targets::lower_target_groups(&ctx, &schema).unwrap();
    assert_eq!(groups[0].count, TargetCount::AnyNumber { minimum: 0 });
    let lower = |effect: &Value| lower_instruction_with_groups(&ctx, effect, &[], &groups, &mut vec![]);
    assert_eq!(lower(&effect).unwrap(), Operation::DoubleCountersOnTargets {
        targets: vec![], kind: None, announced_target_count: true,
    });
    effect["maximum_targets"]["schema_version"] = json!(2);
    assert!(lower(&effect).is_err());
}

#[test]
fn ordered_hand_redraw_dispatch_preserves_player_and_order_authority() {
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use np_card_program::artifacts::HandSelection;
    use serde_json::json;

    let record = CardRecord::default();
    let program = CardProgram::default();
    for (event, zone, scope, player, selection, offset, condition) in [
        ("resolve","stack","controller","$controller","any", 1, None),
        ("spell.cast","battlefield","controller","$controller","all", 0,
            Some(json!({"field":"controller","op":"eq","value":"$source.controller"}))),
        ("step.begin","battlefield","event_player","$context.player","all", 0,
            Some(json!({"all":[{"field":"step","op":"eq","value":"draw"}]}))),
    ] {
        let mut ability = AbilityIR {
            event: event.into(), active_zone: zone.into(), event_condition: condition,
            effects: vec![json!({"op":"hand_library_redraw","actor":"$controller","player":player,
                "redraw":{"schema_version":1,"scope":scope,"selection":selection,
                    "placement":"bottom","draw_offset":offset}
            })],
            coverage: vec!["hand-library-redraw".into()],
            capability_dependencies: [
                "zone.hand.library_redraw","zone.change.destination_replacement","zone.draw.library_to_hand",
                "trigger.event.normalized_spell_cast","trigger.event.scheduled_player_result","trigger.placement.apnap",
            ].map(str::to_owned).to_vec(),
            ..Default::default()
        };
        let lower = |ability: &AbilityIR, version| {
            let mut ctx = LoweringContext::new(&record, &program, version);
            ctx.current_ability = Some(ability);
            lower_instruction(&ctx, &ability.effects[0], &[])
        };
        assert_eq!(lower(&ability, 6).unwrap(), Operation::SelectFromHand {
            instruction: HandSelection::BottomThenDraw {
                all: selection == "all", event_player: scope == "event_player", draw_offset: offset,
            },
        });
        assert!(lower(&ability, 5).is_err());
        ability.effects[0]["redraw"]["draw_offset"] = json!(2);
        assert!(lower(&ability, 6).is_err());
    }
}

#[test]
fn expend_source_leaves_bind_only_the_existing_exact_payment_trigger() {
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;
    use np_card_program::artifacts::instruction::CounterKind;

    let record = CardRecord::default();
    let program = CardProgram::default();
    for (effect, caps) in [
        (json!({"amount":1,"card":"$source.zone_object","counter":"+1/+1","op":"place_counters","source":"$source"}),
            &["counter.producer.fixed_effect","counter.producer.fixed_event_trigger","counter.producer.fixed_public_source_event"][..]),
        (json!({"amount":2,"op":"damage_each_opponent","source":"$source"}),
            &["damage.amount.positive","damage.result.player_life","damage.source.stack_current_or_lki","trigger.effect.fixed_event"][..]),
    ] {
        let mut ability = AbilityIR {
            event: "spell.mana_paid".into(), active_zone: "battlefield".into(),
            coverage: vec!["current_ability_fragment_required".into()],
            capability_dependencies: caps.iter().copied().chain(std::iter::once("trigger.event.expend"))
                .map(str::to_owned).collect(),
            event_condition: Some(json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"mana_before","op":"lt","value":4},
                {"field":"mana_after","op":"gte","value":4}
            ]})),
            effects: vec![effect], ..Default::default()
        };
        let lower = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(ability);
            lower_instruction(&ctx, &ability.effects[0], &[])
        };
        match lower(&ability).unwrap() {
            Operation::AddSourceCounters { kind: CounterKind::PlusOnePlusOne, count: 1 }
            | Operation::DamageBatch { .. } => {}
            other => panic!("wrong Expend resolution: {other:?}"),
        }
        let mut malformed = ability.clone();
        malformed.event_condition.as_mut().unwrap()["all"][2]["value"] = json!(5);
        assert!(lower(&malformed).is_err());
        ability.effects[0]["source"] = json!("$context.card");
        assert!(lower(&ability).is_err());
    }
}

#[test]
fn hand_shuffle_dispatch_checks_scope_and_redraw_contract() {
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;

    let record = CardRecord::default();
    let program = CardProgram::default();
    for (event, zone, scope) in [
        ("permanent.enter.self", "battlefield", "controller"),
        ("creature.dies.self", "battlefield", "controller"),
        ("resolve", "stack", "all_players"),
        ("activate", "battlefield", "all_players"),
    ] {
        let node = json!({
            "op":"hand_library_redraw", "actor":"$controller", "player":"$controller",
            "redraw":{"schema_version":1,"scope":scope,"selection":"all","placement":"shuffle","draw_offset":0}
        });
        let mut ability = AbilityIR {
            event:event.into(), active_zone:zone.into(), effects:vec![node.clone()],
            coverage:vec!["hand-library-redraw".into()],
            capability_dependencies: vec![
                "zone.hand.library_redraw".into(), "zone.change.destination_replacement".into(),
                "trigger.event.normalized_zone_change".into(), "trigger.placement.apnap".into(),
                "activation.source_zone_change.fixed".into(), "zone.draw.library_to_hand".into(),
            ],
            ..Default::default()
        };
        let lower = |ability: &AbilityIR, version| {
            let mut ctx = LoweringContext::new(&record, &program, version);
            ctx.current_ability = Some(ability);
            lower_instruction(&ctx, &ability.effects[0], &[])
        };
        assert!(matches!(lower(&ability, 6).unwrap(), Operation::ShuffleHandThenDraw { all_players }
            if all_players == (scope == "all_players")));
        assert!(lower(&ability, 5).is_err());
        for (key, value) in [("draw_offset", json!(1)), ("selection", json!("any")),
                             ("placement", json!("bottom")), ("extra", json!(false))] {
            ability.effects[0] = node.clone();
            ability.effects[0]["redraw"][key] = value;
            assert!(lower(&ability, 6).is_err());
        }
        ability.effects = vec![node.clone(), node.clone()];
        assert!(lower(&ability, 6).is_err());
        ability.effects = vec![node];
        ability.capability_dependencies.pop();
        assert!(lower(&ability, 6).is_err());
    }
}

fn lower_spell_ascend(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let ability = ctx.current_ability.ok_or_else(|| err("ascend requires a spell"))?;
    let [ascend, branch] = ability.effects.as_slice() else {
        return Err(err("spell ascend requires a following blessing branch"));
    };
    if ctx.schema_version < 6
        || ability.event != "resolve" || ability.active_zone != "stack"
        || ctx.current_instruction_index != Some(0) || ctx.instruction_child_depth != 0
        || !targets.is_empty() || ability.target_schema.is_some()
        || !ability.has_capability("player.designation.citys_blessing")
        || !ability.has_capability("resolution.effect.public_condition")
        || !ability.has_capability("resolution.effect.fixed_public_self_replacement")
        || ascend.as_object() != Some(map)
        || ascend != &serde_json::json!({"op":"ascend","player":"$controller"})
        || branch.get("op").and_then(Value::as_str) != Some("apply_if_public_condition")
        || branch.get("schema_version") != Some(&serde_json::json!(3))
        || branch.get("condition") != Some(&serde_json::json!({
            "kind":"controller_has_citys_blessing", "amount":null,
            "schema_version":1, "counter_name":null
        }))
    {
        return Err(err("ascend requires the v6 controller-only spell and blessing condition"));
    }
    Ok(Operation::SpellAscend)
}

#[test]
fn spell_ascend_requires_bound_controller_and_blessing_branch() {
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;
    let record = CardRecord::default();
    let program = CardProgram::default();
    let mut ability = AbilityIR {
        event: "resolve".into(), active_zone: "stack".into(),
        capability_dependencies: vec![
            "player.designation.citys_blessing".into(),
            "resolution.effect.public_condition".into(),
            "resolution.effect.fixed_public_self_replacement".into(),
        ],
        effects: vec![
            json!({"op":"ascend", "player":"$controller"}),
            json!({"op":"apply_if_public_condition","schema_version":3,"player":"$controller",
                "condition":{"kind":"controller_has_citys_blessing","counter_name":null,
                             "amount":null,"schema_version":1},
                "effects":[{"op":"draw","count":3,"private":true,"player":"$controller"}],
                "otherwise_effects":[{"op":"draw","count":2,"private":true,"player":"$controller"}]}),
        ],
        ..Default::default()
    };
    let run = |a: &AbilityIR, version| {
        let mut ctx = LoweringContext::new(&record, &program, version);
        ctx.current_ability = Some(a);
        ctx.current_instruction_index = Some(0);
        lower_instruction(&ctx, &a.effects[0], &[])
    };
    assert_eq!(run(&ability, 6).unwrap(), Operation::SpellAscend);
    assert!(run(&ability, 5).is_err());
    ability.effects[0]["player"] = json!("$target.0");
    assert!(run(&ability, 6).is_err());
    ability.effects[0]["player"] = json!("$controller");
    ability.effects[1]["condition"]["kind"] = json!("controller_turn");
    assert!(run(&ability, 6).is_err());
    ability.effects[1]["condition"]["kind"] = json!("controller_has_citys_blessing");
    ability.capability_dependencies.clear();
    assert!(run(&ability, 6).is_err());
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

fn lower_mill_return_or_counter(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::{CardType, LibraryInstruction, MillFollowup, MillPlayer};
    let ability = ctx.current_ability.ok_or_else(|| err("entry mill requires its ability"))?;
    let code = map.get("etb_mill_return_type_or_counter")
        .and_then(|body| body.get("card_type")).and_then(Value::as_str);
    let card_type = match code {
        Some("land") => CardType::Land,
        Some("artifact") => CardType::Artifact,
        Some("creature") => CardType::Creature,
        _ => return Err(err("unsupported milled card type")),
    };
    let expected = serde_json::json!({
        "op":"etb_mill_return_type_or_counter", "etb_mill_return_type_or_counter_version":1,
        "etb_mill_return_type_or_counter": {
            "controller":"$controller","card_type":code,"mill_count":3,
            "counter_amount":1, "counter_name":"+1/+1", "selected_destination":"hand"
        }
    });
    if ctx.schema_version < 6 || ability.event != "permanent.enter.self"
        || ability.active_zone != "battlefield" || ability.target_schema.is_some()
        || !targets.is_empty() || expected.as_object() != Some(map)
        || ability.effects.as_slice() != std::slice::from_ref(&expected)
        || !["zone.mill.fixed","zone.mill.committed_public_cards","counter.producer.fixed_effect",
             "zone.change.destination_replacement"].iter().all(|cap| ability.has_capability(cap))
    {
        return Err(err("entry mill must bind the exact controller and optional return or counter"));
    }
    Ok(Operation::Library { instruction: LibraryInstruction::MillAndFollowup {
        count: 3, player: MillPlayer::Controller,
        followup: MillFollowup::ReturnOneOrSourceCounter { card_type },
    }})
}

#[test]
fn mill_return_or_counter_binds_type_source_and_count() {
    use crate::lowering::input::{AbilityIR, CardRecord, CardProgram};
    use serde_json::json;
    let record = CardRecord::default();
    let program = CardProgram::default();
    for kind in ["land", "artifact", "creature"] {
        let mut ability = AbilityIR {
            event:"permanent.enter.self".into(), active_zone:"battlefield".into(),
            capability_dependencies:vec!["zone.mill.fixed".into(),"zone.mill.committed_public_cards".into(),
                "counter.producer.fixed_effect".into(),"zone.change.destination_replacement".into()],
            effects:vec![json!({"op":"etb_mill_return_type_or_counter",
                "etb_mill_return_type_or_counter_version":1,"etb_mill_return_type_or_counter":{
                    "controller":"$controller","card_type":kind,"mill_count":3,"counter_amount":1,
                    "counter_name":"+1/+1","selected_destination":"hand"}})],
            ..Default::default()
        };
        let run = |a: &AbilityIR, version| {
            let mut ctx = LoweringContext::new(&record,&program,version);
            ctx.current_ability = Some(a);
            lower_instruction(&ctx,&a.effects[0],&[])
        };
        assert!(matches!(run(&ability,6).unwrap(),Operation::Library { .. }));
        assert!(run(&ability,5).is_err());
        ability.effects[0]["etb_mill_return_type_or_counter"]["counter_amount"] = json!(2);
        assert!(run(&ability,6).is_err());
        ability.effects[0]["etb_mill_return_type_or_counter"]["counter_amount"] = json!(1);
        ability.capability_dependencies.pop();
        assert!(run(&ability,6).is_err());
    }
}

fn lower_prepare_source(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !targets.is_empty() {
        let after_creation = ctx.schema_version >= 6 && matches!(targets,[TargetRequirement::Player])
            && ctx.current_instruction_index == Some(1) && ctx.has_instruction_children()
            && ctx.current_ability.is_some_and(|ab| {
                ab.event == "permanent.enter.self" && ab.active_zone == "battlefield"
                    && ab.effects.len() == 2 && ab.has_capability("card.preparation.source_result")
                    && ab.has_capability("condition.player.opponent_greater_metric")
                    && ab.effects[0]["op"] == "create_token" && ab.effects[0]["target"] == "$target.0"
                    && ab.effects[1]["op"] == "apply_if_public_condition"
                    && ab.effects[1]["condition"]["fact"] == "opponent_has_greater_metric"
                    && ab.effects[1]["condition"]["fact_parameter"] == "creature_count"
                    && ab.effects[1]["effects"] == serde_json::json!([map])
            });
        if !after_creation {
            return Err(err("prepare_source does not accept targets"));
        }
    }
    let effect = Value::Object(map.clone());
    match super::layouts_extra::lower_prepare_source_operation(ctx, &effect)? {
        Some(op) => Ok(op),
        None => Err(err("prepare_source requires schema version 6+")),
    }
}

fn lower_fixed_hand_putback(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::HandSelection;
    let ability = ctx.current_ability.ok_or_else(|| err("hand putback lacks its ability"))?;
    let [draw, put] = ability.effects.as_slice() else {
        return Err(err("hand putback requires exactly one preceding draw"));
    };
    let placement = map.get("putback").and_then(|p| p.get("placement")).and_then(Value::as_str);
    let (count, draw_count, shuffle) = match (placement,ability.event.as_str(),ability.active_zone.as_str()) {
        (Some("bottom"),"resolve","stack") => (1,3,false),
        (Some("either"),"resolve","stack") => (2,3,false),
        (Some("bottom"),"permanent.enter.self","battlefield") => (2,2,false),
        (Some("shuffle"),"resolve","stack") if ability.has_capability("library.shuffle.fixed_controller") =>
            (1,2,true),
        _ => return Err(err("unrepresented hand putback placement or scope")),
    };
    if ctx.schema_version < 6 || !targets.is_empty() || ability.target_schema.is_some()
        || ctx.current_instruction_index != Some(1) || ctx.instruction_child_depth != 0
        || !["library.order.fixed_hand_putback","zone.change.destination_replacement",
            "zone.draw.library_to_hand"].iter().all(|cap| ability.has_capability(cap))
        || draw != &serde_json::json!({"op":"draw","count":draw_count,"player":"$controller","private":true})
        || put.as_object() != Some(map)
        || put != &serde_json::json!({"op":"fixed_hand_putback","player":"$controller",
            "putback":{"count":count,"placement":placement,"schema_version":1}})
    {
        return Err(err("hand putback requires the exact draw and private return contract"));
    }
    let putback = Operation::SelectFromHand {
        instruction: HandSelection::PutCardBack { count, shuffle },
    };
    if placement == Some("either") {
        return Ok(Operation::ChooseOption {
            player:np_card_program::artifacts::RecipientRef::Controller,
            target:None,
            options:vec![vec![Operation::SelectFromHand {
                instruction:HandSelection::PutCardToLibraryTop { count },
            }], vec![putback]],
        });
    }
    Ok(putback)
}

#[test]
fn fixed_hand_putback_keeps_exact_draw_and_destination() {
    use crate::lowering::input::{AbilityIR, CardRecord, CardProgram};
    use serde_json::json;
    let record = CardRecord::default();
    let program = CardProgram::default();
    for (placement, count, draw, event, zone) in [
        ("bottom",1,3,"resolve","stack"), ("bottom",2,2,"permanent.enter.self","battlefield"),
        ("shuffle",1,2,"resolve","stack"), ("either",2,3,"resolve","stack")
    ] {
        let mut a = AbilityIR {
            event:event.into(),active_zone:zone.into(),
            capability_dependencies:vec!["library.order.fixed_hand_putback".into(),
                "zone.change.destination_replacement".into(),"zone.draw.library_to_hand".into(),
                "library.shuffle.fixed_controller".into()],
            effects:vec![json!({"op":"draw","player":"$controller","private":true,"count":draw}),
                json!({"op":"fixed_hand_putback","player":"$controller",
                    "putback":{"count":count,"placement":placement,"schema_version":1}})],
            ..Default::default()
        };
        let run = |a:&AbilityIR| {
            let mut ctx = LoweringContext::new(&record,&program,6);
            ctx.current_ability = Some(a);
            ctx.current_instruction_index = Some(1);
            lower_instruction(&ctx,&a.effects[1],&[])
        };
        if placement == "either" {
            assert!(matches!(run(&a).unwrap(),Operation::ChooseOption { options, .. } if options.len()==2));
        } else {
            assert!(matches!(run(&a).unwrap(),Operation::SelectFromHand { .. }));
        }
        a.effects[1]["putback"]["placement"] = json!("invalid");
        assert!(run(&a).is_err());
        a.effects[1]["putback"]["placement"] = json!(placement);
        a.effects[0]["private"] = json!(false);
        assert!(run(&a).is_err());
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

fn lower_next_uncounterable(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::instruction::NextUncounterableScope;
    let ability = ctx.current_ability.ok_or_else(|| err("next spell needs its ability"))?;
    let tag = map.get("scope").and_then(Value::as_str);
    let next = serde_json::json!({"op":"next_spell_uncounterable","schema_version":1,
        "player":"$controller","scope":tag});
    if ctx.schema_version < 6 || !targets.is_empty() || ability.target_schema.is_some()
        || ctx.current_instruction_index != Some(0) || ctx.instruction_child_depth != 0
        || !ability.has_capability("stack.counter.prohibition.next_cast")
        || next.as_object() != Some(map) || ability.effects.first() != Some(&next)
    {
        return Err(err("next spell requires an exact controller grant"));
    }
    let scope = match (tag, ability.event.as_str(), ability.active_zone.as_str()) {
        (Some("any"), "activate", "battlefield") if ability.effects.len() == 1 =>
            NextUncounterableScope::Any,
        (Some(kind @ ("creature" | "instant_or_sorcery")), "resolve", "stack")
            if ability.has_capability("zone.draw.library_to_hand") && ability.effects.len() == 2
                && ability.effects[1] == serde_json::json!({
                    "op":"draw", "count":1, "player":"$controller", "private":true
                }) => {
            if kind == "creature" { NextUncounterableScope::Creature }
            else { NextUncounterableScope::InstantOrSorcery }
        }
        _ => return Err(err("unexpected next-spell scope or follow-up")),
    };
    Ok(Operation::GrantNextUncounterable { scope })
}

#[test]
fn next_spell_uncounterable_checks_scope_and_followup() {
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;
    let record = CardRecord::default();
    let program = CardProgram::default();
    for scope in ["any","creature","instant_or_sorcery"] {
        let mut a = AbilityIR {
            event: if scope=="any" { "activate".into() } else { "resolve".into() },
            active_zone: if scope=="any" { "battlefield".into() } else { "stack".into() },
            effects:vec![json!({"op":"next_spell_uncounterable","scope":scope,
                "player":"$controller","schema_version":1})],
            capability_dependencies:vec!["stack.counter.prohibition.next_cast".into(),
                "zone.draw.library_to_hand".into()],
            ..Default::default()
        };
        if scope != "any" {
            a.effects.push(json!({"op":"draw","count":1,"player":"$controller","private":true}));
        }
        let run = |a: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record,&program,6);
            ctx.current_ability = Some(a);
            ctx.current_instruction_index = Some(0);
            lower_instruction(&ctx,&a.effects[0],&[])
        };
        assert!(matches!(run(&a).unwrap(),Operation::GrantNextUncounterable { .. }));
        a.effects[0]["scope"] = json!("artifact");
        assert!(run(&a).is_err());
        a.effects[0]["scope"] = json!(scope);
        a.effects.push(json!({"op":"draw"}));
        assert!(run(&a).is_err());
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

fn lower_recruit(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::HandSelection;
    use np_card_program::artifacts::instruction_path::InstructionBranch;
    let ability = ctx.current_ability.ok_or_else(|| err("recruit requires an enclosing trigger"))?;
    let version = match ability.event.as_str() {
        "permanent.enter.self" if ability.has_capability("trigger.event.normalized_zone_change") => 1,
        "spell.cast" if ability.has_capability("hand.recruit.opposing_qualified_cast")
            && ability.has_capability("trigger.event.qualified_spell_ordinal")
            && ability.has_capability("trigger.event.normalized_spell_cast") => 2,
        _ => return Err(err("recruit requires a verified self entry or qualified cast trigger")),
    };
    let expected = serde_json::json!({"op":"recruit","player":"$controller","version":version});
    if ctx.schema_version < 6 || ability.active_zone != "battlefield"
        || ctx.current_instruction_index != Some(0) || ctx.has_instruction_children()
        || !ability.has_capability("hand.recruit.fixed_controller")
        || !ability.has_capability("trigger.placement.apnap")
        || !targets.is_empty() || ability.target_schema.is_some()
        || ability.effects.as_slice() != std::slice::from_ref(&expected) || expected.as_object() != Some(map)
    {
        return Err(err("recruit must be the sole controller effect"));
    }
    let token_ctx = ctx.with_instruction_child(InstructionBranch::Sequence, 1);
    let def = super::tokens::recruit_soldier(&token_ctx)?;
    let token = super::tokens::register_token(derivatives, def);
    Ok(Operation::Sequence { body:vec![
        Operation::Draw { amount:1 },
        Operation::SelectFromHand { instruction: HandSelection::RecruitDiscard { token } },
    ]})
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

fn lower_prepare_target_adapter(
    ctx: &LoweringContext<'_>,
    map: &serde_json::Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    super::layouts_extra::preparation::lower_prepare_target(
        ctx,
        map,
        targets,
        derivatives,
        super::targets::lower_targets,
    )
}
