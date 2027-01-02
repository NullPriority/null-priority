//! Thin adapter forwarding `instructions::counters_tokens::*` into `np-lower-inst-counters`.

use np_card_program::artifacts::action_targets::{TargetGroup, TargetRequirement};
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::TokenDefinition;
use serde_json::{Map, Value};

use super::super::context::{LoweringContext, LoweringResult};

pub(crate) const COUNTERS_TOKENS_HOOKS: np_lower_inst_counters::CountersTokensHooks =
    np_lower_inst_counters::CountersTokensHooks {
        helper_hooks: super::helpers::INST_HELPER_HOOKS,
        lower_instruction: super::lower_instruction,
        lower_instruction_with_derivatives: super::lower_instruction_with_derivatives,
        lower_monstrosity: super::super::choose_option::modes_emblems_choice::lower_monstrosity,
        lower_counter_unless_pay_dynamic_cost:
            super::control_stack_turns::counterspell::lower_counter_unless_pay_dynamic_cost,
        lower_dynamic_amount: super::damage_life::life_changes::lower_dynamic_amount,
        parse_target_group_slot_ref: super::modifiers_keywords::parse_target_group_slot_ref,
        lower_library_action_trigger: super::super::lower_library_action_trigger,
        is_variable_reinforce: super::super::activations::is_variable_reinforce,
        matches_printed_legacy_activation:
            super::super::activations::matches_printed_legacy_activation,
        printed_activation_line: super::super::activations::printed_activation_line,
        lower_death_power_tokens: super::super::death_power_tokens::lower,
        lower_die_token_triggers: super::super::die_token_triggers::lower,
        lower_targets: super::super::targets::lower_targets,
        lower_decayed_counter_renew_kind: |ctx, map| {
            let (spec, kind) =
                super::super::continuous::printed_keywords::decayed::lower_decayed_counter_renew_spec(
                    ctx, map,
                )?;
            debug_assert_eq!(spec.amount, 1);
            Ok(kind)
        },
        is_tapped_treasure_discover:
            super::super::cast_permissions::impulse::is_tapped_treasure_discover,
        lower_granted_activated: super::super::bestow_granted::lower_granted_activated_fragment,
        lower_granted_triggered: super::super::bestow_granted::lower_granted_triggered_fragment,
        lower_continuous: super::super::continuous::lower_continuous,
        validate_token_equip_child: super::super::activations::validate_token_equip_child,
    };

pub use np_lower_inst_counters::counters_tokens::{
    amass,
    bolster,
    counter_growth,
    counter_group_pair,
    endure,
    event_binding,
    fabricate,
    has_optional_creature_counter_removal,
    lower_adjust_target_counter_kinds,
    lower_captured_counter_set,
    lower_end_step_damage_counter,
    lower_entered_creature_counter_draw,
    lower_fixed_counter_groups,
    lower_incubate,
    lower_optional_creature_counter_removal,
    lower_place_player_counters,
    lower_populate,
    lower_remove_all_counters,
    lower_remove_chosen_counter,
    placement,
    placement_counters,
    placement_s01_remaining,
    support,
    time_travel,
    token_batch_tokens_ext,
    transfer,
    transfer_counters,
    transfer_s01_keywords,
    transfer_s01_remaining,
};

pub fn lower_tokens_for_lower_life(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_counters::counters_tokens::lower_tokens_for_lower_life(
        ctx,
        map,
        targets,
        derivatives,
        &COUNTERS_TOKENS_HOOKS,
    )
}

pub fn lower_investigate_sequential(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_counters::counters_tokens::lower_investigate_sequential(
        ctx,
        map,
        targets,
        derivatives,
        &COUNTERS_TOKENS_HOOKS,
    )
}

pub fn lower_combat_investigation_ungoad(
    ctx: &LoweringContext<'_>,
    node: &Value,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_counters::counters_tokens::lower_combat_investigation_ungoad(
        ctx,
        node,
        targets,
        derivatives,
        &COUNTERS_TOKENS_HOOKS,
    )
}

pub fn lower_place_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_counters::counters_tokens::lower_place_counters(
        ctx,
        map,
        targets,
        derivatives,
        &COUNTERS_TOKENS_HOOKS,
    )
}

pub fn lower_place_counters_on_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_counters::counters_tokens::lower_place_counters_on_set(
        ctx,
        map,
        targets,
        derivatives,
        &COUNTERS_TOKENS_HOOKS,
    )
}

pub fn lower_graveyard_exile_counter_growth(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_counters::counters_tokens::lower_graveyard_exile_counter_growth(
        ctx,
        map,
        targets,
        derivatives,
        &COUNTERS_TOKENS_HOOKS,
    )
}

pub fn lower_exile_time_counter_token(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_counters::counters_tokens::lower_exile_time_counter_token(
        ctx,
        map,
        targets,
        derivatives,
        &COUNTERS_TOKENS_HOOKS,
    )
}

pub fn lower_announced_opponent_count_tokens(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    groups: &[TargetGroup],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_counters::counters_tokens::lower_announced_opponent_count_tokens(
        ctx,
        map,
        targets,
        groups,
        derivatives,
        &COUNTERS_TOKENS_HOOKS,
    )
}

pub fn lower_create_token(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_counters::counters_tokens::lower_create_token(
        ctx,
        map,
        targets,
        derivatives,
        &COUNTERS_TOKENS_HOOKS,
    )
}

pub fn lower_living_weapon(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_counters::counters_tokens::lower_living_weapon(
        ctx,
        map,
        targets,
        derivatives,
        &COUNTERS_TOKENS_HOOKS,
    )
}

pub fn lower_created_token_fights(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_counters::counters_tokens::lower_created_token_fights(
        ctx,
        map,
        targets,
        derivatives,
        &COUNTERS_TOKENS_HOOKS,
    )
}

pub fn lower_create_token_then_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_counters::counters_tokens::lower_create_token_then_counters(
        ctx,
        map,
        targets,
        derivatives,
        &COUNTERS_TOKENS_HOOKS,
    )
}

pub(crate) mod adapt {
    use super::*;

    pub fn lower_adapt(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_counters::counters_tokens::adapt::lower_adapt(
            ctx,
            map,
            targets,
            derivatives,
            &COUNTERS_TOKENS_HOOKS,
        )
    }
}

pub(crate) mod declared_attack_tokens {
    use super::*;

    pub fn mandatory(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_counters::counters_tokens::declared_attack_tokens::mandatory(
            ctx,
            map,
            targets,
            derivatives,
            &COUNTERS_TOKENS_HOOKS,
        )
    }

    pub fn optional(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_counters::counters_tokens::declared_attack_tokens::optional(
            ctx,
            map,
            targets,
            derivatives,
            &COUNTERS_TOKENS_HOOKS,
        )
    }
}

pub(crate) mod sets {
    use super::*;
    pub use np_lower_inst_counters::counters_tokens::sets::{
        counter_clause_groups,
        entry_tap_then_stun_max,
        has_counter_power_tax,
        has_three_scaled_creature_roles,
        is_typed_group_counter_effect,
        lower_double_controller_counters,
        lower_entry_tap_then_stun,
        lower_increment_counter_kinds,
        lower_offer_graft_counter_movement,
        lower_three_scaled_creature_roles,
        lower_typed_counter_groups,
        lower_typed_counter_target_groups,
        nested_counter_target_group,
    };

    pub fn lower_counter_power_tax(
        ctx: &LoweringContext<'_>,
        effect: &Value,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
    ) -> LoweringResult<Operation> {
        np_lower_inst_counters::counters_tokens::sets::lower_counter_power_tax(
            ctx,
            effect,
            targets,
            groups,
            &COUNTERS_TOKENS_HOOKS,
        )
    }

    pub fn lower_counter_clause(
        ctx: &LoweringContext<'_>,
        effect: &Value,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_counters::counters_tokens::sets::lower_counter_clause(
            ctx,
            effect,
            targets,
            groups,
            derivatives,
            &COUNTERS_TOKENS_HOOKS,
        )
    }

    pub fn lower_place_counters_on_set(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_counters::counters_tokens::sets::lower_place_counters_on_set(
            ctx,
            map,
            targets,
            derivatives,
            &COUNTERS_TOKENS_HOOKS,
        )
    }

    pub fn lower_place_counter_batch(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_counters::counters_tokens::sets::lower_place_counter_batch(
            ctx,
            map,
            targets,
            derivatives,
            &COUNTERS_TOKENS_HOOKS,
        )
    }

    pub fn lower_place_counters_on_targets(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_counters::counters_tokens::sets::lower_place_counters_on_targets(
            ctx,
            map,
            targets,
            derivatives,
            &COUNTERS_TOKENS_HOOKS,
        )
    }

    pub fn lower_place_counters_on_targets_with_group(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_counters::counters_tokens::sets::lower_place_counters_on_targets_with_group(
            ctx,
            map,
            targets,
            groups,
            derivatives,
            &COUNTERS_TOKENS_HOOKS,
        )
    }

    pub fn implicit_counter_kind_increment_target(
        ctx: &LoweringContext<'_>,
        ability: &super::super::super::input::AbilityIR,
    ) -> bool {
        np_lower_inst_counters::counters_tokens::sets::implicit_counter_kind_increment_target(
            ctx,
            ability,
            &COUNTERS_TOKENS_HOOKS,
        )
    }

    pub fn lower_activated_increment_counter_kinds(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_counters::counters_tokens::sets::lower_activated_increment_counter_kinds(
            ctx,
            map,
            targets,
            derivatives,
            &COUNTERS_TOKENS_HOOKS,
        )
    }
}

pub mod token_batch {
    use super::*;
    pub use np_lower_inst_counters::counters_tokens::token_batch::{
        lower_announced_opponent_copy_batch,
        selected_copy_batch_group,
    };

    pub fn lower_create_token_batch(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_counters::counters_tokens::token_batch::lower_create_token_batch(
            ctx,
            map,
            targets,
            derivatives,
            &COUNTERS_TOKENS_HOOKS,
        )
    }

    pub fn lower_selected_copy_batch(
        ctx: &LoweringContext<'_>,
        raw: &Value,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
    ) -> LoweringResult<Option<Operation>> {
        np_lower_inst_counters::counters_tokens::token_batch::lower_selected_copy_batch(
            ctx,
            raw,
            targets,
            groups,
            &COUNTERS_TOKENS_HOOKS,
        )
    }

    pub fn lower_announced_x_creature_control_copy(
        ctx: &LoweringContext<'_>,
        effect: &Value,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
    ) -> LoweringResult<Operation> {
        np_lower_inst_counters::counters_tokens::token_batch::lower_announced_x_creature_control_copy(
            ctx,
            effect,
            targets,
            groups,
            &COUNTERS_TOKENS_HOOKS,
        )
    }

    pub fn lower_announced_x_token_threshold(
        ctx: &LoweringContext<'_>,
        effect: &Value,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_counters::counters_tokens::token_batch::lower_announced_x_token_threshold(
            ctx,
            effect,
            targets,
            groups,
            derivatives,
            &COUNTERS_TOKENS_HOOKS,
        )
    }

    pub fn lower_create_distributed_tokens(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_counters::counters_tokens::token_batch::lower_create_distributed_tokens(
            ctx,
            map,
            targets,
            derivatives,
            &COUNTERS_TOKENS_HOOKS,
        )
    }
}
