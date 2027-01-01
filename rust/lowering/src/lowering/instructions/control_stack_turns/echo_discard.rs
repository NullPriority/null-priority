//! Checked discard price for the existing intervening-if echo subscription.
use crate::lowering::context::{LoweringContext, LoweringResult, err, exact_keys};
use crate::lowering::predicates::lower_object_predicate_ext;
use _np_rules_native::game::artifacts::instruction::OptionalPaymentCost;
use _np_rules_native::game::artifacts::object_predicate::{ObjectPredicate, SeatRelation};
use _np_rules_native::game::artifacts::{Operation, RecipientRef, TargetRequirement};
use _np_rules_native::game::state::Zone;
use serde_json::{Map, Value, json};

pub(super) fn lower(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let bad = || err("discard echo requires its exact controller upkeep, private hand and source");
    let ability = ctx.current_ability.ok_or_else(bad)?;
    if ctx.schema_version < 6
        || !ctx.has_capability("trigger.keyword.echo.discard_one")
        || !targets.is_empty()
        || ctx.has_instruction_children()
        || ctx.current_mode.is_some()
        || ctx.current_instruction_index != Some(0)
        || ability.event != "step.begin"
        || ability.active_zone != "battlefield"
        || ability.effects.len() != 1
        || ability.effects[0].as_object() != Some(map)
        || ability.event_condition.as_ref()
            != Some(&json!({"all":[
                {"field":"step","op":"eq","value":"upkeep"},
                {"field":"source_echo_control_condition","op":"truthy"}
            ]}))
        || !exact_keys(
            map,
            &["op", "payment", "player", "schema_version", "source"],
        )
        || map["op"] != "echo_upkeep"
        || map["player"] != "$controller"
        || map["source"] != "$source"
        || map["schema_version"].as_u64() != Some(2)
    {
        return Err(bad());
    }
    let payment = map["payment"].as_object().ok_or_else(bad)?;
    if !exact_keys(
        payment,
        &[
            "amount",
            "kind",
            "predicate",
            "requirements",
            "schema_version",
        ],
    ) || payment["amount"].as_u64() != Some(1)
        || payment["kind"] != "discard"
        || !payment["requirements"].is_null()
        || payment["schema_version"].as_u64() != Some(2)
        || payment["predicate"].get("zones") != Some(&json!(["hand"]))
    {
        return Err(bad());
    }
    let predicate = lower_object_predicate_ext(
        &payment["predicate"],
        Some(&[Zone::Hand]),
        None,
        None,
        ctx.schema_version,
        true,
        true,
        true,
    )?;
    if predicate
        != (ObjectPredicate {
            zones: vec![Zone::Hand],
            owner: Some(SeatRelation::ContextController),
            known_to_actor: Some(true),
            ..ObjectPredicate::default()
        })
    {
        return Err(bad());
    }
    Ok(Operation::OfferOptionalPayment {
        payer: RecipientRef::Controller,
        cost: OptionalPaymentCost::Discard {
            predicate,
            amount: 1,
        },
        mandatory: false,
        then_body: vec![],
        else_body: vec![Operation::SacrificeSource],
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    #[test]
    fn discard_echo_rejects_wrong_upkeep_owner_and_payment_count() {
        let effect = json!({"op":"echo_upkeep","player":"$controller","source":"$source","schema_version":2,
            "payment":{"amount":1,"kind":"discard","requirements":null,"schema_version":2,
                "predicate":{"owner":"$controller","known_to_actor":true,"zones":["hand"]}}
        });
        let mut ability = AbilityIR {
            event: "step.begin".into(),
            active_zone: "battlefield".into(),
            effects: vec![effect.clone()],
            event_condition: Some(json!({"all":[{"field":"step","op":"eq","value":"upkeep"},
                {"field":"source_echo_control_condition","op":"truthy"}]})),
            capability_dependencies: vec!["trigger.keyword.echo.discard_one".into()],
            ..Default::default()
        };
        let record = CardRecord::default();
        let program = CardProgram::default();
        let run = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower(&ctx, ability.effects[0].as_object().unwrap(), &[])
        };
        assert!(
            matches!(run(&ability).unwrap(),Operation::OfferOptionalPayment {
            payer:RecipientRef::Controller,cost:OptionalPaymentCost::Discard{amount:1,..},then_body,else_body,
            mandatory:false,
        } if then_body.is_empty() && else_body==[Operation::SacrificeSource])
        );
        ability.effects[0]["payment"]["amount"] = json!(2);
        assert!(run(&ability).is_err());
        ability.effects[0] = effect.clone();
        ability.effects[0]["payment"]["predicate"]["owner"] = json!("opponent");
        assert!(run(&ability).is_err());
        ability.effects[0] = effect;
        ability.event_condition.as_mut().unwrap()["all"][0]["value"] = json!("draw");
        assert!(run(&ability).is_err());
    }
}
