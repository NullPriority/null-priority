//! Normalize exact legacy producer recipes into ordinary ordered hand effects.

use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
use _np_rules_native::game::artifacts::quantity::{
    AmountExpr, BoundAmountRef, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
    ZoneScope,
};
use _np_rules_native::game::artifacts::recipient::OptionalControlled;
use _np_rules_native::game::artifacts::{
    HandSelection, LibraryInstruction, ObjectPredicate, Operation, RecipientRef, TargetRequirement,
};
use _np_rules_native::game::state::Zone;
use serde_json::{Value, json};

use super::helpers::require_ability;
use crate::lowering::context::{LoweringContext, LoweringResult, err, is_spell_source};

pub(in crate::lowering) fn lower(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Vec<Operation>>> {
    let (capability, expected, operations) = match effect.get("op").and_then(Value::as_str) {
        Some("p2_b7_12_graven_lore") => (
            "spell.graven_lore.snow_spent_scry_then_draw_three",
            json!({"op":"p2_b7_12_graven_lore","p2_b7_12_version":1,"player":"$controller"}),
            vec![
                Operation::Library {
                    instruction: LibraryInstruction::ScryAmount {
                        amount: AmountExpr::Captured(BoundAmountRef::CastSnowManaCount),
                    },
                },
                Operation::Draw { amount: 3 },
            ],
        ),
        Some("p2_b7_01_tainted_indulgence") => (
            "spell.tainted_indulgence.draw_two_conditional_discard",
            json!({"op":"p2_b7_01_tainted_indulgence","p2_b7_01_version":1,"player":"$controller"}),
            vec![
                Operation::Draw { amount: 2 },
                Operation::Conditional {
                    condition: EffectCondition::PublicCondition(PublicCondition::QuantityAtMost {
                        quantity: QueryQuantity {
                            domain: QueryDomain::Graveyard {
                                scope: ZoneScope::Controller,
                            },
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Graveyard],
                                ..Default::default()
                            },
                            reduction: QueryReduction::DistinctManaValues,
                        },
                        maximum: 4,
                    }),
                    then_body: vec![Operation::SelectFromHand {
                        instruction: HandSelection::Discard { count: 1 },
                    }],
                    else_body: Vec::new(),
                },
            ],
        ),
        Some("p2_b3_13_elven_farsight_resolve") => (
            "spell.elven_farsight.scry_3_optional_reveal_top_creature_draw",
            json!({"op":"p2_b3_13_elven_farsight_resolve","p2_b3_13_version":1,"player":"$controller","scry_count":3}),
            vec![
                Operation::Library {
                    instruction: LibraryInstruction::Scry { count: 3 },
                },
                Operation::OptionalControlled {
                    optional: OptionalControlled {
                        actor: RecipientRef::Controller,
                        body: vec![Operation::Library {
                            instruction: LibraryInstruction::RevealTopDrawIfCreature,
                        }],
                    },
                },
            ],
        ),
        Some("p2_b6_58_case_the_joint") => (
            "spell.case_the_joint.draw_two_look_top_each_library",
            json!({"op":"p2_b6_58_case_the_joint","p2_b6_58_version":1,"player":"$controller"}),
            vec![
                Operation::Draw { amount: 2 },
                Operation::Library {
                    instruction: LibraryInstruction::LookAtEachLibraryTop,
                },
            ],
        ),
        Some("p2_b6_08_adventure_awaits") => (
            "spell.adventure_awaits.look_five_reveal_creature_or_draw",
            json!({"op":"p2_b6_08_adventure_awaits","p2_b6_08_version":1,"player":"$controller"}),
            vec![Operation::Library {
                instruction: LibraryInstruction::LookCreatureToHandOrDraw,
            }],
        ),
        Some("p2_b6_35_unseal_the_necropolis") => (
            "spell.unseal_the_necropolis.each_player_mills_three_return_up_to_two_creatures",
            json!({"op":"p2_b6_35_unseal_the_necropolis","p2_b6_35_version":1,"player":"$controller"}),
            vec![Operation::Library {
                instruction: LibraryInstruction::MillAndFollowup {
                    count: 3,
                    player: _np_rules_native::game::artifacts::MillPlayer::AllActive,
                    followup: _np_rules_native::game::artifacts::MillFollowup::OwnGraveyardToHand {
                        maximum: 2,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            types_all: vec![_np_rules_native::game::artifacts::CardType::Creature],
                            ..Default::default()
                        },
                    },
                },
            }],
        ),
        _ => return Ok(None),
    };
    let ability = require_ability(ctx)?;
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || !ability.modes.is_empty()
        || ctx.current_mode.is_some()
        || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0)
        || ability.effects.as_slice() != std::slice::from_ref(effect)
        || *effect != expected
        || !ctx.has_capability(capability)
    {
        return Err(err(
            "ordered hand recipe differs from its sole pinned source clause",
        ));
    }
    Ok(Some(operations))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    #[test]
    fn legacy_hand_recipes_lower_only_with_their_exact_ordered_operands() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        for (op, version, cap, length) in [
            (
                "p2_b7_12_graven_lore",
                "p2_b7_12_version",
                "spell.graven_lore.snow_spent_scry_then_draw_three",
                2,
            ),
            (
                "p2_b7_01_tainted_indulgence",
                "p2_b7_01_version",
                "spell.tainted_indulgence.draw_two_conditional_discard",
                2,
            ),
            (
                "p2_b6_58_case_the_joint",
                "p2_b6_58_version",
                "spell.case_the_joint.draw_two_look_top_each_library",
                2,
            ),
            (
                "p2_b3_13_elven_farsight_resolve",
                "p2_b3_13_version",
                "spell.elven_farsight.scry_3_optional_reveal_top_creature_draw",
                2,
            ),
            (
                "p2_b6_08_adventure_awaits",
                "p2_b6_08_version",
                "spell.adventure_awaits.look_five_reveal_creature_or_draw",
                1,
            ),
            (
                "p2_b6_35_unseal_the_necropolis",
                "p2_b6_35_version",
                "spell.unseal_the_necropolis.each_player_mills_three_return_up_to_two_creatures",
                1,
            ),
        ] {
            let mut effect = json!({"op":op,"player":"$controller"});
            effect[version] = json!(1);
            if op == "p2_b3_13_elven_farsight_resolve" {
                effect["scry_count"] = json!(3);
            }
            let run = |effect: &Value, targets: &[TargetRequirement]| {
                let ability = AbilityIR {
                    event: "resolve".into(),
                    active_zone: "stack".into(),
                    effects: vec![effect.clone()],
                    capability_dependencies: vec![cap.into()],
                    ..Default::default()
                };
                let mut context = LoweringContext::new(&record, &program, 6).for_instruction(0);
                context.current_ability = Some(&ability);
                lower(&context, effect, targets)
            };
            let operations = run(&effect, &[]).unwrap().unwrap();
            assert_eq!(operations.len(), length);
            for operation in operations {
                operation.validate().unwrap();
            }
            assert!(run(&effect, &[TargetRequirement::Player]).is_err());
            effect["player"] = json!("$opponent");
            assert!(run(&effect, &[]).is_err());
        }
    }
}
