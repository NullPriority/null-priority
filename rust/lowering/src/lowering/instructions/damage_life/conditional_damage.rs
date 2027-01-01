//! Compact producers for damage scaled by a live target's own characteristics.

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use _np_rules_native::game::artifacts::{
    Keyword, ManaColor, ObjectPredicate, Operation, TargetRequirement, TokenDefinition,
    instruction_path::EffectCondition, quantity::PublicCondition,
};
use _np_rules_native::game::state::Zone;
use serde_json::{Map, Value, json};

enum TargetTrait {
    GreenPermanent,
    ToxicCreature,
}

impl TargetTrait {
    fn target(&self) -> TargetRequirement {
        match self {
            Self::GreenPermanent => TargetRequirement::CreatureOrPlaneswalker,
            Self::ToxicCreature => TargetRequirement::Creature,
        }
    }

    fn damage(&self) -> Operation {
        let mut predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..Default::default()
        };
        let bonus = match self {
            Self::GreenPermanent => {
                predicate.colors_all = vec![ManaColor::Green];
                6
            }
            Self::ToxicCreature => {
                predicate.keywords_all = vec![Keyword::Toxic];
                4
            }
        };
        Operation::Conditional {
            condition: EffectCondition::PublicCondition(PublicCondition::TargetMatches {
                slot: 0,
                predicate,
            }),
            then_body: vec![Operation::Damage {
                amount: bonus,
                target: 0,
            }],
            else_body: vec![Operation::Damage {
                amount: 2,
                target: 0,
            }],
        }
    }
}

fn production(ctx: &LoweringContext<'_>) -> Option<TargetTrait> {
    let ability = ctx.current_ability?;
    if ctx.schema_version < 6
        || ability.event != "resolve"
        || ability.active_zone != "stack"
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || !ability.handlers.is_empty()
        || !ability.modes.is_empty()
    {
        return None;
    }
    let [node] = ability.effects.as_slice() else {
        return None;
    };
    let opcode = node.get("op")?.as_str()?;
    let (version, capability, target, condition, result, characteristic) = match opcode {
        "p2_b7_03_burning_hands" => (
            "p2_b7_03_version",
            "spell.burning-hands.damage-creature-or-planeswalker-green-six",
            "creature or planeswalker",
            "If that permanent is green, ",
            "6 damage instead.",
            TargetTrait::GreenPermanent,
        ),
        "p2_b6_42_hexgold_slash" => (
            "p2_b6_42_version",
            "spell.hexgold_slash.damage_creature_toxic_double",
            "creature",
            "If that creature has toxic, ",
            "4 damage to that creature instead.",
            TargetTrait::ToxicCreature,
        ),
        _ => return None,
    };
    if !ability.has_capability(capability)
        || *node != json!({"op": opcode, (version): 1, "player": "$controller"})
    {
        return None;
    }
    let text = ctx
        .face
        .map(|face| face.oracle_text.as_str())
        .filter(|text| !text.is_empty())
        .unwrap_or(&ctx.record.oracle_text);
    let line = text
        .lines()
        .nth(usize::try_from(ability.source_line()?.checked_sub(1)?).ok()?)?;
    let (source, clause) = line.split_once(" deals 2 damage to target ")?;
    let expected = format!("{target}. {condition}{source} deals {result}");
    (!source.is_empty() && clause == expected).then_some(characteristic)
}

pub(in crate::lowering) fn implicit_target(ctx: &LoweringContext<'_>) -> Option<TargetRequirement> {
    production(ctx).map(|kind| kind.target())
}

pub(in crate::lowering) fn lower(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let Some(kind) = production(ctx)
        .filter(|kind| targets == [kind.target()])
        .filter(|_| ctx.current_instruction_index == Some(0) && ctx.instruction_child_depth == 0)
        .filter(|_| {
            ctx.current_ability
                .and_then(|ability| ability.effects.first())
                .and_then(Value::as_object)
                == Some(map)
        })
    else {
        return Err(err(
            "conditional target damage requires its exact printed clause and target",
        ));
    };
    Ok(kind.damage())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::{AbilityIR, CardProgram, CardRecord, FaceIR};

    #[test]
    fn compact_live_target_damage_requires_printed_branch_and_target_shape() {
        for (opcode, version, capability, oracle_text, target, bonus) in [
            (
                "p2_b7_03_burning_hands",
                "p2_b7_03_version",
                "spell.burning-hands.damage-creature-or-planeswalker-green-six",
                "Test spell deals 2 damage to target creature or planeswalker. If that permanent is green, Test spell deals 6 damage instead.",
                TargetRequirement::CreatureOrPlaneswalker,
                6,
            ),
            (
                "p2_b6_42_hexgold_slash",
                "p2_b6_42_version",
                "spell.hexgold_slash.damage_creature_toxic_double",
                "Test spell deals 2 damage to target creature. If that creature has toxic, Test spell deals 4 damage to that creature instead.",
                TargetRequirement::Creature,
                4,
            ),
        ] {
            let record = CardRecord {
                oracle_text: oracle_text.into(),
                ..Default::default()
            };
            let program = CardProgram {
                faces: vec![FaceIR {
                    face_id: "front".into(),
                    oracle_text: oracle_text.into(),
                    ..Default::default()
                }],
                ..Default::default()
            };
            let node = json!({"op": opcode, (version): 1, "player": "$controller"});
            let mut ability = AbilityIR {
                face_id: Some("front".into()),
                event: "resolve".into(),
                active_zone: "stack".into(),
                capability_dependencies: vec![capability.into()],
                effects: vec![node.clone()],
                provenance: json!({"source_span": {"line": 1}}),
                ..Default::default()
            };
            let ctx = LoweringContext::new(&record, &program, 6);
            let bound = ctx.for_ability(&ability).unwrap().for_instruction(0);
            assert_eq!(implicit_target(&bound), Some(target.clone()));
            assert!(matches!(
                lower(&bound, node.as_object().unwrap(), &[target.clone()], &mut vec![]),
                Ok(Operation::Conditional { then_body, else_body, .. })
                    if then_body == [Operation::Damage { amount: bonus, target: 0 }]
                        && else_body == [Operation::Damage { amount: 2, target: 0 }]
            ));
            assert!(
                lower(
                    &bound,
                    node.as_object().unwrap(),
                    &[TargetRequirement::AnyTarget],
                    &mut vec![]
                )
                .is_err()
            );
            ability.provenance["source_span"]["line"] = json!(2);
            let wrong_line = ctx.for_ability(&ability).unwrap().for_instruction(0);
            assert!(implicit_target(&wrong_line).is_none());
            assert!(
                lower(
                    &wrong_line,
                    node.as_object().unwrap(),
                    &[target],
                    &mut vec![]
                )
                .is_err()
            );
        }
    }
}
