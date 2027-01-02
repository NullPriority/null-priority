//! Thin adapter forwarding `instructions::library_hand::*` into
//! `np-lower-inst-lib-search` and `np-lower-inst-lib-select`.

use np_card_program::artifacts::action_targets::{TargetGroup, TargetRequirement};
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::TokenDefinition;
use serde_json::{Map, Value};

use super::super::context::{LoweringContext, LoweringResult, err};

const TOKEN_CALLBACKS: np_lower_inst_lib_select::TokenCallbacks =
    np_lower_inst_lib_select::TokenCallbacks {
        lower_predefined_treasure_token: super::super::tokens::lower_predefined_treasure_token,
        lower_fixed_token: super::super::tokens::lower_fixed_token,
    };

const TOP_ORDER_HELPERS: np_lower_inst_lib_select::TopOrderHelperCallbacks =
    np_lower_inst_lib_select::TopOrderHelperCallbacks {
        require_library_event_zone: np_lower_inst_lib_search::top_order::require_library_event_zone,
        parse_count_or_dynamic_gap: np_lower_inst_lib_search::top_order::parse_count_or_dynamic_gap,
        require_exact_keys: np_lower_inst_lib_search::top_order::require_exact_keys,
    };

const ACTIVATION_CALLBACKS: np_lower_inst_lib_select::ActivationCallbacks =
    np_lower_inst_lib_select::ActivationCallbacks {
        matches_printed_legacy_activation:
            super::super::activations::matches_printed_legacy_activation,
        printed_activation_line: super::super::activations::printed_activation_line,
    };

const MILL_SEARCH_CALLBACKS: np_lower_inst_lib_select::MillSearchCallbacks =
    np_lower_inst_lib_select::MillSearchCallbacks {
        lower_tap_subject_mill: np_lower_inst_lib_search::mill::lower_tap_subject_mill,
        lower_blocked_defending_mill: np_lower_inst_lib_search::mill::lower_blocked_defending_mill,
        lower_enter_or_attack_land_return: |ctx, map, targets| {
            np_lower_inst_lib_search::mill::lower_enter_or_attack_land_return(
                ctx,
                map,
                targets,
                &super::super::triggers::lower_trigger,
            )
        },
        lower_enchanted_player_turn_graveyard_mill:
            np_lower_inst_lib_search::mill::lower_enchanted_player_turn_graveyard_mill,
        lower_mill_fallback: mill::lower_mill,
        lower_mill_w8: |schema_version, map, targets| {
            match np_lower_inst_lib_search::mill_mill_draw_life::lower_mill_w8(
                schema_version,
                map,
                targets,
            )? {
                np_lower_inst_lib_search::mill_mill_draw_life::MillDrawLifeOutcome::Lowered(op) => {
                    Ok(op)
                }
                np_lower_inst_lib_search::mill_mill_draw_life::MillDrawLifeOutcome::NeedsRuntimeVariant(diag) => {
                    Err(err(diag))
                }
            }
        },
    };

const SEARCH_SEARCH_CALLBACKS: np_lower_inst_lib_select::SearchSearchCallbacks =
    np_lower_inst_lib_select::SearchSearchCallbacks {
        lower_legendary_permanent_below_source_power:
            np_lower_inst_lib_search::search::lower_legendary_permanent_below_source_power,
        lower_target_player_top_search:
            np_lower_inst_lib_search::search_shuffle_targeted::lower_target_player_top_search,
        has_search_rule: np_lower_inst_lib_search::search::has_search_rule,
        lower_search_w9: search::lower_search_w9,
        lower_search_partition: np_lower_inst_lib_search::search_partition::lower,
        lower_search_named_exile: np_lower_inst_lib_search::search_named_exile::lower,
        try_lower_search_shuffle_targeted:
            np_lower_inst_lib_search::search_shuffle_targeted::try_lower_search_shuffle_targeted,
        lower_targeted_sibling_land_search: |schema, map| {
            np_lower_inst_lib_search::search_search_library_ext::lower_targeted_sibling_land_search(
                schema, map,
            )
            .map_err(|e| err(e.to_string()))
        },
        lower_partner_with_entry_search: |schema, map, targets| {
            np_lower_inst_lib_search::search_search_library_ext::lower_partner_with_entry_search(
                schema, map, targets,
            )
            .map_err(|e| err(e.to_string()))
        },
        is_unmatched_search_ext_err: |e| {
            e.message == "unmatched search ext"
                || e.message.starts_with("search_library_ext requires schema_version >=")
        },
        is_wrong_search_ext_variant_err: |e| e.message.contains("variant"),
    };

const CHOOSE_APNAP_CALLBACKS: np_lower_inst_lib_select::ChooseApnapCallbacks =
    np_lower_inst_lib_select::ChooseApnapCallbacks {
        lower_scoped_sacrifice: np_lower_choose_option::apnap::lower_scoped_sacrifice,
        lower_max_permanent_mana_discard:
            super::super::choose_option::selected_players::lower_max_permanent_mana_discard,
        lower_rounded_third_choice: np_lower_choose_option::apnap::lower_rounded_third_choice,
        lower_create_token: super::counters_tokens::lower_create_token,
        lower_any_number_sacrifice_result:
            super::super::choose_option::apnap_sacrifice::lower_any_number_sacrifice_result,
        lower_choose_cards_apnap_w7:
            super::super::choose_option::apnap::lower_choose_cards_apnap_w7,
        lower_choose_cards_apnap_target_info:
            super::super::choose_option::apnap_draw_hand::lower_choose_cards_apnap_target_info,
        lower_created_token_fights: super::counters_tokens::lower_created_token_fights,
    };

// Direct re-exports from `np-lower-inst-lib-search`
pub use np_lower_inst_lib_search::{
    draw_land_or_discard,
    draw_mill_draw_life,
    land_filter,
    manifest_tokens_transform,
    mill_mill_draw_life,
    recycle,
    recycle_graveyard_hand_ext,
    recycle_gy_exact_ops,
    search_flow_special,
    search_named_exile,
    search_partition,
    search_search_library_emit,
    search_search_library_ext,
    search_shuffle_targeted,
    top_order_misc_tail,
};

// Direct re-exports from `np-lower-inst-lib-select`
pub use np_lower_inst_lib_select::library_hand::{
    arrival_hand,
    death_combat_draw,
    discard,
    discard_draw_hand,
    discard_draw_up_to,
    discard_lib_impulsive,
    explore,
    inspection,
    inspection_draw_hand,
    inspection_hand_inspection,
    lower_discard_all,
    lower_entry_clash,
    lower_explore,
    lower_optional_whole_hand_redraw,
    lower_put_cards_from_hand,
    optional_whole_hand,
    persistent_hand_size,
    selection_lib_impulsive,
};

pub fn lower_discard_whole_hands_w9_fallback(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_lib_select::lower_discard_whole_hands_w9_fallback(
        ctx,
        map,
        targets,
        derivatives,
        super::super::choose_option::selected_players::lower_whole_hand_then_fixed_draw,
        super::super::move_ops::lower_discard_whole_hands,
    )
}

pub fn lower_reveal_land_or_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_lib_select::lower_reveal_land_or_hand(
        ctx,
        map,
        targets,
        derivatives,
        super::super::is_opponent_top_reveal,
    )
}

pub(crate) mod selection_hand_inspection {
    use super::*;
    pub use np_lower_inst_lib_select::library_hand::selection_hand_inspection::{
        HandLibraryRedrawPlacement,
        HandLibraryRedrawScope,
        HandLibraryRedrawSelection,
        HandLibraryRedrawSpec,
        lower_inspect_target_library,
        lower_optional_colored_hand_shrink,
        validate_hand_library_redraw,
    };

    pub fn lower_reveal_colored_hand_then_effect(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_lib_select::library_hand::selection_hand_inspection::lower_reveal_colored_hand_then_effect(
            ctx,
            map,
            targets,
            derivatives,
            super::super::super::tokens::lower_predefined_treasure_token,
        )
    }
}

pub fn lower_discard_hands_w9_fallback(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_lib_select::lower_discard_hands_w9_fallback(
        ctx,
        map,
        targets,
        derivatives,
        |ctx, map, targets, derivatives| {
            super::super::move_ops::lower_discard_hands(ctx, map, targets, derivatives)
        },
    )
}

pub fn lower_scry(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_lib_select::lower_scry(
        ctx,
        map,
        targets,
        derivatives,
        np_lower_inst_lib_search::top_order::lower_scry,
        super::super::triggers::lower_trigger,
    )
}

pub fn lower_surveil(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_lib_select::lower_surveil(
        ctx,
        map,
        targets,
        derivatives,
        np_lower_inst_lib_search::top_order::lower_surveil,
    )
}

pub fn lower_mill(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_lib_select::lower_mill(ctx, map, targets, derivatives, &MILL_SEARCH_CALLBACKS)
}

pub fn lower_search(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_lib_select::lower_search(
        ctx,
        map,
        targets,
        derivatives,
        &SEARCH_SEARCH_CALLBACKS,
    )
}

pub fn lower_order_library_top(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_lib_select::lower_order_library_top(
        ctx,
        map,
        targets,
        derivatives,
        np_lower_inst_lib_search::top_order::lower_order_library_top,
    )
}

pub fn lower_fixed_library_selection(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
        np_lower_inst_lib_select::lower_fixed_library_selection(
            ctx,
            map,
            targets,
            derivatives,
            super::super::tokens::lower_predefined_treasure_token,
            &TOP_ORDER_HELPERS,
        )
}

pub fn lower_shuffle_controller_library(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_lib_select::lower_shuffle_controller_library(
        ctx,
        map,
        targets,
        derivatives,
        np_lower_inst_lib_search::top_order::lower_shuffle_controller_library,
    )
}

pub fn lower_fixed_impulse_access(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_lib_select::lower_fixed_impulse_access(
        ctx,
        map,
        targets,
        derivatives,
        &TOKEN_CALLBACKS,
        super::super::triggers::lower_trigger,
        np_lower_inst_lib_search::top_order::require_library_event_zone,
        np_lower_inst_lib_search::top_order::parse_count_or_dynamic_gap,
    )
}

pub fn lower_choose_cards_apnap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_lib_select::lower_choose_cards_apnap(
        ctx,
        map,
        targets,
        derivatives,
        &CHOOSE_APNAP_CALLBACKS,
    )
}

pub fn lower_put_card_from_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_lib_select::lower_put_card_from_hand(
        ctx,
        map,
        targets,
        derivatives,
        |ctx, map, targets, derivatives| {
            np_lower_inst_lib_select::library_hand::lower_put_cards_from_hand(
                ctx,
                map,
                targets,
                derivatives,
            )
        },
        &super::helpers::INST_HELPER_HOOKS,
    )
}

pub(crate) mod connive {
    use super::*;
    pub use np_lower_inst_lib_select::library_hand::connive::lower_connive;

    pub fn lower_first_surveil_damage_and_life(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_lib_select::library_hand::connive::lower_first_surveil_damage_and_life(
            ctx,
            map,
            targets,
            derivatives,
            super::super::super::lower_library_action_trigger,
        )
    }

    pub fn lower_equipped_combat_connive(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_lib_select::library_hand::connive::lower_equipped_combat_connive(
            ctx,
            map,
            targets,
            derivatives,
            super::super::super::triggers::lower_trigger,
        )
    }
}

pub(crate) mod draw {
    use super::*;
    pub use np_lower_inst_lib_search::draw::{
        lower_draw_limit,
        lower_paired_death_counter_loss,
        try_lower_draw_replacement,
        uses_paired_death_counter_loss,
        uses_source_death_counter,
    };

    pub fn lower_draw_w9(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_lib_search::draw::lower_draw_w9(
            ctx,
            map,
            targets,
            derivatives,
            &np_lower_inst_lib_select::death_combat_draw::lower,
            &super::super::damage_life::life_changes::reject_unrepresented_amount_kind,
            &super::super::damage_life::life_changes::lower_dynamic_amount,
        )
    }

    pub fn lower_draw_each_player_w9(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_lib_search::draw::lower_draw_each_player_w9(
            ctx,
            map,
            targets,
            derivatives,
            &super::super::damage_life::life_changes::reject_unrepresented_amount_kind,
            &super::super::damage_life::life_changes::lower_dynamic_amount,
        )
    }

    pub fn lower_draw_each_player_with_groups(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        target_groups: &[TargetGroup],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_lib_search::draw::lower_draw_each_player_with_groups(
            ctx,
            map,
            targets,
            target_groups,
            derivatives,
            &super::super::damage_life::life_changes::reject_unrepresented_amount_kind,
            &super::super::damage_life::life_changes::lower_dynamic_amount,
        )
    }
}

pub(crate) mod kinship {
    use super::*;

    pub fn lower_look_top_shared_type_reveal(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_lib_select::library_hand::kinship::lower_look_top_shared_type_reveal(
            ctx,
            map,
            targets,
            derivatives,
            super::super::lower_instruction_with_derivatives,
        )
    }
}

pub(crate) mod manifest {
    use super::*;
    pub use np_lower_inst_lib_search::manifest::{
        has_optional_permanent_return,
        lower_cloak,
        reconcile_dread_keywords,
    };

    pub fn lower_manifest(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_lib_search::manifest::lower_manifest(
            ctx,
            map,
            targets,
            derivatives,
            &super::super::helpers::require_announced_x,
            &super::super::super::bestow_granted::is_manifest_aura_source,
        )
    }
}

pub(crate) mod mill {
    use super::*;
    pub use np_lower_inst_lib_search::mill::{
        lower_blocked_defending_mill,
        lower_enchanted_player_turn_graveyard_mill,
        lower_mill_target_group,
        lower_mill_then_graveyard_land_shrink,
        lower_tap_subject_mill,
        mill_then_graveyard_land_shrink,
    };

    pub fn lower_mill(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_lib_search::mill::lower_mill(
            ctx,
            map,
            targets,
            derivatives,
            &super::super::super::tokens::lower_fixed_token,
            &super::super::super::triggers::reflexive::parse_reflexive_program_v4,
        )
    }
}

pub(crate) mod parley {
    use super::*;

    pub fn lower(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_lib_select::library_hand::parley::lower(
            ctx,
            map,
            targets,
            derivatives,
            super::super::super::tokens::lower_fixed_token,
        )
    }
}

pub(crate) mod search {
    use super::*;
    pub use np_lower_inst_lib_search::search::{
        has_search_rule,
        lower_legendary_permanent_below_source_power,
    };

    pub fn lower_search_w9(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_lib_search::search::lower_search_w9(
            ctx,
            map,
            targets,
            derivatives,
            &super::super::super::triggers::lower_trigger,
            &super::super::super::activations::has_loyalty_x,
        )
    }
}

pub(crate) mod selection {
    use super::*;
    pub use np_lower_inst_lib_select::library_hand::selection::{
        lower_exile_each_opponent_library_top,
        lower_exile_fixed_library_tops_and_cast,
        lower_exile_top,
        lower_printed_paid_library_lookup,
        lower_upkeep_reveal_mana_value,
        printed_paid_library_lookup,
    };

    pub fn lower_discover(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_lib_select::library_hand::selection::lower_discover(
            ctx,
            map,
            targets,
            derivatives,
            super::super::super::tokens::lower_predefined_treasure_token,
        )
    }

    pub fn lower_any_player_land_sacrifice(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_lib_select::library_hand::selection::lower_any_player_land_sacrifice(
            ctx,
            map,
            targets,
            derivatives,
            np_lower_inst_lib_search::top_order::require_exact_keys,
        )
    }

    pub fn lower_artifact_scaled_library_selection(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_lib_select::library_hand::selection::lower_artifact_scaled_library_selection(
            ctx,
            map,
            targets,
            derivatives,
            &ACTIVATION_CALLBACKS,
        )
    }

    pub fn lower_keep_one_mill_rest(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_lib_select::library_hand::selection::lower_keep_one_mill_rest(
            ctx,
            map,
            targets,
            derivatives,
            &TOP_ORDER_HELPERS,
        )
    }

    pub fn lower_reveal_until(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_lib_select::library_hand::selection::lower_reveal_until(
            ctx,
            map,
            targets,
            derivatives,
            np_lower_inst_lib_search::top_order::require_library_event_zone,
            super::super::super::costs::lower_spell_cost,
        )
    }

    pub fn lower_variable_library_selection(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_lib_select::library_hand::selection::lower_variable_library_selection(
            ctx,
            map,
            targets,
            derivatives,
            np_lower_inst_lib_search::top_order::require_library_event_zone,
        )
    }
}

pub(crate) mod top_order {
    use super::*;
    pub use np_lower_inst_lib_search::top_order::{
        parse_count_or_dynamic_gap,
        require_exact_keys,
        require_library_event_zone,
    };

    pub fn lower_choose_owner_library_position(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_lib_search::top_order::lower_choose_owner_library_position(
            ctx,
            map,
            targets,
            derivatives,
            &|m, sv| {
                np_lower_inst_lib_select::selection_lib_impulsive::parse_choose_owner_library_position(m, sv)
                    .map(|spec| usize::from(spec.player.index))
            },
        )
    }
}
