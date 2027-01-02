//! Thin adapter forwarding `instructions::control_stack_turns::*` into `np-lower-inst-control`.

use np_card_program::artifacts::action_targets::{TargetGroup, TargetRequirement};
use np_card_program::artifacts::instruction::{Operation, OptionalPaymentCost};
use np_card_program::artifacts::TokenDefinition;
use np_card_program::OperationValidateExt;
use np_game_types::object::Zone;
use serde_json::{Map, Value};

use super::super::context::{LoweringContext, LoweringResult, err};
use super::super::input::{CardProgram, CardRecord};

pub(crate) const CONTROL_HOOKS: np_lower_inst_control::ControlHooks =
    np_lower_inst_control::ControlHooks {
        lower_instruction: super::lower_instruction_with_derivatives,
        lower_choose_option: super::super::choose_option::lower_choose_option,
        lower_entry_return_payment:
            super::zone_moves::graveyard_return::lower_entry_return_payment,
        lower_choose_option_w7: super::super::choose_option::modes::lower_choose_option_w7,
        lower_controlled_return: super::super::choose_option::lower_controlled_return,
        lower_own_commander_return:
            super::zone_moves::graveyard_return::lower_own_commander_return,
        lower_owned_commander_mana_value:
            super::zone_moves::graveyard_return::lower_owned_commander_mana_value,
        lower_choose_objects_w7: super::super::choose_option::modes::lower_choose_objects_w7,
        lower_offer_optional_payment: super::super::batch_ops::lower_offer_optional_payment,
        lower_offer_optional_source_sacrifice:
            super::zone_moves::sacrifice_removal_sac::lower_offer_optional_source_sacrifice,
        lower_offer_optional_payment_w7:
            super::super::choose_option::payments::lower_offer_optional_payment_w7,
        lower_optional_blocked_attacker_damage:
            super::damage_life::lower_optional_blocked_attacker_damage,
        lower_declared_attack_tokens_optional:
            super::counters_tokens::declared_attack_tokens::optional,
        try_lower_optional_pair: |ctx, map, targets| {
            super::library_hand::search_partition::try_lower_optional_pair(ctx, map, targets)
        },
        lower_investigate_sequential: super::counters_tokens::lower_investigate_sequential,
        lower_kicked_conditional_general:
            super::zone_moves::from_hand::lower_kicked_conditional_general,
        lower_kicked_branch_general:
            super::zone_moves::sacrifice_removal_sac::lower_kicked_branch_general,
        companion_ability_id: super::super::delayed_trigger::companion_ability_id,
        lower_mode_schema: super::super::targets::lower_mode_schema,
        lower_spell_cost: super::super::costs::lower_spell_cost,
        lower_scheduled_upkeep_life_return:
            super::super::choose_option::apnap::lower_scheduled_upkeep_life_return,
        lower_affected_sacrifice_alternative:
            super::zone_moves::sacrifice_removal_sac::lower_affected_sacrifice_alternative,
        try_lower_unconditional_source_sacrifice: |ctx, map, targets| {
            super::zone_moves::sacrifice_mana::try_lower_unconditional_source_sacrifice(
                ctx, map, targets,
            )
            .transpose()
        },
        lower_cumulative_object_payment,
        lower_target_value_energy_control:
            super::super::choose_option::mana_payment::lower_target_value_energy_control,
        lower_target_value_energy_reanimation:
            super::super::choose_option::mana_payment::lower_target_value_energy_reanimation,
        lower_source_sacrifice_optional_payment: |sv, map, targets| {
            super::zone_moves::sacrifice_sacrifice_opt::lower_source_sacrifice_optional_payment(
                sv, map, targets,
            )
            .and_then(|outcome| match outcome {
                np_lower_inst_zone_removal::sacrifice_sacrifice_opt::SourceSacrificeOutcome::Lowered(op) => Ok(op),
                np_lower_inst_zone_removal::sacrifice_sacrifice_opt::SourceSacrificeOutcome::NeedsRuntimeVariant(spec) => {
                    Err(super::super::context::LoweringError::native(spec.missing_variant_diagnostic()))
                }
            })
        },
        lower_fixed_token: super::super::tokens::lower_fixed_token,
        require_announced_x: super::helpers::require_announced_x,
        lower_targets: super::super::targets::lower_targets,
        lower_instruction_with_groups: super::lower_instruction_with_groups,
        inst_helpers: super::helpers::INST_HELPER_HOOKS,
        lower_trigger: super::super::triggers::lower_trigger,
    };

pub use np_lower_inst_control::control_stack_turns::{
    combat_steps,
    copy,
    copy_tokens_transform,
    counterspell,
    emblems,
    emblems_emblems_choice,
    fail_missing_variant,
    initiative,
    lower_add_one_mana,
    lower_counter_stack_target,
    lower_echo,
    lower_madness_cast_choice,
    lower_skip_next_turn,
    lower_soulbond_choice,
    lower_unblocked_optional_draw,
    monarch,
    monarch_misc_tail,
    outcome,
    outcome_life,
    outcome_misc_tail,
    reselect_attackers,
    retarget,
    skip,
    turn_control,
};

fn exact_payment_frame(ctx: &LoweringContext<'_>, map: &Map<String, Value>) -> bool {
    ctx.schema_version >= 6
        && ctx.current_mode.is_none()
        && !ctx.has_instruction_children()
        && ctx.current_ability.is_some_and(|ability| {
            ability.target_schema.is_none()
                && ability.cost_schema.is_none()
                && ability.modes.is_empty()
                && ability.trigger_limit.is_none()
                && ability.effects.len() == 1
                && ability.effects[0].as_object() == Some(map)
        })
}

fn lower_cumulative_object_payment(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use super::zone_moves::sacrifice_sacrifice_opt::{
        parse_cumulative_payment, CumulativePaymentKind,
    };
    use crate::lowering::predicates::lower_object_predicate_ext;
    use np_lower_inst_helpers::helpers::{has_all_caps, is_event_zone, require_ability};

    let ability = require_ability(ctx)?;
    if !exact_payment_frame(ctx, map)
        || !targets.is_empty()
        || !is_event_zone(ctx, "step.begin", "battlefield")
        || ability.event_condition.as_ref()
            != Some(&serde_json::json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"step","op":"eq","value":"upkeep"}
            ]}))
        || !has_all_caps(
            ctx,
            &[
                "cost.object.repeated_resolution",
                "counter.producer.cumulative_upkeep_fixed_objects",
                "trigger.source.fixed_maintenance",
                "zone.change.destination_replacement",
            ],
        )
    {
        return Err(err(
            "object upkeep requires its exact battlefield controller upkeep trigger",
        ));
    }
    let spec = parse_cumulative_payment(ctx.schema_version, map)?;
    let amount = u16::try_from(spec.amount).map_err(|_| err("object upkeep price exceeds u16"))?;
    let (zone, capability) = match spec.kind {
        CumulativePaymentKind::Sacrifice => {
            (Zone::Battlefield, "choice.affected_player.fixed_sacrifice")
        }
        CumulativePaymentKind::Discard => (Zone::Hand, "choice.affected_player.fixed_discard"),
    };
    if !ctx.has_capability(capability)
        || spec.predicate.get("zones") != Some(&serde_json::json!([zone]))
    {
        return Err(err(
            "object upkeep lacks its exact payment zone or capability",
        ));
    }
    let predicate = lower_object_predicate_ext(
        &spec.predicate,
        Some(&[zone]),
        None,
        None,
        ctx.schema_version,
        true,
        true,
        true,
    )?;
    let cost_per_counter = match spec.kind {
        CumulativePaymentKind::Sacrifice => OptionalPaymentCost::Sacrifice { predicate, amount },
        CumulativePaymentKind::Discard => OptionalPaymentCost::Discard { predicate, amount },
    };
    let operation = Operation::CumulativeUpkeepObjects { cost_per_counter };
    operation.validate().map_err(|error| err(error.to_string()))?;
    Ok(operation)
}

pub fn reconcile_tempting_offer_keyword(
    record: &CardRecord,
    program: &CardProgram,
    schema_version: u16,
    face: &str,
    abilities: &[np_card_program::artifacts::AbilityDefinition],
    derivatives: &[TokenDefinition],
    expected: &std::collections::BTreeSet<String>,
    actual: &mut std::collections::BTreeSet<String>,
) {
    np_lower_inst_control::control_stack_turns::reconcile_tempting_offer_keyword(
        record,
        program,
        schema_version,
        face,
        abilities,
        derivatives,
        expected,
        actual,
        &CONTROL_HOOKS,
    );
}

pub fn lower_choose_option_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_control::control_stack_turns::lower_choose_option_with_w7(
        ctx,
        map,
        targets,
        derivatives,
        &CONTROL_HOOKS,
    )
}

pub fn lower_choose_objects_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_control::control_stack_turns::lower_choose_objects_with_w7(
        ctx,
        map,
        targets,
        derivatives,
        &CONTROL_HOOKS,
    )
}

pub fn lower_offer_optional_payment_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_control::control_stack_turns::lower_offer_optional_payment_with_w7(
        ctx,
        map,
        targets,
        derivatives,
        &CONTROL_HOOKS,
    )
}

pub fn lower_offer_optional_effect(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_control::control_stack_turns::lower_offer_optional_effect(
        ctx,
        map,
        targets,
        derivatives,
        &CONTROL_HOOKS,
    )
}

pub fn lower_offer_draw(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_control::control_stack_turns::lower_offer_draw(
        ctx,
        map,
        targets,
        derivatives,
        &CONTROL_HOOKS,
    )
}

pub fn lower_sequence(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_control::control_stack_turns::lower_sequence(
        ctx,
        map,
        targets,
        derivatives,
        &CONTROL_HOOKS,
    )
}

pub fn lower_conditional(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_control::control_stack_turns::lower_conditional(
        ctx,
        map,
        targets,
        derivatives,
        &CONTROL_HOOKS,
    )
}

pub fn lower_conditional_with_groups(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    target_groups: &[TargetGroup],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_control::control_stack_turns::lower_conditional_with_groups(
        ctx,
        map,
        targets,
        target_groups,
        derivatives,
        &CONTROL_HOOKS,
    )
}

pub fn lower_counter_unless_pay(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_control::control_stack_turns::lower_counter_unless_pay(
        ctx,
        map,
        targets,
        derivatives,
        &CONTROL_HOOKS,
    )
}

pub fn lower_extra_turn(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_control::control_stack_turns::lower_extra_turn(
        ctx,
        map,
        targets,
        derivatives,
        &CONTROL_HOOKS,
    )
}

pub fn lower_grant_cast_permission(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_control::control_stack_turns::lower_grant_cast_permission(
        ctx,
        map,
        targets,
        derivatives,
        &CONTROL_HOOKS,
    )
}

pub fn lower_optional_mana_payment(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_control::control_stack_turns::lower_optional_mana_payment(
        ctx,
        map,
        targets,
        derivatives,
        &CONTROL_HOOKS,
    )
}

pub(crate) mod extra_turn {
    use super::*;
    pub use np_lower_inst_control::control_stack_turns::extra_turn::{
        has_grouped_turn_and_return,
        lower_grouped_turn_and_return,
    };

    pub fn lower_extra_turn_tail(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_control::control_stack_turns::extra_turn::lower_extra_turn_tail(
            ctx,
            map,
            targets,
            derivatives,
            &CONTROL_HOOKS,
        )
    }
}

pub(crate) mod land_plays {
    use super::*;

    pub fn lower_additional_land_play(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_control::control_stack_turns::land_plays::lower_additional_land_play(
            ctx,
            map,
            targets,
            derivatives,
            &CONTROL_HOOKS,
        )
    }
}
