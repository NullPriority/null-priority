//! Verify that a printed Airbend action has its admitted runtime instruction.

use super::{AbilityDefinition, AbilityIR, AbilityKind, CardProgram, CardRecord, Operation};
use crate::lowering::{context::LoweringContext, instructions, targets};
use _np_rules_native::game::artifacts::{TriggerEvent, instruction::AirbendSubjects};

pub(super) fn closes_bound_airbend(
    record: &CardRecord,
    program: &CardProgram,
    ability: &AbilityDefinition,
    source: &AbilityIR,
) -> bool {
    if ability.costs.is_some() {
        return false;
    }
    let Ok(ctx) = LoweringContext::new(record, program, 6).for_ability(source) else {
        return false;
    };
    match (&ability.kind, ability.instructions.as_slice()) {
        (
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            [
                operation @ Operation::AirbendTargets {
                    subjects:
                        AirbendSubjects::OptionalCreature
                        | AirbendSubjects::OtherCreature
                        | AirbendSubjects::OtherControlledNonlands,
                },
            ],
        ) if !ability.has_mode_shape() => {
            let [effect] = source.effects.as_slice() else {
                return false;
            };
            instructions::lower_instruction_with_groups(
                &ctx.for_instruction(0),
                effect,
                &ability.targets,
                &ability.target_groups,
                &mut Vec::new(),
            )
            .is_ok_and(|rebound| rebound == *operation)
        }
        (AbilityKind::Spell, [])
            if ability.modes.len() == 2
                && ability.targets.is_empty()
                && ability.target_groups.is_empty()
                && !ability.allow_repeat_modes
                && ability.effective_mode_bounds() == Some((1, 1)) =>
        {
            let Some(schema) = source.target_schema.as_ref() else {
                return false;
            };
            let Ok(authored) = targets::lower_mode_schema(&ctx, schema) else {
                return false;
            };
            if authored.branches.len() != 2
                || !matches!(
                    ability.modes[1].instructions.as_slice(),
                    [Operation::AirbendTargets {
                        subjects: AirbendSubjects::ControlledCreature
                    }]
                )
            {
                return false;
            }
            authored
                .branches
                .iter()
                .zip(&ability.modes)
                .all(|(branch, compiled)| {
                    let Ok(ordinal) = u8::try_from(branch.mode_id) else {
                        return false;
                    };
                    let Ok(mode_ctx) = ctx.for_mode(ordinal) else {
                        return false;
                    };
                    let [effect] = branch.effects.as_slice() else {
                        return false;
                    };
                    compiled.id.0 == branch.mode_id
                        && compiled.targets == branch.targets
                        && compiled.target_groups == branch.target_groups
                        && instructions::lower_instruction_with_groups(
                            &mode_ctx.for_instruction(0),
                            effect,
                            &branch.targets,
                            &branch.target_groups,
                            &mut Vec::new(),
                        )
                        .is_ok_and(|rebound| compiled.instructions == [rebound])
                })
        }
        _ => false,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::{ObjectPredicate, TargetRequirement};
    use _np_rules_native::game::state::Zone;
    use serde_json::{from_value, json};

    #[test]
    fn airbend_entry_closure_rebinds_the_printed_target_and_permission() {
        let record: CardRecord = from_value(json!({
            "oracle_id":"entry-airbend", "name":"Entry Fixture", "layout":"normal",
            "type_line":"Artifact — Equipment",
            "oracle_text":"When this Equipment enters, airbend up to one target creature.",
        }))
        .unwrap();
        let mut program: CardProgram = from_value(json!({
            "oracle_id":record.oracle_id, "faces":[{
                "name":record.name,"face_id":"front","oracle_text":record.oracle_text,
            }],
            "abilities":[{
                "key":"entry-airbend:trigger:front:n1", "ability_id":"trigger:front:n1",
                "face_id":"front", "event":"permanent.enter.self", "active_zone":"battlefield",
                "provenance":{"source_span":{"line":1}},
                "capability_dependencies":["casting.lifecycle.airbend_exile_incarnation",
                    "keyword_action.airbend_optional_creature_entry","target.revalidate_resolution",
                    "trigger.event.normalized_zone_change","zone.change.destination_replacement",
                    "zone.move.fixed_public_set"],
                "target_schema":{"categories":["permanent"],"types_any":["creature"],"up_to":1,"zones":["battlefield"]},
                "effects":[{"op":"exile_all","airbend_selected_permanents":2,"cards":"$targets"}],
            }],
        })).unwrap();
        let mut ability = AbilityDefinition {
            id: program.abilities[0].key.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            target_groups: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
        };
        let source = &program.abilities[0];
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(source)
            .unwrap();
        ability.target_groups = vec![
            targets::lower_target_group(&ctx, source.target_schema.as_ref().unwrap()).unwrap(),
        ];
        ability.instructions = vec![Operation::AirbendTargets {
            subjects: AirbendSubjects::OptionalCreature,
        }];
        assert!(closes_bound_airbend(&record, &program, &ability, source));
        let mut invalid = ability.clone();
        invalid.target_groups[0].requirement = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
        };
        assert!(!closes_bound_airbend(&record, &program, &invalid, source));
        program.abilities[0]
            .capability_dependencies
            .retain(|cap| cap != "casting.lifecycle.airbend_exile_incarnation");
        assert!(!closes_bound_airbend(
            &record,
            &program,
            &ability,
            &program.abilities[0]
        ));
    }
}
