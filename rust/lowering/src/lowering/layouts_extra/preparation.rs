//! Printed Prepared keyword evidence from a primary face's executable source result.


pub(in crate::lowering) fn lower_prepare_target(
    ctx: &crate::lowering::context::LoweringContext<'_>,
    map: &serde_json::Map<String, serde_json::Value>,
    targets: &[_np_rules_native::game::artifacts::TargetRequirement],
    _derivatives: &mut Vec<_np_rules_native::game::artifacts::TokenDefinition>,
) -> crate::lowering::context::LoweringResult<_np_rules_native::game::artifacts::Operation> {
    use crate::lowering::context::err;
    use _np_rules_native::game::artifacts::Operation;
    use serde_json::json;

    let fail = || err("target preparation requires its exact single battlefield creature activation");
    let source = ctx.current_ability.ok_or_else(fail)?;
    let schema = json!({
        "categories": ["permanent"], "count": 1, "types_any": ["creature"],
        "zones": ["battlefield"],
    });
    let exact = json!({"op": "target_creature_become_prepared", "card": "$target.0"});
    if ctx.schema_version < 6
        || !ctx.is_current_face(source)
        || ctx.current_instruction_index != Some(0)
        || ctx.current_mode.is_some()
        || ctx.has_instruction_children()
        || source.event != "activate"
        || source.active_zone != "battlefield"
        || source.target_schema.as_ref() != Some(&schema)
        || source.effects.as_slice() != std::slice::from_ref(&exact)
        || exact.as_object() != Some(map)
        || ![
            "card.preparation.source_result",
            "card.preparation.target_creature",
            "target.revalidate_resolution",
        ].into_iter().all(|capability| source.has_capability(capability))
        || crate::lowering::targets::lower_targets(ctx, &schema)?.as_slice() != targets
    {
        return Err(fail());
    }
    Ok(Operation::PrepareTarget { target: 0 })
}

use _np_rules_native::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAccess, ActivationResult, CardFaceDefinition,
    Operation,
};
use serde_json::Value;

use crate::lowering::context::LoweringContext;

#[cfg(test)]
mod target_tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    #[test]
    fn target_prepare_lowering_requires_the_exact_battlefield_creature_slot() {
        let record = CardRecord::default();
        let program = CardProgram { faces: vec![FaceIR { face_id: "front".into(), ..Default::default() }],
            ..Default::default() };
        let node = json!({"op": "target_creature_become_prepared", "card": "$target.0"});
        let schema = json!({"categories": ["permanent"], "count": 1, "types_any": ["creature"],
            "zones": ["battlefield"]});
        let mut ability = AbilityIR {
            event: "activate".into(), active_zone: "battlefield".into(), face_id: Some("front".into()),
            target_schema: Some(schema.clone()), effects: vec![node.clone()],
            capability_dependencies: [
                "card.preparation.source_result", "card.preparation.target_creature",
                "target.revalidate_resolution",
            ].map(str::to_owned).to_vec(),
            ..Default::default()
        };
        let lower = |ability: &AbilityIR, effect: &Value| {
            let ctx = LoweringContext::new(&record, &program, 6).for_ability(ability).unwrap().for_instruction(0);
            let targets = crate::lowering::targets::lower_targets(&ctx, &schema).unwrap();
            lower_prepare_target(&ctx, effect.as_object().unwrap(), &targets, &mut vec![])
        };
        assert_eq!(lower(&ability, &node).unwrap(), Operation::PrepareTarget { target: 0 });
        let mut wrong_slot = node.clone();
        wrong_slot["card"] = json!("$target.1");
        ability.effects = vec![wrong_slot.clone()];
        assert!(lower(&ability, &wrong_slot).is_err());
        ability.effects = vec![node.clone()];
        ability.target_schema.as_mut().unwrap()["types_any"] = json!(["artifact"]);
        assert!(lower(&ability, &node).is_err());
    }
}

/// The other source of preparation is a checked entry replacement. A
/// self-preparation clause owns its keyword once its actual front-face body
/// prepares this exact inset, which must have a separately lowered spell.
pub(crate) fn has_source_result(
    ctx: &LoweringContext<'_>,
    front: &str,
    abilities: &[AbilityDefinition],
    inset: &CardFaceDefinition,
) -> bool {
    if ctx.schema_version < 6 || ctx.record.layout != "prepare" || front == inset.face_id {
        return false;
    }
    let Some(spell) = inset.abilities.first() else {
        return false;
    };
    if !matches!(spell.kind, AbilityKind::Spell)
        || spell.id != format!("{}:spell:{}", ctx.record.oracle_id, inset.face_id)
        || spell.instructions.is_empty()
    {
        return false;
    }
    ctx.program.abilities.iter().any(|source| {
        if source.resolved_face_id() != Some(front)
            || source.active_zone != "battlefield"
            || !source.has_capability("card.preparation.source_result")
            || source.trust_level != "trusted"
            || source.requires_arbiter
            || source.source_line().is_none()
        {
            return false;
        }
        let mut hosts = abilities.iter().filter(|host| host.id == source.key);
        let Some(host) = hosts.next() else {
            return false;
        };
        if hosts.next().is_some() || !host.target_groups.is_empty() || host.has_mode_shape() {
            return false;
        }
        let prepares_inset = |node: &Value| {
            node.get("op").and_then(Value::as_str) == Some(super::OP_PREPARE_SOURCE)
                && super::validate_prepare_source_effect(ctx, node)
                    .ok()
                    .as_deref()
                    == Some(inset.face_id.as_str())
        };
        match source.effects.as_slice() {
            [node] => {
                prepares_inset(node)
                    && host.instructions == [Operation::PrepareSource]
                    && host.targets.is_empty()
                    && match &host.kind {
                        AbilityKind::Triggered { .. } => source.event != "activate",
                        AbilityKind::Activated { activation } => {
                            source.event == "activate"
                                && activation.access == ActivationAccess::BattlefieldController
                                && activation.result == ActivationResult::Stack
                        }
                        _ => false,
                    }
            }
            [create, guard] => {
                exact_conditional_creation_clause(ctx, front, source)
                    && conditional_creation_source(source, create, guard, host, prepares_inset)
            }
            _ => false,
        }
    })
}

fn exact_conditional_creation_clause(
    ctx: &LoweringContext<'_>,
    front: &str,
    source: &crate::lowering::AbilityIR,
) -> bool {
    use crate::lowering::cast_permissions::{
        char_slice, source_span, without_parenthetical_reminder,
    };

    if source.key != format!("{}:{}", ctx.record.oracle_id, source.ability_id) {
        return false;
    }
    let Some(text) = crate::lowering::heading_face_oracle_text(ctx.record, front, front) else {
        return false;
    };
    let Some((start, end, line)) = source_span(source) else {
        return false;
    };
    let Some(clause) = char_slice(text, start, end) else {
        return false;
    };
    usize::try_from(line).ok().and_then(|line| line.checked_sub(1))
        .and_then(|line| text.lines().nth(line)) == Some(clause)
        && without_parenthetical_reminder(clause).ends_with(
            ". Then if an opponent controls more creatures than you, this creature becomes prepared.",
        )
}

fn conditional_creation_source(
    source: &crate::lowering::AbilityIR,
    create: &Value,
    guard: &Value,
    host: &AbilityDefinition,
    prepares_inset: impl Fn(&Value) -> bool,
) -> bool {
    use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
    use _np_rules_native::game::artifacts::quantity::{OpponentGreaterMetric, PublicCondition};
    use _np_rules_native::game::artifacts::{RecipientRef, TargetRequirement, TriggerEvent};

    source.event == "permanent.enter.self"
        && source.has_capability("condition.player.opponent_greater_metric")
        && source.has_capability("resolution.effect.public_condition")
        && create["op"] == "create_token"
        && create["target"] == "$target.0"
        && guard["op"] == "apply_if_public_condition"
        && guard["player"] == "$controller"
        && guard["condition"]["fact"] == "opponent_has_greater_metric"
        && guard["condition"]["fact_parameter"] == "creature_count"
        && guard["effects"].as_array().is_some_and(
            |effects| matches!(effects.as_slice(), [prepare] if prepares_inset(prepare)),
        )
        && matches!(
            host.kind,
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield
            }
        )
        && host.targets == [TargetRequirement::Player]
        && matches!(host.instructions.as_slice(), [
            Operation::CreateToken {
                count: 1, recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
                tapped: false, attacking: false, cleanup: None, ..
            },
            Operation::Conditional {
                condition: EffectCondition::PublicCondition(PublicCondition::OpponentHasGreaterMetric {
                    metric: OpponentGreaterMetric::CreatureCount,
                }),
                then_body, else_body,
            },
        ] if then_body == &[Operation::PrepareSource] && else_body.is_empty())
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
    use _np_rules_native::game::artifacts::quantity::{OpponentGreaterMetric, PublicCondition};
    use _np_rules_native::game::artifacts::{RecipientRef, TargetRequirement, TriggerEvent};
    use serde_json::json;

    #[test]
    fn conditional_preparation_keyword_requires_exact_post_creation_result() {
        let source = crate::lowering::AbilityIR {
            event: "permanent.enter.self".into(),
            capability_dependencies: vec![
                "condition.player.opponent_greater_metric".into(),
                "resolution.effect.public_condition".into(),
            ],
            ..Default::default()
        };
        let create = json!({"op":"create_token","target":"$target.0"});
        let guard = json!({
            "op":"apply_if_public_condition","player":"$controller",
            "condition":{"fact":"opponent_has_greater_metric","fact_parameter":"creature_count"},
            "effects":[{"op":"prepare_source","spell":{"face_id":"inset"}}],
        });
        let mut host = crate::lowering::make_ability(
            "fixture:entry".into(),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![TargetRequirement::Player],
            vec![
                Operation::CreateToken {
                    token: "fixture:token".into(),
                    count: 1,
                    recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
                    tapped: false,
                    attacking: false,
                    cleanup: None,
                },
                Operation::Conditional {
                    condition: EffectCondition::PublicCondition(
                        PublicCondition::OpponentHasGreaterMetric {
                            metric: OpponentGreaterMetric::CreatureCount,
                        },
                    ),
                    then_body: vec![Operation::PrepareSource],
                    else_body: vec![],
                },
            ],
            None,
            vec![],
            None,
        );
        let check = |guard: &Value, host: &AbilityDefinition| {
            conditional_creation_source(&source, &create, guard, host, |prepare| {
                prepare["spell"]["face_id"] == "inset"
            })
        };
        assert!(check(&guard, &host));
        let mut drift = guard.clone();
        drift["effects"][0]["spell"]["face_id"] = json!("wrong inset");
        assert!(!check(&drift, &host));
        host.instructions.swap(0, 1);
        assert!(!check(&guard, &host));
    }
}
