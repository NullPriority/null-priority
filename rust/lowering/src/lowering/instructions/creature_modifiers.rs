//! Lower source-pinned legacy producer envelopes into ordinary creature effects.

use crate::lowering::context::{LoweringContext, LoweringResult, err, is_spell_source, str_field};
use crate::lowering::input::AbilityIR;
use crate::lowering::targets::is_creature_target_list;
use _np_rules_native::game::artifacts::instruction::{
    CreatureCohortModifierPlan as Cohort, CreatureModifierPlan as Target,
};
use _np_rules_native::game::artifacts::{
    CardType, ControllerRelation, ObjectPredicate, Operation, TargetRequirement, TokenDefinition,
};
use _np_rules_native::game::state::Zone;
use serde_json::{Map, Value, json};

pub(super) fn lower_fixed_creature_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.has_instruction_children()
        || ctx.current_mode.is_some()
        || ctx.current_instruction_index != Some(0)
    {
        return Err(err("creature modifier requires the sole top-level instruction"));
    }
    let operation = decode_fixed_creature_modifier(ctx, map)?;
    let ab = ctx.current_ability.ok_or_else(|| err("creature modifier lacks its source"))?;
    let valid_targets = if operation.target_slot().is_some() {
        is_creature_target_list(targets)
            && (!matches!(
                operation,
                Operation::ApplyCreatureModifierPlan {
                    plan: Target::GrowAndDrawIfToxic
                }
            ) || matches!(targets, [TargetRequirement::Object { predicate }]
                    if predicate.controller == ControllerRelation::ContextController))
    } else {
        targets.is_empty() && ab.target_schema.is_none()
    };
    if !valid_targets {
        return Err(err("creature modifier disagrees with its declared target"));
    }
    Ok(operation)
}

/// Recognize immutable legacy rows that carry their one target in the printed
/// producer statement. Explicit target schemas always take their usual path.
pub(in crate::lowering) fn implicit_creature_modifier_target(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> Option<TargetRequirement> {
    if ability.target_schema.is_some() || !ability.modes.is_empty() || !ability.handlers.is_empty() {
        return None;
    }
    let [effect] = ability.effects.as_slice() else { return None; };
    let operation = decode_fixed_creature_modifier(ctx, effect.as_object()?).ok()?;
    let Operation::ApplyCreatureModifierPlan { plan } = operation else { return None; };
    Some(if matches!(plan, Target::GrowAndDrawIfToxic) {
        TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                controller: ControllerRelation::ContextController,
                ..ObjectPredicate::default()
            },
        }
    } else {
        TargetRequirement::Creature
    })
}

fn decode_fixed_creature_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    let ab = ctx.current_ability.ok_or_else(|| err("creature modifier lacks its source"))?;
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || ab.trust_level != "trusted"
        || ab.requires_arbiter
        || !matches!(ab.effects.as_slice(), [effect] if effect.as_object() == Some(map))
    {
        return Err(err(
            "creature modifier requires a single trusted resolving statement",
        ));
    }
    let op = str_field(map, "op").ok_or_else(|| err("missing creature modifier opcode"))?;
    let (version, cap, operation) = match op {
        "p2_b6_41_compleat_devotion" => (
            "p2_b6_41_version",
            "spell.compleat_devotion.pump_plus2_toxic_draw",
            Operation::ApplyCreatureModifierPlan {
                plan: Target::GrowAndDrawIfToxic,
            },
        ),
        "p2_b6_43_enlarge" => (
            "p2_b6_43_version",
            "spell.enlarge.pump_7_7_trample_must_be_blocked",
            Operation::ApplyCreatureModifierPlan {
                plan: Target::TrampleAndMustBeBlocked,
            },
        ),
        "p2_b5_24_thwip" => (
            "p2_b5_24_version",
            "spell.thwip.pump_flying_spider_gain_life",
            Operation::ApplyCreatureModifierPlan {
                plan: Target::FlyingAndSpiderLife,
            },
        ),
        "p2_b7_11_flunk" => (
            "p2_b7_11_version",
            "spell.flunk.minus_x_7_minus_hand_size",
            Operation::ApplyCreatureModifierPlan {
                plan: Target::ShrinkByTargetControllerHand,
            },
        ),
        "p2_b6_02_bleed_dry" => (
            "p2_b6_02_version",
            "spell.bleed_dry.minus_13_13_and_die_replacement_exile",
            Operation::ApplyCreatureModifierPlan {
                plan: Target::ShrinkAndExileOnDeath { amount: 13 },
            },
        ),
        "p2_b6_46_ob_nixiliss_cruelty" => (
            "p2_b6_46_version",
            "spell.ob_nixiliss_cruelty.shrink_five_exile_on_death_eot",
            Operation::ApplyCreatureModifierPlan {
                plan: Target::ShrinkAndExileOnDeath { amount: 5 },
            },
        ),
        "p2_b6_03_necrotic_wound" => (
            "p2_b6_03_version",
            "spell.necrotic_wound.undergrowth_minus_x_exile_on_death",
            Operation::ApplyCreatureModifierPlan {
                plan: Target::ShrinkByGraveyardCreaturesAndExileOnDeath,
            },
        ),
        "p2_b7_30_growth_cycle" => (
            "p2_b7_30_version",
            "spell.growth_cycle.target_creature_pump_plus_graveyard_count",
            Operation::ApplyCreatureModifierPlan {
                plan: Target::GrowBySameNameInGraveyard {
                    name: "Growth Cycle".into(),
                },
            },
        ),
        "p2_b5_59_joraga_invocation" => (
            "p2_b5_59_version",
            "spell.joraga_invocation.team_pump_must_be_blocked",
            Operation::ApplyCreatureCohortModifierPlan {
                plan: Cohort::GrowAndMustBeBlocked,
            },
        ),
        "p2_b7_01_take_to_the_streets" => (
            "p2_b7_01_version",
            "spell.take_to_the_streets.team_pump_citizen_bonus_vigilance",
            Operation::ApplyCreatureCohortModifierPlan {
                plan: Cohort::GrowWithCitizenVigilance,
            },
        ),
        _ => return Err(err("unrecognized creature modifier")),
    };
    if !ab.has_capability(cap)
        || !printed_clause_agrees(ctx, ab, &operation)
        || json!({"op": op, (version): 1, "player": "$controller"}).as_object() != Some(map)
    {
        return Err(err(
            "creature modifier disagrees with the producer envelope or declared target",
        ));
    }
    Ok(operation)
}

fn printed_clause_agrees(
    ctx: &LoweringContext<'_>,
    ab: &crate::lowering::input::AbilityIR,
    op: &Operation,
) -> bool {
    let text = ctx
        .face
        .map(|face| face.oracle_text.as_str())
        .filter(|text| !text.is_empty())
        .unwrap_or(&ctx.record.oracle_text);
    let Some(line) = ab
        .source_line()
        .and_then(|n| n.checked_sub(1))
        .and_then(|index| text.lines().nth(index as usize))
    else {
        return false;
    };
    let expected = match op {
        Operation::ApplyCreatureModifierPlan {
            plan: Target::GrowAndDrawIfToxic,
        } => {
            "Target creature you control gets +2/+2 until end of turn. If that creature has toxic, draw a card."
        }
        Operation::ApplyCreatureModifierPlan {
            plan: Target::TrampleAndMustBeBlocked,
        } => {
            "Target creature gets +7/+7 and gains trample until end of turn. It must be blocked this turn if able. (A creature with trample can deal excess combat damage to the player or planeswalker it's attacking.)"
        }
        Operation::ApplyCreatureModifierPlan {
            plan: Target::FlyingAndSpiderLife,
        } => {
            "Target creature gets +2/+2 and gains flying until end of turn. If it's a Spider, you gain 2 life."
        }
        Operation::ApplyCreatureModifierPlan {
            plan: Target::ShrinkByTargetControllerHand,
        } => {
            "Target creature gets -X/-X until end of turn, where X is 7 minus the number of cards in that creature's controller's hand."
        }
        Operation::ApplyCreatureModifierPlan {
            plan: Target::ShrinkAndExileOnDeath { amount: 13 },
        } => {
            "Target creature gets -13/-13 until end of turn. If that creature would die this turn, exile it instead."
        }
        Operation::ApplyCreatureModifierPlan {
            plan: Target::ShrinkAndExileOnDeath { amount: 5 },
        } => {
            "Target creature gets -5/-5 until end of turn. If that creature would die this turn, exile it instead."
        }
        Operation::ApplyCreatureModifierPlan {
            plan: Target::ShrinkByGraveyardCreaturesAndExileOnDeath,
        } => {
            "Undergrowth — Target creature gets -X/-X until end of turn, where X is the number of creature cards in your graveyard. If that creature would die this turn, exile it instead."
        }
        Operation::ApplyCreatureModifierPlan {
            plan: Target::GrowBySameNameInGraveyard { name },
        } if name == "Growth Cycle" => {
            "Target creature gets +3/+3 until end of turn. It gets an additional +2/+2 until end of turn for each card named Growth Cycle in your graveyard."
        }
        Operation::ApplyCreatureCohortModifierPlan {
            plan: Cohort::GrowAndMustBeBlocked,
        } => {
            "Each creature you control gets +3/+3 until end of turn and must be blocked this turn if able."
        }
        Operation::ApplyCreatureCohortModifierPlan {
            plan: Cohort::GrowWithCitizenVigilance,
        } => {
            "Creatures you control get +2/+2 until end of turn. Citizens you control get an additional +1/+1 and gain vigilance until end of turn."
        }
        _ => return false,
    };
    line.trim() == expected
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    #[test]
    fn legacy_creature_modifiers_bind_each_exact_statement_and_role() {
        let program = CardProgram::default();
        for (effect, cap, line, target_plan, cohort) in [
            (
                json!({"op": "p2_b6_43_enlarge", "p2_b6_43_version": 1, "player": "$controller"}),
                "spell.enlarge.pump_7_7_trample_must_be_blocked",
                r#"Target creature gets +7/+7 and gains trample until end of turn. It must be blocked this turn if able. (A creature with trample can deal excess combat damage to the player or planeswalker it's attacking.)"#,
                Some(Target::TrampleAndMustBeBlocked),
                None,
            ),
            (
                json!({"op": "p2_b5_24_thwip", "p2_b5_24_version": 1, "player": "$controller"}),
                "spell.thwip.pump_flying_spider_gain_life",
                r#"Target creature gets +2/+2 and gains flying until end of turn. If it's a Spider, you gain 2 life."#,
                Some(Target::FlyingAndSpiderLife),
                None,
            ),
            (
                json!({"op": "p2_b6_41_compleat_devotion", "p2_b6_41_version": 1, "player": "$controller"}),
                "spell.compleat_devotion.pump_plus2_toxic_draw",
                r#"Target creature you control gets +2/+2 until end of turn. If that creature has toxic, draw a card."#,
                Some(Target::GrowAndDrawIfToxic),
                None,
            ),
            (
                json!({"op": "p2_b7_11_flunk", "p2_b7_11_version": 1, "player": "$controller"}),
                "spell.flunk.minus_x_7_minus_hand_size",
                r#"Target creature gets -X/-X until end of turn, where X is 7 minus the number of cards in that creature's controller's hand."#,
                Some(Target::ShrinkByTargetControllerHand),
                None,
            ),
            (
                json!({"op": "p2_b6_02_bleed_dry", "p2_b6_02_version": 1, "player": "$controller"}),
                "spell.bleed_dry.minus_13_13_and_die_replacement_exile",
                r#"Target creature gets -13/-13 until end of turn. If that creature would die this turn, exile it instead."#,
                Some(Target::ShrinkAndExileOnDeath { amount: 13 }),
                None,
            ),
            (
                json!({"op": "p2_b6_46_ob_nixiliss_cruelty", "p2_b6_46_version": 1, "player": "$controller"}),
                "spell.ob_nixiliss_cruelty.shrink_five_exile_on_death_eot",
                r#"Target creature gets -5/-5 until end of turn. If that creature would die this turn, exile it instead."#,
                Some(Target::ShrinkAndExileOnDeath { amount: 5 }),
                None,
            ),
            (
                json!({"op": "p2_b6_03_necrotic_wound", "p2_b6_03_version": 1, "player": "$controller"}),
                "spell.necrotic_wound.undergrowth_minus_x_exile_on_death",
                r#"Undergrowth — Target creature gets -X/-X until end of turn, where X is the number of creature cards in your graveyard. If that creature would die this turn, exile it instead."#,
                Some(Target::ShrinkByGraveyardCreaturesAndExileOnDeath),
                None,
            ),
            (
                json!({"op": "p2_b7_30_growth_cycle", "p2_b7_30_version": 1, "player": "$controller"}),
                "spell.growth_cycle.target_creature_pump_plus_graveyard_count",
                r#"Target creature gets +3/+3 until end of turn. It gets an additional +2/+2 until end of turn for each card named Growth Cycle in your graveyard."#,
                Some(Target::GrowBySameNameInGraveyard {
                    name: "Growth Cycle".into(),
                }),
                None,
            ),
            (
                json!({"op": "p2_b5_59_joraga_invocation", "p2_b5_59_version": 1, "player": "$controller"}),
                "spell.joraga_invocation.team_pump_must_be_blocked",
                r#"Each creature you control gets +3/+3 until end of turn and must be blocked this turn if able."#,
                None,
                Some(Cohort::GrowAndMustBeBlocked),
            ),
            (
                json!({"op": "p2_b7_01_take_to_the_streets", "p2_b7_01_version": 1, "player": "$controller"}),
                "spell.take_to_the_streets.team_pump_citizen_bonus_vigilance",
                r#"Creatures you control get +2/+2 until end of turn. Citizens you control get an additional +1/+1 and gain vigilance until end of turn."#,
                None,
                Some(Cohort::GrowWithCitizenVigilance),
            ),
        ] {
            let controlled = matches!(target_plan, Some(Target::GrowAndDrawIfToxic));
            let expected = match (target_plan, cohort) {
                (Some(plan), None) => Operation::ApplyCreatureModifierPlan { plan },
                (None, Some(plan)) => Operation::ApplyCreatureCohortModifierPlan { plan },
                _ => unreachable!(),
            };
            let spell = AbilityIR {
                event: "resolve".into(),
                active_zone: "stack".into(),
                trust_level: "trusted".into(),
                effects: vec![effect.clone()],
                capability_dependencies: vec![cap.into()],
                provenance: json!({"source_span":{"line":1,"start":0,"end":line.len()}}),
                ..Default::default()
            };
            let mut record = CardRecord {
                oracle_text: line.into(),
                ..Default::default()
            };
            let targets = if controlled {
                vec![TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        controller: ControllerRelation::ContextController,
                        ..Default::default()
                    },
                }]
            } else if expected.target_slot().is_some() {
                vec![TargetRequirement::Creature]
            } else {
                Vec::new()
            };
            let lower = |record: &CardRecord, targets: &[TargetRequirement]| {
                let mut ctx = LoweringContext::new(record, &program, 6).for_instruction(0);
                ctx.current_ability = Some(&spell);
                lower_fixed_creature_modifier(
                    &ctx,
                    effect.as_object().unwrap(),
                    targets,
                    &mut vec![],
                )
            };
            let infer = |record: &CardRecord, spell: &AbilityIR| {
                let mut ctx = LoweringContext::new(record, &program, 6);
                ctx.current_ability = Some(spell);
                implicit_creature_modifier_target(&ctx, spell)
            };
            let inferred = infer(&record, &spell).into_iter().collect::<Vec<_>>();
            assert_eq!(inferred, targets);
            assert_eq!(lower(&record, &inferred).unwrap(), expected);
            assert!(lower(&record, &[TargetRequirement::Player]).is_err());
            let mut explicit = spell.clone();
            explicit.target_schema = Some(json!({"categories":["player"],"zones":["player"],"count":1}));
            assert!(infer(&record, &explicit).is_none());
            record.oracle_text.push_str(" Wrong clause.");
            assert!(infer(&record, &spell).is_none());
            assert!(lower(&record, &targets).is_err());
        }
    }
}
