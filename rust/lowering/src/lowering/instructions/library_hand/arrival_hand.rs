//! Bind private hand-to-battlefield moves following the source's draw.

use super::{LoweringContext, LoweringResult, Map, Operation, TargetRequirement, Value, err};
use _np_rules_native::game::artifacts::{CardType, HandSelection, ObjectPredicate};
use _np_rules_native::game::state::Zone;
use serde_json::json;

pub(super) fn lower(
    ctx: &LoweringContext<'_>,
    effect: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    if effect.get("attacking_entry")==Some(&Value::Bool(true))
        && effect.get("schema_version").and_then(Value::as_u64)==Some(3)
    {
        use _np_rules_native::game::artifacts::HandAttackerFilter;
        let invalid = ||err("attacking hand arrival requires its exact source attack and private filter");
        let ability=ctx.current_ability.ok_or_else(invalid)?;
        let query=effect.get("query").ok_or_else(invalid)?;
        let exact=json!({"op":"put_card_from_hand","player":"$controller","query":query,
            "attacking_entry":true,"tapped":true,"schema_version":3});
        if ctx.schema_version!=6 || !targets.is_empty() || ctx.has_instruction_children()
            || ctx.current_mode.is_some() || ability.active_zone!="battlefield" || ability.event!="creature.attacks"
            || ability.target_schema.is_some() || !ability.modes.is_empty()
            || ability.effects.as_slice()!=[exact] || ability.effects[0].as_object()!=Some(effect)
            || !["combat.entry.selected_card_attacking","trigger.effect.fixed_event",
                "trigger.event.normalized_self_attack","trigger.placement.apnap",
                "zone.change.destination_replacement","zone.move.fixed_private_hand_choice"]
                .iter().all(|cap|ability.has_capability(cap))
        { return Err(invalid()); }
        let source=json!({"field":"card","op":"eq","value":"$source.ref"});
        let test=ability.event_condition.as_ref().ok_or_else(invalid)?;
        if *test!=source && !(ability.has_capability("trigger.condition.declared_attacker_total_power")
            && *test==json!({"all":[source.clone(),{"field":"declared_attacker_total_power","op":"gte","value":6}]}))
        {return Err(invalid());}
        let filter = if *query==json!({"kind":"controlled_attacking_creature_count_bounded_hand_creature","schema_version":1}) {
            if !ability.has_capability("state_query.permanent.mana_value_filter") || *test!=source {
                return Err(invalid());
            }
            HandAttackerFilter::AttackingCreatureCount
        } else {
            let predicate=crate::lowering::predicates::lower_object_predicate_ext(query,Some(&[Zone::Hand]),
                None,None,ctx.schema_version,false,false,false)?;
            let [subtype]=predicate.subtypes_all.as_slice() else {return Err(invalid());};
            if predicate!=(ObjectPredicate {zones:vec![Zone::Hand],types_all:vec![CardType::Creature],
                subtypes_all:vec![subtype.clone()],..Default::default()})
            {return Err(invalid());}
            HandAttackerFilter::Subtype {subtype:subtype.clone()}
        };
        return Ok(Some(Operation::SelectFromHand {instruction:HandSelection::PutAttacking {filter}}));
    }
    let land_bound = effect
        .get("query")
        .and_then(|v| v.get("kind"))
        .and_then(Value::as_str)
        == Some("controlled_land_count_bounded_hand_permanent");
    let subtype_life = effect
        .get("followup")
        .is_some_and(|v| v.get("land_subtype").is_some());
    if !land_bound && !subtype_life {
        return Ok(None);
    }
    let invalid =
        || err("private hand entry requires the exact drawing source and arrival contract");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    if ctx.schema_version != 6
        || !targets.is_empty()
        || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(1)
        || ability.active_zone != "battlefield"
        || ability.target_schema.is_some()
        || !ability.modes.is_empty()
        || !ability.has_capability("zone.move.fixed_private_hand_choice")
        || !matches!(ability.effects.as_slice(), [draw, put]
            if *draw == json!({"op":"draw","player":"$controller","count":1,"private":true})
                && put.as_object() == Some(effect))
        || effect.get("op").and_then(Value::as_str) != Some("put_card_from_hand")
        || effect.get("player").and_then(Value::as_str) != Some("$controller")
    {
        return Err(invalid());
    }
    if land_bound {
        if ability.event != "permanent.leave.self"
            || effect.len() != 4
            || effect.get("tapped").and_then(Value::as_bool) != Some(true)
            || !ability.has_capability("zone.move.departure_draw_land_bounded_permanent")
            || !ability.has_capability("state_query.permanent.mana_value_filter")
            || effect.get("query")
                != Some(&json!({
                    "kind":"controlled_land_count_bounded_hand_permanent","schema_version":1,
                }))
        {
            return Err(invalid());
        }
        return Ok(Some(Operation::SelectFromHand {
            instruction: HandSelection::PutLandCountBoundedPermanentTapped,
        }));
    }
    if ability.event != "permanent.enter.self"
        || effect.len() != 6
        || effect.get("schema_version").and_then(Value::as_u64) != Some(4)
        || effect.get("tapped").and_then(Value::as_bool) != Some(false)
        || !ability.has_capability("life.change.effect")
        || !ability.has_capability("state_query.permanent.public_state_predicate")
        || effect.get("followup") != Some(&json!({"amount":4,"land_subtype":"cave"}))
    {
        return Err(invalid());
    }
    let query = effect.get("query").ok_or_else(invalid)?;
    let predicate = crate::lowering::predicates::lower_object_predicate_ext(
        query,
        Some(&[Zone::Hand]),
        None,
        None,
        ctx.schema_version,
        false,
        false,
        false,
    )?;
    if predicate
        != (ObjectPredicate {
            zones: vec![Zone::Hand],
            types_all: vec![CardType::Land],
            ..Default::default()
        })
    {
        return Err(invalid());
    }
    Ok(Some(Operation::SelectFromHand {
        instruction: HandSelection::PutLandWithSubtypeLife {
            subtype: "cave".into(),
            amount: 4,
        },
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    #[test]
    fn private_arrival_effects_bind_the_preceding_draw_and_exact_trigger() {
        let draw = json!({"op":"draw","player":"$controller","count":1,"private":true});
        let mut put = json!({"op":"put_card_from_hand","player":"$controller","tapped":true,
            "query":{"kind":"controlled_land_count_bounded_hand_permanent","schema_version":1}});
        let mut ability = AbilityIR {
            event: "permanent.leave.self".into(),
            active_zone: "battlefield".into(),
            effects: vec![draw.clone(), put.clone()],
            capability_dependencies: vec![
                "zone.move.fixed_private_hand_choice".into(),
                "zone.move.departure_draw_land_bounded_permanent".into(),
                "state_query.permanent.mana_value_filter".into(),
            ],
            ..Default::default()
        };
        let (record, program) = (CardRecord::default(), CardProgram::default());
        let choose = |ability: &AbilityIR, effect: &Value| {
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(ability);
            ctx.current_instruction_index = Some(1);
            lower(&ctx, effect.as_object().unwrap(), &[])
        };
        assert_eq!(
            choose(&ability, &put).unwrap(),
            Some(Operation::SelectFromHand {
                instruction: HandSelection::PutLandCountBoundedPermanentTapped,
            })
        );
        ability.effects[0]["count"] = json!(2);
        assert!(choose(&ability, &put).is_err());
        put = json!({"op":"put_card_from_hand","player":"$controller","tapped":false,"schema_version":4,
            "query":{"zones":["hand"],"types_all":["land"]},"followup":{"amount":4,"land_subtype":"cave"}});
        ability.effects = vec![draw, put.clone()];
        ability.event = "permanent.enter.self".into();
        ability.capability_dependencies.extend([
            "life.change.effect".into(),
            "state_query.permanent.public_state_predicate".into(),
        ]);
        assert_eq!(
            choose(&ability, &put).unwrap(),
            Some(Operation::SelectFromHand {
                instruction: HandSelection::PutLandWithSubtypeLife {
                    subtype: "cave".into(),
                    amount: 4
                },
            })
        );
        ability.event = "permanent.leave.self".into();
        assert!(choose(&ability, &put).is_err());
    }
}
