//! Exact announced-X operands for paid activations and cast receipts.

use super::super::helpers::{
    has_all_caps, lower_battlefield_group, req_array, require_ability, require_exact_keys,
};
use crate::lowering::context::{LoweringContext, LoweringResult, err};
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::artifacts::quantity::{
    AmountArithmetic, AmountExpr, BoundAmountRef, RoundingMode,
};
use _np_rules_native::game::artifacts::recipient::{DamageBatch, RecipientRef};
use _np_rules_native::game::artifacts::{CardType, Keyword, TargetRequirement};
use _np_rules_native::game::state::Zone;
use serde_json::{Map, Value, json};

fn raw_x(version: u8) -> Value {
    json!({"kind":"cast_x_effect_amount","schema_version":version,"coefficient":1})
}

pub(super) fn paid_activation_x(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    if ctx.schema_version != 6
        || ability.event != "activate"
        || ability.active_zone != "battlefield"
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || !ability.modes.is_empty()
        || ctx.current_mode.is_some()
        || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0)
        || !matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
        || ability
            .cost_schema
            .as_ref()
            .and_then(|price| price.get("announced_x_symbols"))
            .and_then(Value::as_u64)
            != Some(1)
        || !has_all_caps(
            ctx,
            &[
                "activation.mana_cost.announced_x",
                "quantity_expression.declared_effect_amount",
            ],
        )
    {
        return Err(err(
            "announced X needs its exact untargeted battlefield activation and paid declaration",
        ));
    }
    let amount = AmountExpr::Captured(BoundAmountRef::AnnouncedX);
    match map.get("op").and_then(Value::as_str) {
        Some("life")
            if map
                == json!({"op":"life","player":"$controller","delta":raw_x(1)})
                    .as_object()
                    .unwrap()
                && ctx.has_capability("life.change.effect") =>
        {
            Ok(Operation::GainLifeAmount {
                amount,
                recipient: RecipientRef::Controller,
            })
        }
        Some("damage_fixed_set")
            if map.get("source").and_then(Value::as_str) == Some("$source")
                && map.get("amount") == Some(&raw_x(1))
                && has_all_caps(
                    ctx,
                    &[
                        "damage.amount.positive",
                        "damage.batch.fixed_set",
                        "damage.result.multitype_permanent",
                        "damage.source.stack_current_or_lki",
                        "target.permanent.characteristic_predicate",
                    ],
                ) =>
        {
            require_exact_keys(map, &["op", "source", "amount", "groups"])?;
            let [group] = req_array(map, "groups")?.as_slice() else {
                return Err(err("paid X damage requires one flying-creature set"));
            };
            let recipient = lower_battlefield_group(group, false, ctx.schema_version)?;
            let expected = RecipientRef::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    keywords_all: vec![Keyword::Flying],
                    ..Default::default()
                },
            };
            if recipient != expected {
                return Err(err("paid X damage requires the exact flying-creature set"));
            }
            Ok(Operation::DamageBatch {
                batch: DamageBatch {
                    amount,
                    recipients: vec![recipient],
                },
            })
        }
        _ => Err(err("unsupported paid X effect")),
    }
}

pub(super) fn half_own_cast_x(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    let [gain, draw] = ability.effects.as_slice() else {
        return Err(err(
            "half cast X requires exactly the ordered life and draw source",
        ));
    };
    let condition = json!({"all": [
        {"field":"controller","op":"eq","value":"$source.controller"},
        {"field":"card","op":"eq","value":"$source.ref"}
    ]});
    let source_x = ctx
        .face
        .and_then(|face| face.mana_cost.as_deref())
        .or(ctx.record.mana_cost.as_deref())
        .is_some_and(|mana| mana.matches("{X}").count() == 1);
    let printed = ctx.face.map_or(ctx.record.oracle_text.as_str(), |face| {
        face.oracle_text.as_str()
    });
    let printed_half = printed.lines().any(|line| line.trim() ==
        "When you cast this spell, you gain half X life and draw half X cards. Round down each time.");
    if ctx.schema_version != 6
        || ability.event != "spell.cast"
        || ability.active_zone != "stack"
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || !ability.modes.is_empty()
        || !ability.handlers.is_empty()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
        || ctx.current_mode.is_some()
        || ctx.has_instruction_children()
        || ability.event_condition.as_ref() != Some(&condition)
        || !source_x
        || !printed_half
        || !has_all_caps(
            ctx,
            &[
                "life.change.effect",
                "zone.draw.library_to_hand",
                "quantity_expression.declared_effect_amount",
                "quantity_expression.own_cast_x_half_life_draw",
                "trigger.effect.fixed_event",
                "trigger.event.normalized_spell_cast",
                "trigger.placement.apnap",
            ],
        )
        || *gain != json!({"op":"life","player":"$controller","delta":raw_x(5)})
        || *draw != json!({"op":"draw","player":"$controller","count":raw_x(5),"private":true})
    {
        return Err(err(
            "half cast X must use its own committed cast receipt and ordered controller outputs",
        ));
    }
    let amount = AmountExpr::Adjusted {
        expr: Box::new(AmountExpr::Captured(BoundAmountRef::CommittedCastXValue)),
        arithmetic: AmountArithmetic {
            divisor: Some(2),
            rounding: Some(RoundingMode::Down),
            ..Default::default()
        },
    };
    match ctx.current_instruction_index {
        Some(0) if gain.as_object() == Some(map) => Ok(Operation::GainLifeAmount {
            amount,
            recipient: RecipientRef::Controller,
        }),
        Some(1) if draw.as_object() == Some(map) => Ok(Operation::DrawAmount { amount }),
        _ => Err(err(
            "half cast X result does not occupy its authored instruction",
        )),
    }
}

pub(super) fn is_exact_commander_x_draw_mode(
    ctx: &crate::lowering::context::LoweringContext<'_>,
    effect: &serde_json::Map<String, serde_json::Value>,
    targets: &[_np_rules_native::game::artifacts::TargetRequirement],
) -> bool {
    use _np_rules_native::game::artifacts::TargetRequirement;
    use serde_json::{Value, json};
    let Some(ability) = ctx.current_ability else { return false };
    let Some(schema) = ability.target_schema.as_ref() else { return false };
    let draw = json!({"op":"draw","player":"$target.0","private":true,
        "count":{"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1}});
    let mill = json!({"op":"mill","player":"$target.0",
        "count":{"kind":"cast_x_effect_amount","coefficient":2,"schema_version":2}});
    let mode = |id, program| schema.get("modes").and_then(|modes| modes.get(id))
        .is_some_and(|entry| {
            entry.get("effects").and_then(Value::as_array).is_some_and(|body| body.as_slice() == [program])
                && entry.get("groups").and_then(Value::as_array).is_some_and(|g| matches!(g.as_slice(), [target]
                    if target.get("categories") == Some(&json!(["player"]))
                        && target.get("zones") == Some(&json!(["player"]))
                        && target.get("count").and_then(Value::as_u64) == Some(1)
                        && target.get("player_relation").is_none_or(|relation| relation == "any")))
        });
    ctx.schema_version >= 6 && ctx.current_mode == Some(0) && ctx.current_instruction_index == Some(0)
        && ctx.instruction_child_depth == 0 && ability.event == "resolve" && ability.active_zone == "stack"
        && targets == [TargetRequirement::Player]
        && draw.as_object() == Some(effect)
        && ability.has_capability("choice.modal.commander_cast_x_draw_or_mill")
        && ability.has_capability("choice.modal.commander_cast_both")
        && schema.get("cast_mode_limit") == Some(&json!({"condition":"controls_commander","schema_version":1}))
        && mode("mode_1",draw) && mode("mode_2",mill)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    #[test]
    fn paid_and_committed_x_require_separate_source_frames_and_operands() {
        let record = CardRecord {
            mana_cost: Some("{X}{G}{U}".into()),
            oracle_text: "When you cast this spell, you gain half X life and draw half X cards. Round down each time.".into(),
            ..Default::default()
        };
        let program = CardProgram::default();
        let mut ability = AbilityIR {
            event: "activate".into(),
            active_zone: "battlefield".into(),
            cost_schema: Some(json!({"announced_x_symbols":1})),
            capability_dependencies: [
                "activation.mana_cost.announced_x",
                "quantity_expression.declared_effect_amount",
                "life.change.effect",
                "zone.draw.library_to_hand",
                "quantity_expression.own_cast_x_half_life_draw",
                "trigger.effect.fixed_event",
                "trigger.event.normalized_spell_cast",
                "trigger.placement.apnap",
            ]
            .into_iter()
            .map(str::to_owned)
            .collect(),
            effects: vec![json!({"op":"life","player":"$controller","delta":raw_x(1)})],
            ..Default::default()
        };
        let make_ctx = |ability| {
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(ability);
            ctx
        };
        let map = ability.effects[0].as_object().unwrap();
        assert!(matches!(
            paid_activation_x(&make_ctx(&ability).for_instruction(0), map, &[]).unwrap(),
            Operation::GainLifeAmount {
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                ..
            }
        ));
        assert!(paid_activation_x(&make_ctx(&ability).for_instruction(1), map, &[]).is_err());

        let mut ability = ability.clone();
        ability.event = "spell.cast".into();
        ability.active_zone = "stack".into();
        ability.cost_schema = None;
        ability.event_condition = Some(json!({"all":[
            {"field":"controller","op":"eq","value":"$source.controller"},
            {"field":"card","op":"eq","value":"$source.ref"}
        ]}));
        ability.effects[0]["delta"] = raw_x(5);
        ability
            .effects
            .push(json!({"op":"draw","player":"$controller","count":raw_x(5),"private":true}));
        let owned = make_ctx(&ability);
        let life = half_own_cast_x(
            &owned.for_instruction(0),
            ability.effects[0].as_object().unwrap(),
            &[],
        )
        .unwrap();
        let draw = half_own_cast_x(
            &owned.for_instruction(1),
            ability.effects[1].as_object().unwrap(),
            &[],
        )
        .unwrap();
        assert!(matches!((life, draw),
            (Operation::GainLifeAmount { amount: left, .. }, Operation::DrawAmount { amount: right })
            if left == right && matches!(&left, AmountExpr::Adjusted { expr,
                arithmetic: AmountArithmetic { divisor:Some(2),rounding:Some(RoundingMode::Down), .. } }
                if **expr == AmountExpr::Captured(BoundAmountRef::CommittedCastXValue))));
        let mut wrong = ability.clone();
        wrong.event_condition.as_mut().unwrap()["all"][1]["value"] = json!("$other.ref");
        assert!(
            half_own_cast_x(
                &make_ctx(&wrong).for_instruction(0),
                wrong.effects[0].as_object().unwrap(),
                &[]
            )
            .is_err()
        );
    }
}


pub(super) fn lower_self_entry_multikicker_damage(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use crate::lowering::costs::multikicker::resolve_multikicker_addon_slot;
    use _np_rules_native::game::artifacts::cost::CostSlotId;
    use _np_rules_native::game::artifacts::quantity::{AmountArithmetic, AmountExpr, BoundAmountRef};
    use serde_json::json;
    let fail = || crate::lowering::context::err("multikicker entry damage requires the same paid term and player-or-planeswalker target");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    let amount = map.get("amount").ok_or_else(fail)?;
    let addon = amount.get("multikicker").ok_or_else(fail)?;
    let id = addon.get("instance_id").and_then(Value::as_str).filter(|value| !value.is_empty()).ok_or_else(fail)?;
    let coefficient = amount.get("coefficient").and_then(Value::as_i64).and_then(|value| i32::try_from(value).ok())
        .filter(|&value| value > 0).ok_or_else(fail)?;
    let mut authored = ctx.program.abilities.iter().filter(|source| ctx.is_current_face(source))
        .flat_map(|source| source.handlers.iter()).filter(|handler|
            handler["handler_id"] == "casting.multikicker.fixed-mana.v1");
    if ctx.schema_version < 6 || targets != [TargetRequirement::PlayerOrPlaneswalker]
        || ctx.has_instruction_children() || ctx.current_mode.is_some() || ability.event != "permanent.enter.self"
        || ability.active_zone != "battlefield" || ability.event_condition.is_some() || ability.trigger_limit.is_some()
        || ability.effects.len() != 1 || ability.effects[0].as_object() != Some(map)
        || !["casting.multikicker.fixed_mana","quantity_expression.multikicker_count",
            "trigger.event.normalized_zone_change", "target.revalidate_resolution"].into_iter().all(|cap| ability.has_capability(cap))
        || authored.next().is_none_or(|handler| handler["multikicker"] != *addon)
        || authored.next().is_some()
        || json!({"op":"damage", "source":"$source", "target":"$target.0", "amount":{
            "kind":"scalar_effect_amount","schema_version":5,"origin":"multikicker_count","coefficient":coefficient,
            "binding_id":null,"characteristic":null,"history_fact":null,"multikicker":addon,
        }}).as_object() != Some(map)
    {
        return Err(fail());
    }
    let slot = CostSlotId(resolve_multikicker_addon_slot(ctx, ability, id)?);
    Ok(Operation::DamageAmount { target: 0, amount: AmountExpr::Adjusted {
        expr: Box::new(AmountExpr::Captured(BoundAmountRef::PaidAddonCount { slot })),
        arithmetic: AmountArithmetic { multiplier: coefficient, ..Default::default() },
    } })
}


#[cfg(test)]
#[test]
fn self_entry_multikicker_damage_requires_the_same_paid_slot_and_effect_target() {
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    let record = CardRecord::default();
    let program = CardProgram { abilities: vec![AbilityIR { handlers: vec![json!({"event":"cast.cost","handler_id":"casting.multikicker.fixed-mana.v1","multikicker":{"instance_id":"front:multikicker:line:1","requirements":{"B":0,"C":0,"G":0,"GENERIC":0,"R":1,"U":0,"W":0},"schema_version":1},"requires_complete_card_program":true,"schema_version":1})],
        ..Default::default() }], faces: vec![crate::lowering::input::FaceIR { face_id: "front".into(),
            ..Default::default() }], ..Default::default() };
    let mut ability = AbilityIR { event: "permanent.enter.self".into(), active_zone: "battlefield".into(),
        capability_dependencies: ["casting.multikicker.fixed_mana","damage.amount.positive","damage.result.multitype_permanent","damage.result.player_life","damage.source.stack_current_or_lki","quantity_expression.declared_effect_amount","quantity_expression.multikicker_count","quantity_expression.scalar_effect_amount","target.revalidate_resolution","trigger.event.normalized_zone_change","trigger.placement.apnap"].map(str::to_owned).to_vec(),
        effects: vec![json!({"amount":{"binding_id":null,"characteristic":null,"coefficient":2,"history_fact":null,"kind":"scalar_effect_amount","multikicker":{"instance_id":"front:multikicker:line:1","requirements":{"B":0,"C":0,"G":0,"GENERIC":0,"R":1,"U":0,"W":0},"schema_version":1},"origin":"multikicker_count","schema_version":5},"op":"damage","source":"$source","target":"$target.0"})], ..Default::default() };
    let lower = |ability: &AbilityIR| {
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(ability).unwrap();
        lower_self_entry_multikicker_damage(&ctx, ability.effects[0].as_object().unwrap(), &[TargetRequirement::PlayerOrPlaneswalker])
    };
    let Operation::DamageAmount { target: 0, amount: AmountExpr::Adjusted { expr, arithmetic } } = lower(&ability).unwrap()
        else { panic!("expected an authenticated entry add-on"); };
    assert_eq!(arithmetic.multiplier, 2);
    assert!(matches!(*expr, AmountExpr::Captured(BoundAmountRef::PaidAddonCount { .. })));
    ability.effects[0]["amount"]["multikicker"]["requirements"]["R"] = json!(2);
    assert!(lower(&ability).is_err());
}
