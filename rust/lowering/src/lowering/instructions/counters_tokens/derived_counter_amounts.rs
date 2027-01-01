//! Exact authority for fixed-slot counters with live controller, cast or death amounts.

use crate::lowering::context::{LoweringContext, LoweringResult, err, is_spell_source, str_field};
use crate::lowering::instructions::helpers::{has_all_caps, is_event_zone, require_exact_keys};
use crate::lowering::targets::is_creature_target_list;
use _np_rules_native::game::artifacts::quantity::{
    AmountExpr, BoundAmountRef, ObjectRead, PaidObjectCharacteristic, QueryDomain, QueryQuantity,
    QueryReduction,
};
use _np_rules_native::game::artifacts::{
    CounterKind, ObjectPredicate, Operation, TargetRequirement,
};
use serde_json::{Map, Value, json};

pub(super) fn lower(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    let Some(raw) = map.get("amount") else {
        return Ok(None);
    };
    let kind = raw.get("kind").and_then(Value::as_str);
    let origin = raw.get("origin").and_then(Value::as_str);
    if !(kind == Some("current_controller_life_effect_amount")
        || matches!(
            origin,
            Some("cast_mana_color_count" | "event_object_characteristic")
        ))
        || (origin == Some("event_object_characteristic")
            && (!is_event_zone(ctx, "creature.dies", "battlefield")
                || !ctx.current_ability.is_some_and(|ability| {
                    ability.event_condition.as_ref()
                        == Some(
                            &json!({"field":"controller","op":"eq","value":"$source.controller"}),
                        )
                })))
        || ctx.schema_version < 6
        || ctx.instruction_child_depth != 0
        || !is_creature_target_list(targets)
        || str_field(map, "counter") != Some("+1/+1")
        || str_field(map, "card") != Some("$target.0")
    {
        return Ok(None);
    }
    require_exact_keys(map, &["op", "amount", "card", "counter", "source"])?;
    let fail = || err("derived counter amount lacks its exact creature target and source frame");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    if ctx.current_instruction_index != Some(0)
        || str_field(map, "op") != Some("place_counters")
        || str_field(map, "source") != Some("$source")
        || ability.effects.first().and_then(Value::as_object) != Some(map)
        || !has_all_caps(
            ctx,
            &[
                "counter.producer.fixed_effect",
                "quantity_expression.declared_effect_amount",
                "target.revalidate_resolution",
            ],
        )
    {
        return Err(fail());
    }
    let amount = if kind == Some("current_controller_life_effect_amount") {
        let binding = raw
            .get("binding_id")
            .and_then(Value::as_str)
            .filter(|id| !id.is_empty() && id.trim() == *id)
            .ok_or_else(fail)?;
        if !is_event_zone(ctx, "activate", "battlefield")
            || !ability
                .cost_schema
                .as_ref()
                .and_then(|cost| cost.get("loyalty_delta"))
                .and_then(Value::as_i64)
                .is_some_and(|cost| cost < 0)
            || !has_all_caps(
                ctx,
                &[
                    "quantity_expression.current_controller_life",
                    "quantity_expression.current_player_value",
                ],
            )
            || *raw
                != json!({"binding_id":binding,"coefficient":1,
                "kind":"current_controller_life_effect_amount","schema_version":1})
        {
            return Err(fail());
        }
        AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::ControllerLifeTotal,
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        }
    } else if origin == Some("cast_mana_color_count") {
        if !is_spell_source(ctx)
            || !has_all_caps(
                ctx,
                &[
                    "quantity_expression.scalar_effect_amount",
                    "quantity_expression.spent_mana_color_count",
                ],
            )
            || *raw
                != json!({"binding_id":null,"characteristic":null,"coefficient":1,
                "history_fact":null,"kind":"scalar_effect_amount","origin":"cast_mana_color_count","schema_version":6})
        {
            return Err(fail());
        }
        AmountExpr::Captured(BoundAmountRef::CastManaColorCount)
    } else {
        use _np_rules_native::game::artifacts::object_predicate::ControllerRelation;
        // Other families already own optional or nested event-counter operands.
        if !is_event_zone(ctx, "creature.dies", "battlefield") {
            return Ok(None);
        }
        let binding = raw
            .get("binding_id")
            .and_then(Value::as_str)
            .filter(|id| !id.is_empty() && id.trim() == *id)
            .ok_or_else(fail)?;
        if ability.effects.len() != 1
            || !matches!(targets, [TargetRequirement::Object { predicate }]
            if predicate.controller == ControllerRelation::ContextController)
            || ability.event_condition.as_ref()
                != Some(&json!({"field":"controller","op":"eq","value":"$source.controller"}))
            || !has_all_caps(
                ctx,
                &[
                    "quantity_expression.scalar_effect_amount",
                    "trigger.event.normalized_zone_change",
                ],
            )
            || *raw
                != json!({"binding_id":binding,"characteristic":"power","coefficient":1,
                "history_fact":null,"kind":"scalar_effect_amount","origin":"event_object_characteristic","schema_version":1})
        {
            return Err(fail());
        }
        AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
            characteristic: PaidObjectCharacteristic::Power,
            read: ObjectRead::CurrentOrDeparture,
        })
    };
    Ok(Some(Operation::AddCountersAmount {
        target: 0,
        kind: CounterKind::PlusOnePlusOne,
        amount,
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    #[test]
    fn derived_counters_use_checked_live_life_or_cast_spend() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let mut ability = AbilityIR {
            event: "activate".into(),
            active_zone: "battlefield".into(),
            cost_schema: Some(json!({"loyalty_delta":-8})),
            capability_dependencies: [
                "counter.producer.fixed_effect",
                "quantity_expression.declared_effect_amount",
                "target.revalidate_resolution",
                "quantity_expression.current_controller_life",
                "quantity_expression.current_player_value",
            ]
            .into_iter()
            .map(str::to_owned)
            .collect(),
            ..Default::default()
        };
        let mut effect = json!({"op":"place_counters","amount":{
            "binding_id":"life:fixture","coefficient":1,
            "kind":"current_controller_life_effect_amount","schema_version":1
        },"card":"$target.0","counter":"+1/+1","source":"$source"});
        let check = |effect: &Value, ability: &AbilityIR| {
            let mut context = LoweringContext::new(&record, &program, 6).for_instruction(0);
            context.current_ability = Some(ability);
            lower(
                &context,
                effect.as_object().unwrap(),
                &[TargetRequirement::Creature],
            )
        };
        ability.effects = vec![effect.clone()];
        assert!(
            matches!(check(&effect,&ability).unwrap(), Some(Operation::AddCountersAmount {
            target:0, amount:AmountExpr::PublicQuery { quantity, .. }, ..
        }) if quantity.domain == QueryDomain::ControllerLifeTotal)
        );
        ability.cost_schema = Some(json!({"loyalty_delta":1}));
        assert!(check(&effect, &ability).is_err());

        effect["amount"] = json!({"binding_id":null,"characteristic":null,"coefficient":1,
            "history_fact":null,"kind":"scalar_effect_amount","origin":"cast_mana_color_count","schema_version":6});
        ability.event = "resolve".into();
        ability.active_zone = "stack".into();
        ability.cost_schema = None;
        ability.effects = vec![effect.clone()];
        ability.capability_dependencies.extend([
            "quantity_expression.scalar_effect_amount".to_owned(),
            "quantity_expression.spent_mana_color_count".to_owned(),
        ]);
        assert!(matches!(
            check(&effect, &ability).unwrap(),
            Some(Operation::AddCountersAmount {
                target: 0,
                amount: AmountExpr::Captured(BoundAmountRef::CastManaColorCount),
                ..
            })
        ));
        ability.capability_dependencies.pop();
        assert!(check(&effect, &ability).is_err());
    }
}
