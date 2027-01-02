//! Lower zone returns with a bounded recipient or a required follow-up.

use np_lower_inst_helpers::helpers::*;
use super::{
    EffectCondition, LoweringContext, LoweringResult, Map, Operation, TargetRequirement, Value,
    err, is_spell_source, str_field,
};

pub fn uses_battlefield_then_own_graveyard_return(effects: &[Value]) -> bool {
    is_destroy_then_optional_graveyard_return(effects) || effects == [
        serde_json::json!({"op":"bounce","card":"$target_group.clause_0.0"}),
        serde_json::json!({
            "op":"return_graveyard_card_to_owner_hand","card":"$target_group.clause_1.0"
        }),
    ]
}

fn is_destroy_then_optional_graveyard_return(effects: &[Value]) -> bool {
    effects == [
        serde_json::json!({"op":"destroy","card":"$target_group.clause_0.0"}),
        serde_json::json!({"op":"return_graveyard_targets_to_owner_hand",
            "cards":"$target_group.clause_1","maximum_targets":1}),
    ]
}

pub fn uses_graveyard_reanimation_target_group(
    schema: &Value,
    ability: &np_lowering_input::input::AbilityIR,
) -> bool {
    let [effect] = ability.effects.as_slice() else { return false; };
    if ability.active_zone != "battlefield" {
        return false;
    }
    if ability.event == "damage.dealt"
        && ability.has_capability("zone.reanimate.fixed_target")
        && schema.get("min").and_then(Value::as_u64) == Some(0)
        && schema.get("max").and_then(Value::as_u64) == Some(1)
    {
        effect == &serde_json::json!({
            "op":"reanimate","card":"$target.0","controller":"$target.owner.0","tapped":false,
        })
    } else {
        ability.event == "step.begin"
            && ability.has_capability("zone.reanimate.returned_creature_counters")
            && schema.get("up_to").and_then(Value::as_u64) == Some(2)
            && effect == &serde_json::json!({
                "op":"reanimate_targets","cards":"$targets","maximum_targets":2,
                "battlefield_controller":"actor","battlefield_tapped":false,"schema_version":3,
            })
    }
}

pub fn lower_battlefield_then_own_graveyard_return(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    groups: &[np_card_program::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    let fail = || err("ordered return requires its declared battlefield and own graveyard roles");
    let ability = require_ability(ctx)?;
    let destroy = is_destroy_then_optional_graveyard_return(&ability.effects);
    let body = if destroy {
        np_card_program::artifacts::target_plan::creature_destroy_then_optional_return(groups)
    } else {
        np_card_program::artifacts::target_plan::battlefield_then_own_graveyard_return(groups)
    }.ok_or_else(fail)?;
    let named = ability
        .target_schema
        .as_ref()
        .and_then(|schema| schema.get("groups"))
        .and_then(Value::as_array)
        .ok_or_else(fail)?;
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || !targets.is_empty()
        || ctx.instruction_child_depth != 0
        || !ability.modes.is_empty()
        || named.len() != 2
        || named[0].get("id").and_then(Value::as_str) != Some("clause_0")
        || named[1].get("id").and_then(Value::as_str) != Some("clause_1")
        || !has_all_caps(
            ctx,
            &[
                if destroy { "permanent.destroy.effect" } else { "permanent.return.owner_hand" },
                "card.return.own_graveyard_to_owner_hand",
                "target.revalidate_resolution",
            ],
        )
    {
        return Err(fail());
    }
    let index = ctx.current_instruction_index.ok_or_else(fail)?;
    if ability.effects.get(index) != Some(effect) {
        return Err(fail());
    }
    body.get(index).cloned().ok_or_else(fail)
}

pub(super) fn lower_return_to_hand_draw(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    check: np_card_program::artifacts::instruction_path::ReturnToHandCheck,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || ctx.instruction_child_depth != 0
        || ctx.current_instruction_index != Some(0)
        || require_ability(ctx)?
            .effects
            .as_slice()
            .first()
            .and_then(Value::as_object)
            != Some(map)
        || require_ability(ctx)?.effects.len() != 1
        || str_field(map, "card") != Some("$target.0")
        || !has_all_caps(
            ctx,
            &["target.revalidate_resolution", "zone.draw.library_to_hand"],
        )
    {
        return Err(err(
            "return-and-draw requires the exact resolving spell and target return",
        ));
    }
    Ok(Operation::Sequence {
        body: vec![
            Operation::ReturnToHand { target: 0 },
            Operation::Conditional {
                condition: EffectCondition::ReturnToHandResult { slot: 0, check },
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: Vec::new(),
            },
        ],
    })
}

pub fn lower_optional_target_owner_reanimation(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    groups: &[np_card_program::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card", "controller", "tapped"])?;
    if ctx.schema_version < 6
        || ctx.instruction_child_depth != 0
        || ctx.current_instruction_index != Some(0)
        || !targets.is_empty()
        || !is_event_zone(ctx, "damage.dealt", "battlefield")
        || !matches!(groups, [group] if group.is_optional_nonland_graveyard_permanent())
        || require_ability(ctx)?.effects.len() != 1
        || str_field(map, "op") != Some("reanimate")
        || str_field(map, "card") != Some("$target.0")
        || str_field(map, "controller") != Some("$target.owner.0")
        || map["tapped"].as_bool() != Some(false)
        || !has_all_caps(
            ctx,
            &[
                "trigger.effect.fixed_event",
                "trigger.event.normalized_damage",
                "trigger.placement.apnap",
                "zone.reanimate.fixed_target",
            ],
        )
    {
        return Err(err(
            "owner reanimation requires its exact optional graveyard group",
        ));
    }
    Ok(Operation::ReanimateTargetToOwner { target: 0 })
}

pub(super) fn graveyard_life_return(
    ctx: &LoweringContext<'_>,
    first: bool,
    lower_trigger: fn(
        &LoweringContext<'_>,
        &np_lowering_input::input::AbilityIR,
    ) -> LoweringResult<Option<np_card_program::artifacts::AbilityKind>>,
) -> bool {
    use np_card_program::artifacts::{AbilityKind, TriggerEvent};
    use np_card_program::event_spec::{LifeGainScope, SourceRoster, Subscription, Timing};
    let scope = if first {
        LifeGainScope::FirstForController
    } else {
        LifeGainScope::Opponent
    };
    ctx.current_ability.is_some_and(|ability| {
        matches!(
            lower_trigger(ctx, ability),
            Ok(Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Graveyard,
                timing: Timing::LifeGain { scope: actual },
                ..
            }) })) if actual == scope
        )
    })
}

pub(super) fn paid_graveyard_combat_return(
    ctx: &LoweringContext<'_>,
    effect: &Map<String, Value>,
    lower_trigger: fn(
        &LoweringContext<'_>,
        &np_lowering_input::input::AbilityIR,
    ) -> LoweringResult<Option<np_card_program::artifacts::AbilityKind>>,
) -> bool {
    use np_card_program::artifacts::instruction_path::InstructionBranch;
    use np_card_program::artifacts::{AbilityKind, TriggerEvent};

    ctx.current_instruction_index == Some(0)
        && ctx.instruction_child_depth == 1
        && ctx.instruction_children[0]
            .is_some_and(|child| child.branch == InstructionBranch::Then && child.slot == 0)
        && ctx.has_capability("effect.choice.optional_fixed_mana_payment")
        && ctx.current_ability.is_some_and(|ability| {
            matches!(ability.effects.as_slice(), [root]
                if root["op"].as_str() == Some("offer_optional_mana_payment")
                    && root["player"].as_str() == Some("$controller")
                    && root["effects"].as_array().is_some_and(|items|
                        matches!(items.as_slice(), [child] if child.as_object() == Some(effect))))
                && matches!(lower_trigger(ctx, ability),
                    Ok(Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }))
                        if sub.is_graveyard_power_combat_step())
        })
}
