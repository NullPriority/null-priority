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
