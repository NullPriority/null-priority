//! Retain the independently announced opponent, growth and shrink clauses.

use crate::lowering::context::{LoweringContext, LoweringResult, err, is_spell_source};
use crate::lowering::instructions::helpers::{has_all_caps, req_i32, req_positive_u32};
use crate::lowering::targets::is_creature_target_list;
use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroup};
use _np_rules_native::game::artifacts::instruction::CreatureClauseAction;
use _np_rules_native::game::artifacts::quantity::AmountExpr;
use _np_rules_native::game::artifacts::recipient::{CompanionGain, LifeBatch};
use _np_rules_native::game::artifacts::{Operation, RecipientRef, TargetRequirement};
use serde_json::{Value, json};

fn schema() -> Value {
    json!({"groups":[
        {"categories":["player"],"id":"clause_0","max":1,"min":1,"player_relation":"opponent","zones":["player"]},
        {"categories":["permanent"],"id":"clause_1","max":1,"min":0,"types_any":["creature"],"zones":["battlefield"]},
        {"categories":["permanent"],"id":"clause_2","max":1,"min":0,"types_any":["creature"],"zones":["battlefield"]}
    ]})
}

fn modifier(group: u8, power: &Value, toughness: &Value) -> Value {
    json!({"cards":format!("$target_group.clause_{group}"),"keywords":[],"maximum_targets":1,
        "op":"apply_source_characteristics_until_end_of_turn","power":power,"schema_version":6,
        "toughness":toughness})
}

pub(crate) fn has_drain_and_creature_clauses(targets: &Value, effects: &[Value]) -> bool {
    *targets == schema()
        && matches!(effects, [drain, plus, minus]
        if drain == &json!({"op":"drain_opponent","target":"$target_group.clause_0.0","amount":drain["amount"]})
            && plus == &modifier(1, &plus["power"], &plus["toughness"])
            && minus == &modifier(2, &minus["power"], &minus["toughness"]))
}

pub(crate) fn lower(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    groups: &[TargetGroup],
) -> LoweringResult<Operation> {
    let fail = || {
        err(
            "drain and creature modifiers require a fixed opponent and two independent optional creature clauses",
        )
    };
    let [opponent, plus, minus] = groups else {
        return Err(fail());
    };
    let creature = |group: &TargetGroup| {
        group.count == TargetCount::up_to(1)
            && is_creature_target_list(std::slice::from_ref(&group.requirement))
    };
    let ability = ctx.current_ability.ok_or_else(fail)?;
    let index = ctx.current_instruction_index.ok_or_else(fail)?;
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || !targets.is_empty()
        || ctx.current_mode.is_some()
        || ctx.has_instruction_children()
        || !ability
            .target_schema
            .as_ref()
            .is_some_and(|schema| has_drain_and_creature_clauses(schema, &ability.effects))
        || ability.effects.get(index) != Some(effect)
        || groups.iter().enumerate().any(|(i, group)| {
            usize::from(group.id.0) != i
                || group.globally_distinct
                || group.division.is_some()
                || group.division_spec.is_some()
        })
        || opponent.requirement != TargetRequirement::OpponentPlayer
        || !matches!(
            opponent.count,
            TargetCount::Fixed(1)
                | TargetCount::Range {
                    minimum: 1,
                    maximum: 1
                }
        )
        || !creature(plus)
        || !creature(minus)
        || !has_all_caps(
            ctx,
            &[
                "life.change.effect",
                "target.revalidate_resolution",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "continuous.resolution.fixed_target_characteristic_set",
            ],
        )
    {
        return Err(fail());
    }
    let raw = effect.as_object().ok_or_else(fail)?;
    match index {
        0 => {
            let amount = i32::try_from(req_positive_u32(raw, "amount")?).map_err(|_| fail())?;
            Ok(Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(amount),
                    losers: RecipientRef::AnnouncedPlayerSet { group: 0 },
                    gain: CompanionGain::Simultaneous {
                        amount: AmountExpr::Fixed(amount),
                        recipient: RecipientRef::Controller,
                    },
                },
            })
        }
        1 | 2 => {
            let power = req_i32(raw, "power")?;
            let toughness = req_i32(raw, "toughness")?;
            if (index == 1 && (power <= 0 || toughness <= 0))
                || (index == 2 && (power >= 0 || toughness >= 0))
            {
                return Err(fail());
            }
            Ok(Operation::ApplyCreatureClause {
                group: u16::try_from(index).map_err(|_| fail())?,
                action: CreatureClauseAction::ModifyFixedStats { power, toughness },
            })
        }
        _ => Err(fail()),
    }
}
