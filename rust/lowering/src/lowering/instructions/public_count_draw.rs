//! Closed draw sequences sharing one captured public quantity.

use crate::lowering::context::{LoweringContext, LoweringResult};
use _np_rules_native::game::artifacts::{Operation, TargetRequirement};
use _np_rules_native::game::artifacts::action_targets::TargetGroup;
use _np_rules_native::game::artifacts::instruction::PublicDrawCount;
use serde_json::{Value, json};

fn query(zone: &str, card_type: &str) -> Value {
    json!({"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
        "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
        "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
        "types_all":[card_type],"types_any":[],"zones":[zone]})
}

fn targeted_query(domain: bool) -> Value {
    let mut quantity = json!({"counter_name":null,"exclude_attached_object":false,
        "exclude_source":false,"schema_version":1,"scope":"controller_zone",
        "query":query("graveyard","creature")});
    if domain {
        quantity["schema_version"] = json!(2);
        quantity["query"] = query("battlefield","land");
        quantity["mana_colors"] = json!([]);
        quantity["multiplier"] = json!(1);
        quantity["offset"] = json!(0);
        quantity["reduction"] = json!("distinct_basic_land_types");
    }
    json!({"kind":"target_player_public_query_amount","schema_version":if domain {1} else {3},
        "target_index":0,"amount":{"coefficient":1,"kind":"public_query_effect_amount",
            "quantity":quantity,"schema_version":1}})
}

fn draw(count: &Value, player: &str) -> Value {
    json!({"op":"draw","player":player,"count":count,"private":true})
}
fn loss(amount: &Value, player: &str) -> Value {
    json!({"op":"lose_life","player":player,"amount":amount})
}

fn artifact_count(binding: &str) -> Value {
    json!({"binding_id":binding,"coefficient":1,"kind":"public_query_effect_amount",
        "schema_version":2,"quantity":{"counter_name":null,"exclude_attached_object":false,
            "exclude_source":false,"query":query("battlefield","artifact"),
            "schema_version":1,"scope":"controller_zone"}})
}

pub(crate) fn is_departing_creature_token_result(ctx: &LoweringContext<'_>, ability: &crate::lowering::input::AbilityIR) -> bool {
    ctx.schema_version == 6 && ability.event == "permanent.leave" && ability.active_zone == "battlefield"
        && ability.target_schema.is_none() && ability.modes.is_empty() && ability.trigger_limit.is_none()
        && ["life.change.effect","trigger.effect.fixed_event","trigger.event.normalized_zone_change",
            "trigger.event.state_qualified_zone_change","trigger.placement.apnap",
            "trigger.result.departing_creature_token_attack_branch","zone.draw.library_to_hand"]
            .into_iter().all(|cap| ability.has_capability(cap))
        && ability.event_condition.as_ref() == Some(&json!({"all":[
            {"field":"previous_controller","op":"eq","value":"$source.controller"},
            {"field":"types","op":"contains_any","value":["creature"]},
            {"field":"token","op":"eq","value":true},
            {"field":"permanent_state_version","op":"eq","value":1}
        ]}))
        && ability.effects == [json!({"count":1,"departing_token_attack_state_result":1,
            "op":"draw","player":"$controller","private":true})]
}

pub(crate) fn lower(
    ctx: &LoweringContext<'_>, targets: &[TargetRequirement], groups: &[TargetGroup],
) -> LoweringResult<Option<Operation>> {
    let Some(ability) = ctx.current_ability else { return Ok(None) };
    if targets.is_empty() && groups.is_empty() && is_departing_creature_token_result(ctx, ability) {
        return Ok(Some(Operation::DrawByPublicCount { quantity: PublicDrawCount::DepartingCreatureToken }));
    }
    if ctx.schema_version != 6 || !groups.is_empty() || !ability.modes.is_empty()
        || ctx.current_mode.is_some() || !ability.has_capability("zone.draw.library_to_hand")
        || !matches!(ability.effects.as_slice(), [first, ..] if first["op"] == "draw" && first["count"].is_object())
    {
        return Ok(None);
    }
    let body = ability.effects.as_slice();
    let has = |caps: &[&str]| caps.iter().all(|cap| ability.has_capability(cap));
    if targets.is_empty() && ability.event == "step.begin" && ability.active_zone == "battlefield"
        && has(&["quantity_expression.opponents_at_public_hand_threshold","permanent.class.fixed_lifecycle"])
        && body == [draw(&json!({"kind":"draw_step_opponents_at_most_one_card","schema_version":1}), "$controller")]
    {
        return Ok(Some(Operation::DrawByPublicCount { quantity: PublicDrawCount::OpponentsWithAtMostOneCard }));
    }
    if targets != [TargetRequirement::Player] || !has(&["target.revalidate_resolution"]) {
        return Ok(None);
    }
    let target_query = &["quantity_expression.target_player_public_query","quantity_expression.public_query_effect_amount"];
    let quantity = match (ability.event.as_str(), ability.active_zone.as_str()) {
        ("creature.dies.self", "battlefield") if has(target_query) && has(&["life.change.effect","trigger.event.normalized_zone_change"])
            && body == [draw(&targeted_query(false), "$controller"), loss(&targeted_query(false), "$controller")] =>
                PublicDrawCount::TargetGraveyardCreaturesThenControllerLifeLoss,
        ("resolve", "stack") if has(target_query) && body == [draw(&targeted_query(true), "$target.0")] =>
            PublicDrawCount::TargetBasicLandTypes,
        ("resolve", "stack") => {
            let half = json!({"kind":"half_quantity","schema_version":1,"divisor":2,"rounding":"up"});
            if has(&["zone.draw.half_library","life.loss.half_current_player","life.change.effect",
                "resolution.effect.fixed_target_player_sequence"])
                && body == [draw(&half, "$target.0"), loss(&half, "$target.0")]
            {
                PublicDrawCount::TargetHalfLibraryThenHalfLife
            } else if has(&["quantity_expression.declared_effect_amount","quantity_expression.public_query_effect_amount",
                "life.change.effect","resolution.effect.fixed_target_player_sequence"])
                && body[0]["count"]["binding_id"].as_str().is_some_and(|binding|
                    !binding.is_empty() && binding.trim() == binding
                        && body == [draw(&artifact_count(binding), "$target.0"), loss(&artifact_count(binding), "$target.0")])
            {
                PublicDrawCount::ControllerArtifactsThenTargetLifeLoss
            } else {
                return Ok(None);
            }
        }
        _ => return Ok(None),
    };
    Ok(Some(Operation::DrawByPublicCount { quantity }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};

    #[test]
    fn public_draw_and_life_share_exact_binding_and_target_scope() {
        let amount = artifact_count("front:n1:x");
        let mut program = CardProgram {
            faces: vec![FaceIR { face_id: "front".into(), ..Default::default() }],
            abilities: vec![AbilityIR {
                face_id: Some("front".into()), event: "resolve".into(), active_zone: "stack".into(),
                capability_dependencies: ["zone.draw.library_to_hand","target.revalidate_resolution",
                    "quantity_expression.declared_effect_amount","quantity_expression.public_query_effect_amount",
                    "life.change.effect","resolution.effect.fixed_target_player_sequence"].into_iter()
                    .map(str::to_owned).collect(),
                effects: vec![draw(&amount, "$target.0"), loss(&amount, "$target.0")],
                ..Default::default()
            }],
            ..Default::default()
        };
        let record = CardRecord::default();
        let check = |program: &CardProgram, target: TargetRequirement| {
            let ctx = LoweringContext::new(&record, program, 6)
                .for_ability(&program.abilities[0]).unwrap();
            lower(&ctx, &[target], &[]).unwrap()
        };
        assert!(matches!(check(&program, TargetRequirement::Player),
            Some(Operation::DrawByPublicCount { quantity: PublicDrawCount::ControllerArtifactsThenTargetLifeLoss })));
        assert!(check(&program, TargetRequirement::OpponentPlayer).is_none());
        program.abilities[0].effects[1]["amount"]["binding_id"] = json!("front:n1:y");
        assert!(check(&program, TargetRequirement::Player).is_none());
    }
}
