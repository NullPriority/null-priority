//! Source-paired first-draw public disclosure and triggered results.

use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult};
use np_lowering_input::input::AbilityIR;
use np_card_program::artifacts::{AbilityKind, EntryRule, TriggerEvent};
use serde_json::{Value, json};

fn base(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> bool {
    ctx.schema_version == 6 && ability.active_zone == "battlefield"
        && ability.trust_level == "trusted" && !ability.requires_arbiter
        && ability.target_schema.is_none() && ability.cost_schema.is_none()
        && ability.trigger_limit.is_none() && ability.modes.is_empty()
        && ability.has_capability("zone.draw.reveal_as_drawn")
}

fn exact_static(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> bool {
    base(ctx, ability) && ability.event == "draw.reveal_as_drawn"
        && ability.effects.is_empty() && ability.event_condition.is_none()
        && ability.handlers == [json!({
            "event":"draw.reveal_as_drawn","handler_id":"action.draw.reveal-first.v1","schema_version":1,
            "condition":{"affected_player_relation":"source_controller","draw_ordinal":1,"turn_relation":"any"},
            "reveal":{"optional":false,"public":true}
        })]
}

fn exact_trigger(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> Option<bool> {
    if !base(ctx, ability) || ability.event != "card.draw.revealed_by_source"
        || !ability.handlers.is_empty()
        || !ability.has_capability("trigger.placement.apnap")
        || !ability.has_capability("zone.draw.library_to_hand")
        || ability.effects != [json!({"op":"draw","player":"$controller","count":1,"private":true})]
    {
        return None;
    }
    let condition = ability.event_condition.as_ref()?;
    let same_source = json!({"field":"reveal_source_object_id","op":"eq","value":"$source.object_id"});
    for basic_land in [false, true] {
        let mut clauses = vec![same_source.clone(), json!({
            "field":"revealed_card_types","op":"contains_any",
            "value":[if basic_land {"land"} else {"creature"}],
        })];
        if basic_land {
            clauses.push(json!({"field":"revealed_card_supertypes","op":"contains_any","value":["basic"]}));
        }
        if condition == &json!({"all":Value::Array(clauses)}) {
            return Some(basic_land);
        }
    }
    None
}

pub fn lower_static(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> LoweringResult<AbilityKind> {
    if !exact_static(ctx, ability) || ctx.program.abilities.iter().filter(|other|
        ctx.is_current_face(other) && exact_trigger(ctx, other).is_some()).count() != 1
    {
        return Err(LoweringError::native("first-draw reveal requires one paired source trigger"));
    }
    Ok(AbilityKind::Entry { rule: EntryRule::RevealFirstDraw })
}

pub fn lower_trigger(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> LoweringResult<AbilityKind> {
    let basic_land = exact_trigger(ctx, ability)
        .filter(|_| ctx.program.abilities.iter().filter(|other|
            ctx.is_current_face(other) && exact_static(ctx, other)).count() == 1)
        .ok_or_else(|| LoweringError::native("revealed first draw requires its exact same-source static rule"))?;
    Ok(AbilityKind::Triggered { event: TriggerEvent::FirstDrawRevealed { basic_land } })
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord, FaceIR};

    #[test]
    fn first_draw_reveal_requires_same_face_static_and_exact_result() {
        let mut rule = AbilityIR {
            face_id: Some("front".into()), event: "draw.reveal_as_drawn".into(),
            active_zone: "battlefield".into(), trust_level: "trusted".into(),
            capability_dependencies: vec!["zone.draw.reveal_as_drawn".into()],
            handlers: vec![json!({
                "event":"draw.reveal_as_drawn","handler_id":"action.draw.reveal-first.v1","schema_version":1,
                "condition":{"affected_player_relation":"source_controller","draw_ordinal":1,"turn_relation":"any"},
                "reveal":{"optional":false,"public":true}
            })],
            ..AbilityIR::default()
        };
        let trigger = AbilityIR {
            face_id: Some("front".into()), event: "card.draw.revealed_by_source".into(),
            active_zone: "battlefield".into(), trust_level: "trusted".into(),
            capability_dependencies: [
                "zone.draw.reveal_as_drawn", "trigger.placement.apnap", "zone.draw.library_to_hand"
            ].into_iter().map(str::to_owned).collect(),
            event_condition: Some(json!({"all":[
                {"field":"reveal_source_object_id","op":"eq","value":"$source.object_id"},
                {"field":"revealed_card_types","op":"contains_any","value":["land"]},
                {"field":"revealed_card_supertypes","op":"contains_any","value":["basic"]}
            ]})),
            effects: vec![json!({"op":"draw","player":"$controller","count":1,"private":true})],
            ..AbilityIR::default()
        };
        let record = CardRecord::default();
        let mut program = CardProgram {
            faces: vec![FaceIR { face_id: "front".into(), ..FaceIR::default() }],
            abilities: vec![rule.clone(), trigger],
            ..CardProgram::default()
        };
        let lower = |program: &CardProgram| {
            let ctx = LoweringContext::new(&record, program, 6);
            (lower_static(&ctx, &program.abilities[0]), lower_trigger(&ctx, &program.abilities[1]))
        };
        assert!(matches!(lower(&program), (Ok(AbilityKind::Entry { rule: EntryRule::RevealFirstDraw }),
            Ok(AbilityKind::Triggered { event: TriggerEvent::FirstDrawRevealed { basic_land: true } }))));
        rule.handlers[0]["reveal"]["optional"] = json!(true);
        program.abilities[0] = rule;
        assert!(matches!(lower(&program), (Err(_), Err(_))));
    }
}
