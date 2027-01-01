//! Exact step and intervening-condition bindings for source preparation.

use super::{
    AbilityIR, AbilityKind, COVERAGE_INTERVENING, InterveningCondition, LoweringContext,
    LoweringResult, PlayerRelation, PublicCondition, SourceRoster, Step, StepPlayer, Timing,
    all_exact, build_subscription, conjuncts, non_null_opt,
};
use crate::lowering::layouts_extra::lower_prepare_source_operation;
use crate::lowering::quantities::lower_public_condition;
use serde_json::{Value, json};

pub(super) fn lower_step(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    condition: Option<&Value>,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 6
        || ability.event != "step.begin"
        || ability.active_zone != "battlefield"
        || !ability.has_coverage(COVERAGE_INTERVENING)
        || ![
            "card.preparation.source_result",
            "trigger.condition.fixed_public_state",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
        ]
        .iter()
        .all(|capability| ability.has_capability(capability))
        || !ability.handlers.is_empty()
        || !ability.modes.is_empty()
        || ability.destination.is_some()
        || non_null_opt(&ability.target_schema).is_some()
        || non_null_opt(&ability.cost_schema).is_some()
        || non_null_opt(&ability.trigger_limit).is_some()
    {
        return Ok(None);
    }
    let [effect] = ability.effects.as_slice() else {
        return Ok(None);
    };
    if effect["op"] != "prepare_source" {
        return Ok(None);
    }

    let clauses = conjuncts(condition);
    let (guards, timing): (Vec<_>, Vec<_>) = clauses
        .into_iter()
        .partition(|clause| clause["field"] == "fixed_public_state_condition");
    let [guard] = guards.as_slice() else {
        return Ok(None);
    };
    let inner = &guard["condition"];
    if **guard
        != json!({
            "field":"fixed_public_state_condition","op":"truthy","value":true,"condition":inner
        })
    {
        return Ok(None);
    }
    let step = |name| json!({"field":"step","op":"eq","value":name});
    let controller = json!({"field":"player","op":"eq","value":"$source.controller"});
    let public_fact = |fact, parameter: Value, amount| {
        json!({
            "kind":"public_fact_at_least","schema_version":4,"counter_name":null,
            "predicate":null,"quantity":null,"fact":fact,"fact_parameter":parameter,"amount":amount
        })
    };
    let controller_turn = StepPlayer::Controller(PlayerRelation::Controller);
    let any_turn = StepPlayer::Controller(PlayerRelation::Any);
    let (step, player, only_first_postcombat_main, public) =
        if all_exact(&timing, &[controller.clone(), step("upkeep")])
            && let Some(maximum) = inner["amount"].as_u64().and_then(|n| u16::try_from(n).ok())
            && inner
                == &json!({"kind":"any_player_hand_count_at_most","schema_version":1,
            "amount":maximum,"counter_name":null})
        {
            (
                Step::Upkeep,
                controller_turn,
                false,
                PublicCondition::AnyHandCountAtMost { maximum },
            )
        } else if all_exact(&timing, &[step("end_step")])
            && inner == &public_fact("opponent_has_greater_metric", json!("hand_count"), 1)
        {
            (
                Step::End,
                any_turn,
                false,
                PublicCondition::OpponentHasLargerHand,
            )
        } else if all_exact(
            &timing,
            &[
                controller,
                step("main"),
                json!({"field":"phase","op":"eq","value":"postcombat_main"}),
                json!({"field":"later_than_second_main_phase","op":"ne","value":true}),
            ],
        ) && let Some(amount) = inner["amount"]
            .as_i64()
            .and_then(|n| i32::try_from(n).ok())
            .filter(|n| *n > 0)
            && inner == &public_fact("controller_life_gained_this_turn", Value::Null, amount)
        {
            (
                Step::PostcombatMain,
                controller_turn,
                true,
                lower_public_condition(inner, ctx.schema_version)?,
            )
        } else {
            return Ok(None);
        };
    // Admit the trigger only after independently binding its result to the printed inset.
    if lower_prepare_source_operation(ctx, effect)?.is_none() {
        return Ok(None);
    }
    build_subscription(
        SourceRoster::Battlefield,
        Timing::Step {
            step,
            player,
            only_first_postcombat_main,
        },
        false,
        None,
        Some(InterveningCondition::Public { condition: public }),
    )
    .map(Some)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::TriggerEvent;
    use _np_rules_native::game::events::Subscription;

    #[test]
    fn preparation_steps_bind_complete_live_guards_and_first_postcombat_main() {
        let primary = FaceIR {
            name: "Creature front".into(),
            face_id: "front".into(),
            type_line: "Creature".into(),
            ..Default::default()
        };
        let inset = FaceIR {
            name: "Inset".into(),
            face_id: "Inset".into(),
            type_line: "Instant".into(),
            mana_cost: Some("{U}".into()),
            ..Default::default()
        };
        let record = CardRecord {
            name: "Creature front // Inset".into(),
            oracle_id: "test".into(),
            layout: "prepare".into(),
            faces: vec![primary.clone(), inset.clone()],
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "test".into(),
            faces: vec![primary, inset],
            ..Default::default()
        };
        let ability = AbilityIR {
            event: "step.begin".into(),
            active_zone: "battlefield".into(),
            coverage: vec![COVERAGE_INTERVENING.into()],
            capability_dependencies: [
                "card.preparation.source_result",
                "trigger.condition.fixed_public_state",
                "trigger.effect.fixed_event",
                "trigger.placement.apnap",
            ]
            .into_iter()
            .map(String::from)
            .collect(),
            effects: vec![json!({"op":"prepare_source","schema_version":1,
                "spell":{"schema_version":1,"oracle_id":"test","face_id":"Inset","type_line":"Instant",
                    "mana_cost":"{U}","mana_value":1,"colors":["U"]}})],
            ..Default::default()
        };
        let ctx = LoweringContext::new(&record, &program, 6);
        let node = |mut timing: Vec<Value>, condition| {
            timing.push(
                json!({"field":"fixed_public_state_condition","op":"truthy","value":true,
                "condition":condition}),
            );
            json!({"all":timing})
        };
        let local = json!({"field":"player","op":"eq","value":"$source.controller"});
        let step = |name| json!({"field":"step","op":"eq","value":name});
        let fact = |kind, parameter, amount| {
            json!({"kind":"public_fact_at_least","schema_version":4,
            "counter_name":null,"predicate":null,"quantity":null,"fact":kind,
            "fact_parameter":parameter,"amount":amount})
        };
        for (timing, expected_step, once) in [
            (
                node(
                    vec![local.clone(), step("upkeep")],
                    json!({
                        "kind":"any_player_hand_count_at_most","schema_version":1,"amount":1,"counter_name":null
                    }),
                ),
                Step::Upkeep,
                false,
            ),
            (
                node(
                    vec![step("end_step")],
                    fact("opponent_has_greater_metric", json!("hand_count"), 1),
                ),
                Step::End,
                false,
            ),
            (
                node(
                    vec![
                        local,
                        step("main"),
                        json!({"field":"phase","op":"eq","value":"postcombat_main"}),
                        json!({"field":"later_than_second_main_phase","op":"ne","value":true}),
                    ],
                    fact("controller_life_gained_this_turn", Value::Null, 2),
                ),
                Step::PostcombatMain,
                true,
            ),
        ] {
            assert!(matches!(lower_step(&ctx, &ability, Some(&timing)).unwrap(),
                Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                    timing:Timing::Step { step, only_first_postcombat_main, .. },
                    intervening:Some(InterveningCondition::Public { .. }), ..
                }) }) if step == expected_step && only_first_postcombat_main == once));
            let mut extra = timing;
            extra["all"]
                .as_array_mut()
                .unwrap()
                .push(json!({"field":"owner","op":"eq","value":"$source.owner"}));
            assert!(lower_step(&ctx, &ability, Some(&extra)).unwrap().is_none());
        }
    }
}
