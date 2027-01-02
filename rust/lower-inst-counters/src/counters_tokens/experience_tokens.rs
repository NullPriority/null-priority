//! Upkeep token quantity from the resolving controller's current experience.
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::quantity::{
    AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
};
use np_card_program::artifacts::{ObjectPredicate, TokenDefinition};
use serde_json::{Map, Value, json};

use np_lowering_input::context::{LoweringContext, LoweringResult, err};
use np_lower_tokens::tokens::register_token;

pub fn lower(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    let failure =
        || err("experience tokens require the exact untargeted controller upkeep instruction");
    let (Some(ability), Some(face)) = (ctx.current_ability, ctx.face) else {
        return Err(failure());
    };
    let effect = json!({"op":"create_token","controller":"$controller","quantity":1,"name":"Ally Token",
    "controller_experience_token_quantity":1,"characteristics":{
        "colors":["W"],"literal_token_name_version":1,"power":"1","toughness":"1",
        "type_line":"Token Creature — Ally",
    }});
    let line = ability
        .source_line()
        .and_then(|line| line.checked_sub(1))
        .ok_or_else(failure)?;
    if ctx.schema_version != 6
        || !ctx.is_current_face(ability)
        || ctx.record.is_multiface()
        || face.oracle_text != ctx.record.oracle_text
        || face.oracle_text.lines().nth(line as usize)
            != Some(concat!(
                "At the beginning of your upkeep, create a 1/1 white Ally creature token ",
                "for each experience counter you have.",
            ))
        || ability.ability_id != format!("trigger:front:n{}", line + 1)
        || ability.key != format!("{}:{}", ctx.record.oracle_id, ability.ability_id)
        || ctx.current_instruction_index != Some(0)
        || ctx.has_instruction_children()
        || ctx.current_mode.is_some()
        || ability.event != "step.begin"
        || ability.active_zone != "battlefield"
        || ability.target_schema.is_some()
        || !targets.is_empty()
        || ability.trigger_limit.is_some()
        || ability.event_condition.as_ref()
            != Some(&json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"step","op":"eq","value":"upkeep"},
            ]}))
        || ability.effects.as_slice() != std::slice::from_ref(&effect)
        || effect.as_object() != Some(map)
        || ![
            "token.creation.controller_upkeep_experience",
            "token.creation.fixed_definition",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
        ]
        .into_iter()
        .all(|cap| ability.has_capability(cap))
    {
        return Err(failure());
    }
    let mut fixed = map.clone();
    fixed.remove("controller_experience_token_quantity");
    let definition = hooks.lower_fixed_token(ctx, &Value::Object(fixed))?;
    Ok(Operation::CreateTokenAmount {
        token: register_token(derivatives, definition),
        amount: AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::ControllerExperienceCounters,
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        },
        recipient: None,
        tapped: false,
        attacking: false,
        cleanup: None,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};

    #[test]
    fn experience_token_upkeep_uses_current_controller_query_and_rejects_end_step() {
        let effect = json!({"op":"create_token","controller":"$controller","quantity":1,"name":"Ally Token",
        "controller_experience_token_quantity":1,"characteristics":{
            "colors":["W"],"literal_token_name_version":1,"power":"1","toughness":"1",
            "type_line":"Token Creature — Ally",
        }});
        let record = CardRecord {
            oracle_id: "00000000-0000-4000-8000-000000000002".into(),
            name: "Experience Token Fixture".into(),
            layout: "normal".into(),
            oracle_text: concat!(
                "At the beginning of your upkeep, create a 1/1 white Ally creature token ",
                "for each experience counter you have."
            )
            .into(),
            ..Default::default()
        };
        let mut program = CardProgram {
            oracle_id: record.oracle_id.clone(),
            faces: vec![FaceIR {
                face_id: "front".into(),
                name: record.name.clone(),
                oracle_text: record.oracle_text.clone(),
                ..Default::default()
            }],
            abilities: vec![AbilityIR {
                ability_id: "trigger:front:n1".into(),
                key: format!("{}:trigger:front:n1", record.oracle_id),
                face_id: Some("front".into()),
                event: "step.begin".into(),
                active_zone: "battlefield".into(),
                provenance: json!({"source_span":{"line":1}}),
                effects: vec![effect.clone()],
                event_condition: Some(json!({"all":[
                    {"field":"player","op":"eq","value":"$source.controller"},
                    {"field":"step","op":"eq","value":"upkeep"},
                ]})),
                capability_dependencies: [
                    "token.creation.controller_upkeep_experience",
                    "token.creation.fixed_definition",
                    "trigger.effect.fixed_event",
                    "trigger.placement.apnap",
                ]
                .into_iter()
                .map(str::to_owned)
                .collect(),
                ..Default::default()
            }],
            ..Default::default()
        };
        let check = |p: &CardProgram, node: &Value, derivatives: &mut Vec<TokenDefinition>| {
            let ctx = LoweringContext::new(&record, p, 6)
                .for_ability(&p.abilities[0])
                .unwrap()
                .for_instruction(0);
            lower(&ctx, node.as_object().unwrap(), &[], derivatives, &crate::test_hooks())
        };
        let mut tokens = Vec::new();
        assert!(matches!(
            check(&program, &effect, &mut tokens).unwrap(),
            Operation::CreateTokenAmount {
                amount: AmountExpr::PublicQuery {
                    quantity: QueryQuantity {
                        domain: QueryDomain::ControllerExperienceCounters,
                        reduction: QueryReduction::Count,
                        ..
                    },
                    read: ObjectRead::Current,
                },
                recipient: None,
                ..
            }
        ));
        assert_eq!(tokens.len(), 1);

        let mut forged = effect.clone();
        forged["controller_experience_token_quantity"] = json!(2);
        assert!(check(&program, &forged, &mut tokens).is_err());
        program.abilities[0].event_condition.as_mut().unwrap()["all"][1]["value"] =
            json!("end_step");
        assert!(check(&program, &effect, &mut tokens).is_err());
        assert_eq!(tokens.len(), 1);
    }
}
