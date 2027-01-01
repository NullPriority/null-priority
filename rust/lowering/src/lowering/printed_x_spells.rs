//! Checked legacy printed-X carriers with complete native spell bodies.

use super::context::{LoweringContext, LoweringError, LoweringResult};
use super::input::{AbilityIR, parse_printed_mana_cost};
use _np_rules_native::game::artifacts::instruction::CreatureDamageCohort;
use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
use _np_rules_native::game::artifacts::object_predicate::TargetPredicateFilter;
use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use _np_rules_native::game::artifacts::{
    AbilityDefinition, AbilityKind, CardType, CostSpec, LibraryInstruction, ObjectPredicate,
    Operation, TargetRequirement,
};
use _np_rules_native::game::state::Zone;
use serde_json::json;

pub(super) fn lower(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<(AbilityDefinition, Vec<String>)>> {
    let Some(effect) = ability.effects.first() else {
        return Ok(None);
    };
    let op = effect.get("op").and_then(serde_json::Value::as_str);
    let (cap, template) = match op {
        Some("p2_b6_10_killing_glare") => (
            "spell.killing_glare.destroy_creature_power_le_x",
            "p2-b6-10-killing-glare-v1",
        ),
        Some("p2_b5_46_rokus_mastery") => (
            "spell.rokus_mastery.x_damage_target_creature_conditional_scry_2",
            "p2-b5-46-rokus-mastery-v1",
        ),
        Some("p2_b7_38_rakdoss_return") => (
            "spell.rakdoss_return.damage_x_target_opponent_or_planeswalker_and_discard_x",
            "p2-b7-38-rakdoss-return-v1",
        ),
        Some("p2_b4_55_sudden_demise") => (
            "spell.sudden_demise.choose_color_deal_x_damage",
            "p2-b4-55-sudden-demise-v1",
        ),
        Some("p2_b7_10_exponential_growth") => (
            "spell.exponential_growth.double_target_creature_power_x_times",
            "p2-b7-10-exponential-growth-v1",
        ),
        Some("p2_b6_27_fear_fire_foes") => (
            "spell.fear_fire_foes.cant_prevent_damage_x_and_1_same_controller",
            "p2-b6-27-fear-fire-foes-v1",
        ),
        Some("p2_b7_41_brightflame") => (
            "spell.brightflame.radiance_damage_x_shared_color_gain_life",
            "p2-b7-41-brightflame-v1",
        ),
        _ => return Ok(None),
    };
    let invalid = || {
        LoweringError::native(
            "printed X result requires its exact source and closed spell operands",
        )
    };
    let face = ctx.face.ok_or_else(invalid)?;
    if ctx.schema_version != 6
        || ctx.record.layout != "normal"
        || !ctx.record.faces.is_empty()
        || ctx.program.oracle_id != ctx.record.oracle_id
        || ctx.program.faces.len() != 1
        || face.face_id != "front"
        || face.oracle_text != ctx.record.oracle_text
        || face.name != ctx.record.name
        || ability.ability_id != "spell:front"
        || ability.key != format!("{}:spell:front", ctx.record.oracle_id)
        || ability.event != "resolve"
        || ability.active_zone != "stack"
        || ability.destination.as_deref() != Some("graveyard")
        || ability.trust_level != "trusted"
        || ability.requires_arbiter
        || ability.template_id() != Some(template)
        || ability.capability_dependencies != [cap]
        || !ability.handlers.is_empty()
        || !ability.modes.is_empty()
        || ability.effects.len() != 1
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
    {
        return Err(invalid());
    }
    let raw_mana = ctx.record.mana_cost.as_deref();
    if face
        .mana_cost
        .as_deref()
        .is_some_and(|mana| Some(mana) != raw_mana)
    {
        return Err(invalid());
    }
    let (_, symbols) = parse_printed_mana_cost(raw_mana).map_err(LoweringError::native)?;
    let x_units = if op == Some("p2_b7_10_exponential_growth") { 2 } else { 1 };
    if symbols.len() != usize::from(x_units) || symbols.iter().any(|symbol| symbol != "X") {
        return Err(invalid());
    }
    let (targets, instructions, keywords) = if op == Some("p2_b7_38_rakdoss_return") {
        if *effect != json!({"op":"p2_b7_38_rakdoss_return","p2_b7_38_version":1,"player":"$controller"}) {
            return Err(invalid());
        }
        (vec![TargetRequirement::OpponentPlayerOrPlaneswalker], vec![
            Operation::DamageAmount { target: 0, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX) },
            Operation::ChooseCardsApnap { selection:
                _np_rules_native::game::artifacts::ApnapSelection::announced_x_damage_target_discard() },
        ], vec![])
    } else if op == Some("p2_b4_55_sudden_demise") {
        if *effect != json!({"op":"p2_b4_55_sudden_demise","p2_b4_55_version":1,"player":"$controller"}) {
            return Err(invalid());
        }
        (vec![], vec![Operation::announced_x_color_damage_choice()], vec![])
    } else if op == Some("p2_b7_10_exponential_growth") {
        if *effect != json!({"op":"p2_b7_10_exponential_growth","p2_b7_10_version":1,"player":"$controller"}) {
            return Err(invalid());
        }
        (vec![TargetRequirement::Creature], vec![Operation::DoubleTargetPowerAnnouncedX], vec!["double".into()])
    } else if op == Some("p2_b6_10_killing_glare") {
        if face.oracle_text != "Destroy target creature with power X or less."
            || *effect
                != json!({
                    "op":"p2_b6_10_killing_glare", "p2_b6_10_version":1, "player":"$controller"
                })
        {
            return Err(invalid());
        }
        (
            vec![TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_any: vec![CardType::Creature],
                    target_predicate: Some(TargetPredicateFilter::PowerAtMostAnnouncedX),
                    ..Default::default()
                },
            }],
            vec![Operation::Destroy { target: 0 }],
            vec![],
        )
    } else if let Some((marker, cohort)) = match op {
        Some("p2_b6_27_fear_fire_foes") => Some((
            "p2_b6_27_version", CreatureDamageCohort::SameControllerForOne,
        )),
        Some("p2_b7_41_brightflame") => Some((
            "p2_b7_41_version", CreatureDamageCohort::SharesColorWithLifeGain,
        )),
        _ => None,
    } {
        if *effect != json!({"op":op, (marker):1, "player":"$controller"}) {
            return Err(invalid());
        }
        let damage = Operation::AnnouncedXCreatureCohortDamage { cohort };
        let instructions = match cohort {
            CreatureDamageCohort::SameControllerForOne =>
                vec![Operation::ProhibitPreventionUntilEndOfTurn, damage],
            CreatureDamageCohort::SharesColorWithLifeGain => vec![damage],
        };
        let keywords = if cohort == CreatureDamageCohort::SharesColorWithLifeGain {
            vec!["radiance".into()]
        } else {
            vec![]
        };
        (vec![TargetRequirement::Creature], instructions, keywords)
    } else {
        let clause = format!(
            "{} deals X damage to target creature. If X is 4 or more, scry 2.",
            face.name
        );
        let reminder = " (Look at the top two cards of your library, then put any number of them on the bottom and the rest on top in any order.)";
        if (face.oracle_text != clause && face.oracle_text != format!("{clause}{reminder}"))
            || *effect
                != json!({
                    "op":"p2_b5_46_rokus_mastery", "p2_b5_46_version":1, "player":"$controller",
                    "scry_amount":2, "scry_threshold":4
                })
        {
            return Err(invalid());
        }
        (
            vec![TargetRequirement::Creature],
            vec![
                Operation::DamageAmount {
                    target: 0,
                    amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                },
                Operation::Conditional {
                    condition: EffectCondition::AnnouncedXAtLeast { minimum: 4 },
                    then_body: vec![Operation::Library {
                        instruction: LibraryInstruction::Scry { count: 2 },
                    }],
                    else_body: vec![],
                },
            ],
            vec!["scry".into()],
        )
    };
    Ok(Some((
        AbilityDefinition {
            id: ability.key.clone(),
            kind: AbilityKind::Spell,
            targets,
            instructions,
            costs: Some(CostSpec {
                x_units,
                ..Default::default()
            }),
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        },
        keywords,
    )))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};

    #[test]
    fn printed_x_legacy_carriers_require_the_complete_source_clause() {
        let id = "00000000-0000-0000-0000-000000000093";
        for (name, mana, text, cap, template, effect) in [
            (
                "Killing Glare",
                "{X}{B}",
                "Destroy target creature with power X or less.",
                "spell.killing_glare.destroy_creature_power_le_x",
                "p2-b6-10-killing-glare-v1",
                json!({"op":"p2_b6_10_killing_glare","p2_b6_10_version":1,"player":"$controller"}),
            ),
            (
                "Roku's Mastery",
                "{X}{R}{R}",
                "Roku's Mastery deals X damage to target creature. If X is 4 or more, scry 2. (Look at the top two cards of your library, then put any number of them on the bottom and the rest on top in any order.)",
                "spell.rokus_mastery.x_damage_target_creature_conditional_scry_2",
                "p2-b5-46-rokus-mastery-v1",
                json!({"op":"p2_b5_46_rokus_mastery","p2_b5_46_version":1,"player":"$controller","scry_threshold":4,"scry_amount":2}),
            ),
        ] {
            let source = AbilityIR {
                key: format!("{id}:spell:front"),
                ability_id: "spell:front".into(),
                face_id: Some("front".into()),
                event: "resolve".into(),
                active_zone: "stack".into(),
                destination: Some("graveyard".into()),
                trust_level: "trusted".into(),
                effects: vec![effect],
                capability_dependencies: vec![cap.into()],
                provenance: json!({"template_id": template}),
                ..Default::default()
            };
            let record = CardRecord {
                oracle_id: id.into(),
                name: name.into(),
                layout: "normal".into(),
                oracle_text: text.into(),
                mana_cost: Some(mana.into()),
                ..Default::default()
            };
            let program = CardProgram {
                oracle_id: id.into(),
                faces: vec![FaceIR {
                    face_id: "front".into(),
                    name: name.into(),
                    oracle_text: text.into(),
                    ..Default::default()
                }],
                abilities: vec![source.clone()],
                ..Default::default()
            };
            let ctx = LoweringContext::new(&record, &program, 6).with_face(&program.faces[0]);
            let (body, _) = lower(&ctx, &source).unwrap().unwrap();
            assert_eq!(body.costs.unwrap().x_units, 1);
            assert_eq!(body.targets.len(), 1);
            let mut wrong = source.clone();
            wrong.effects[0]["player"] = json!("$opponent");
            assert!(lower(&ctx, &wrong).is_err());
            let mut wrong_record = record.clone();
            wrong_record.mana_cost = Some("{X}{X}{R}".into());
            let wrong_ctx =
                LoweringContext::new(&wrong_record, &program, 6).with_face(&program.faces[0]);
            assert!(lower(&wrong_ctx, &source).is_err());
            let mut wrong = program.clone();
            wrong.faces[0].oracle_text.push('.');
            let wrong_ctx = LoweringContext::new(&record, &wrong, 6).with_face(&wrong.faces[0]);
            assert!(lower(&wrong_ctx, &source).is_err());
        }
    }
}
