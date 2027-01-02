//! Authored declaration-bound token results.

use serde_json::{Map, Value, json};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::recipient::{OptionalControlled, RecipientRef};

use np_lowering_input::context::{LoweringContext, LoweringResult, err};
use np_lower_tokens::tokens::register_token;

fn checked_root(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    condition: Value,
) -> bool {
    ctx.schema_version >= 6
        && ctx.current_instruction_index == Some(0)
        && ctx.instruction_child_depth == 0
        && ctx.current_mode.is_none()
        && targets.is_empty()
        && ctx.current_ability.is_some_and(|ability| {
            ability.event == "combat.player_attacked"
                && ability.active_zone == "battlefield"
                && ability.event_condition.as_ref() == Some(&condition)
                && ability.target_schema.is_none()
                && ability.cost_schema.is_none()
                && ability.trigger_limit.is_none()
                && ability.destination.is_none()
                && ability.handlers.is_empty()
                && ability.modes.is_empty()
                && !ability.has_coverage("one_or_more_event_batch")
                && !ability.has_coverage("intervening_condition")
                && matches!(ability.effects.as_slice(), [root] if root.as_object() == Some(map))
                && [
                    "token.creation.fixed_definition",
                    "trigger.effect.fixed_event",
                    "trigger.event.direct_player_attack",
                    "trigger.event.normalized_public_action",
                    "trigger.placement.apnap",
                ]
                .iter()
                .all(|capability| ability.has_capability(capability))
        })
}

fn token(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    derivatives: &mut Vec<TokenDefinition>,
    attacking: bool,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    let mut fixed = map.clone();
    let version = fixed.remove("attacker_declared_defender_token_version");
    if (if attacking {
        version.as_ref().and_then(Value::as_u64) != Some(1)
    } else {
        version.is_some()
    }) || fixed.len() != 6
        || fixed.get("op").and_then(Value::as_str) != Some("create_token")
        || fixed.get("quantity").and_then(Value::as_u64) != Some(1)
        || fixed.get("tapped").and_then(Value::as_bool) != Some(true)
        || fixed.get("controller").and_then(Value::as_str) != Some("$context.player")
        || !fixed.contains_key("characteristics")
        || !fixed.contains_key("name")
    {
        return Err(err(
            "declared attacker token requires one exact tapped token definition",
        ));
    }
    fixed.remove("tapped");
    fixed.insert("controller".into(), json!("$controller"));
    let definition = hooks.lower_fixed_token(ctx, &Value::Object(fixed))?;
    Ok(Operation::CreateDeclaredAttackerToken {
        token: register_token(derivatives, definition),
        attacking,
    })
}

pub fn mandatory(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    if !ctx.has_capability("token.creation.attacker_declared_defender")
        || !checked_root(
            ctx,
            map,
            targets,
            json!({
                "field": "defender_is_source_opponent", "op": "eq", "value": true,
            }),
        )
    {
        return Err(err(
            "attacking token requires the original direct attack on an opponent",
        ));
    }
    token(ctx, map, derivatives, true, hooks)
}

pub fn optional(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    if map.len() != 3
        || map.get("op").and_then(Value::as_str) != Some("offer_optional_effect")
        || map.get("player").and_then(Value::as_str) != Some("$context.player")
        || !ctx.has_capability("effect.choice.optional_fixed")
        || !checked_root(
            ctx,
            map,
            targets,
            json!({
                "field": "source_attached_player", "op": "eq", "value": "$context.defender",
            }),
        )
    {
        return Err(err(
            "optional token requires the original attack on the attached player",
        ));
    }
    let child = match map
        .get("effects")
        .and_then(Value::as_array)
        .map(Vec::as_slice)
    {
        Some([value]) => value.as_object(),
        _ => None,
    }
    .ok_or_else(|| err("optional attack token requires exactly one child"))?;
    let child_ctx = ctx.with_instruction_child(
        np_card_program::artifacts::instruction_path::InstructionBranch::Optional,
        0,
    );
    Ok(Operation::OptionalControlled {
        optional: OptionalControlled {
            actor: RecipientRef::ContextPlayer,
            body: vec![token(&child_ctx, child, derivatives, false, hooks)?],
        },
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use np_card_program::artifacts::AbilityKind;
    use np_card_program::artifacts::trigger::TriggerEvent;
    use np_card_program::event_spec::{AttackSubject, PlayerAttackedDefender, Timing};

    #[test]
    #[ignore = "requires unextracted np-lowering::instructions::lower_instruction*"]
    fn lowers_only_exact_declared_attacker_token_frames() {
        let record = CardRecord {
            oracle_id: "a920fc25-f03d-4a20-9890-a57138365891".into(),
            name: "Declaration witness".into(),
            ..Default::default()
        };
        let program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".into(),
                name: record.name.clone(),
                ..Default::default()
            }],
            ..Default::default()
        };
        for (attacking, condition, body, expected_defender) in [
            (
                true,
                json!({"field":"defender_is_source_opponent","op":"eq","value":true}),
                json!({"attacker_declared_defender_token_version":1,"characteristics":{
                    "colors":["W","B"],"keywords":["Flying"],"literal_token_name_version":1,
                    "power":"2","toughness":"1","type_line":"Token Creature — Inkling"
                },"controller":"$context.player","name":"Inkling Token","op":"create_token","quantity":1,"tapped":true}),
                PlayerAttackedDefender::Opponent,
            ),
            (
                false,
                json!({"field":"source_attached_player","op":"eq","value":"$context.defender"}),
                json!({"effects":[{"characteristics":{
                    "colors":["B"],"literal_token_name_version":1,"power":"2","toughness":"2",
                    "type_line":"Token Creature — Zombie"
                },"controller":"$context.player","name":"Zombie Token","op":"create_token","quantity":1,"tapped":true}],
                    "op":"offer_optional_effect","player":"$context.player"}),
                PlayerAttackedDefender::AttachedPlayer,
            ),
        ] {
            let mut ability = AbilityIR {
                face_id: Some("front".into()),
                ability_id: "trigger:front:n1".into(),
                key: format!("{}:trigger:front:n1", record.oracle_id),
                event: "combat.player_attacked".into(),
                active_zone: "battlefield".into(),
                event_condition: Some(condition),
                effects: vec![body],
                trust_level: "trusted".into(),
                coverage: vec!["current_ability_fragment_required".into()],
                capability_dependencies: [
                    "effect.choice.optional_fixed",
                    "token.creation.attacker_declared_defender",
                    "token.creation.fixed_definition",
                    "trigger.effect.fixed_event",
                    "trigger.event.direct_player_attack",
                    "trigger.event.normalized_public_action",
                    "trigger.placement.apnap",
                ]
                .map(str::to_owned)
                .to_vec(),
                ..Default::default()
            };
            let base = LoweringContext::new(&record, &program, 6);
            let ctx = base.for_ability(&ability).unwrap().for_instruction(0);
            assert!(
                matches!(crate::test_hooks().lower_trigger(&ctx, &ability).unwrap(),
                Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) })
                    if matches!(&sub.timing, Timing::Attack {
                        subject: AttackSubject::PlayerAttacked { defender, per_player: true, .. },
                    } if defender == &expected_defender))
            );
            let mut derivatives: Vec<TokenDefinition> = Vec::new();
            let lowered: LoweringResult<Operation> =
                unreachable!("ignored: requires unextracted np-lowering::instructions::lower_instruction_with_derivatives");
            let lowered = lowered.unwrap();
            let [derivative] = derivatives.as_slice() else {
                panic!("one fixed token definition");
            };
            let exact = Operation::CreateDeclaredAttackerToken {
                token: derivative.id.clone(),
                attacking,
            };
            assert_eq!(derivative.instruction_path.is_some(), !attacking);
            if attacking {
                assert_eq!(lowered, exact);
                ability.effects[0]["tapped"] = json!(false);
            } else {
                assert_eq!(
                    lowered,
                    Operation::OptionalControlled {
                        optional: OptionalControlled {
                            actor: RecipientRef::ContextPlayer,
                            body: vec![exact]
                        },
                    }
                );
                ability.effects[0]["effects"][0]["tapped"] = json!(false);
            }
            let ctx = base.for_ability(&ability).unwrap().for_instruction(0);
            assert!(
                unreachable!("ignored: requires unextracted np-lowering::instructions::lower_instruction")
            );
        }
    }
}
