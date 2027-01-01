//! Closed damage and life effects whose recipients are selected as a set.
use _np_rules_native::game::artifacts::action_targets::{
    TargetCount, TargetGroup, TargetRequirement,
};
use _np_rules_native::game::artifacts::quantity::{
    AmountExpr, BoundAmountRef, ObjectRead, QueryDomain, QueryReduction, RoundingMode,
};
use _np_rules_native::game::artifacts::recipient::{CompanionGain, DamageBatch, LifeBatch};
use _np_rules_native::game::artifacts::{
    ControllerRelation, ObjectPredicate, Operation, RecipientRef,
};
use _np_rules_native::game::state::Zone;
use serde_json::{Map, Value, json};

use super::super::helpers::{
    has_all_caps, is_event_zone, lower_life_amount, req_positive_u32, require_ability,
    require_exact_keys,
};
use crate::lowering::context::{
    LoweringContext, LoweringResult, as_u16, err, is_spell_source, str_field,
};

pub(super) fn lower_received_damage_opponent_gain(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    require_exact_keys(map, &["op", "scope", "delta", "public_life_gain_version"])?;
    if ctx.schema_version < 6
        || !is_event_zone(ctx, "damage.received", "battlefield")
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || ability.effects.as_slice() != [Value::Object(map.clone())]
        || str_field(map, "op") != Some("life")
        || str_field(map, "scope") != Some("controller_opponents")
        || as_u16(&map["public_life_gain_version"]) != Some(1)
        || ability.event_condition.as_ref()
            != Some(&json!({"field":"target","op":"eq","value":"$source.ref"}))
        || !has_all_caps(
            ctx,
            &[
                "life.change.effect",
                "life.gain.fixed_public_scope",
                "trigger.event.normalized_received_damage",
                "quantity_expression.scalar_effect_amount",
            ],
        )
        || map["delta"]
            != json!({"kind":"scalar_effect_amount","origin":"committed_event_amount",
            "schema_version":1,"coefficient":1,"binding_id":null,"history_fact":null,"characteristic":null})
    {
        return Err(err(
            "opponents' life gain requires the source's committed received damage",
        ));
    }
    Ok(Operation::GainLifeAmount {
        amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
        recipient: RecipientRef::Opponents,
    })
}

pub(in crate::lowering::instructions) fn lower_selected_player_gain(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    groups: &[TargetGroup],
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    let map = effect
        .as_object()
        .ok_or_else(|| err("selected player gain requires an effect object"))?;
    require_exact_keys(map, &["op", "players", "delta"])?;
    let [group] = groups else {
        return Err(err("selected player gain needs one announced group"));
    };
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || !targets.is_empty()
        || ctx.current_mode.is_some()
        || ctx.has_instruction_children()
        || ability.effects.as_slice() != std::slice::from_ref(effect)
        || str_field(map, "op") != Some("life")
        || str_field(map, "players") != Some("$targets")
        || group
            != &TargetGroup::new(
                group.id,
                TargetRequirement::Player,
                TargetCount::AnyNumber { minimum: 0 },
            )
        || !has_all_caps(
            ctx,
            &[
                "life.change.effect",
                "resolution.target_set.selected_player_results",
                "target.cardinality.any_number",
                "target.revalidate_resolution",
            ],
        )
    {
        return Err(err(
            "selected player gain requires one any-number player target group",
        ));
    }
    let amount = lower_life_amount(ctx, &map["delta"])?;
    if !matches!(amount, AmountExpr::Fixed(1..))
        && !matches!(&amount, AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }
        if ctx.has_capability("quantity_expression.public_query_effect_amount")
            && quantity.domain == QueryDomain::Battlefield
            && quantity.reduction == QueryReduction::MaximumManaValue
            && quantity.predicate == ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                ..Default::default()
            })
    {
        return Err(err(
            "selected player gain supports a fixed amount or greatest controlled permanent mana value",
        ));
    }
    Ok(Operation::GainLifeAmount {
        amount,
        recipient: RecipientRef::AnnouncedPlayerSet { group: group.id.0 },
    })
}

pub(super) fn lower_cast_entry_half_drain(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    require_exact_keys(map, &["op", "player", "amount", "half_life_drain"])?;
    if ctx.schema_version < 6
        || !is_event_zone(ctx, "permanent.enter.self", "battlefield")
        || targets != [TargetRequirement::OpponentPlayer]
        || ctx.has_instruction_children()
        || ability.effects.as_slice() != [Value::Object(map.clone())]
        || str_field(map, "op") != Some("lose_life")
        || str_field(map, "player") != Some("$target.0")
        || map["half_life_drain"] != json!({"schema_version":1})
        || map["amount"]
            != json!({"kind":"half_quantity","divisor":2,"rounding":"up","schema_version":1})
        || ability.event_condition.as_ref()
            != Some(&json!({"field":"source_entry_cast_by_controller","op":"eq","value":true}))
        || !has_all_caps(
            ctx,
            &[
                "life.change.effect",
                "life.loss.half_current_player",
                "target.revalidate_resolution",
                "trigger.condition.source_entry_cast",
                "trigger.event.normalized_zone_change",
            ],
        )
    {
        return Err(err(
            "half-life drain requires one opponent on the source's cast entry",
        ));
    }
    Ok(Operation::LifeBatch {
        batch: LifeBatch {
            amount: AmountExpr::FractionOfSubject {
                divisor: 2,
                rounding: RoundingMode::Up,
            },
            losers: RecipientRef::AnnouncedTarget { slot: 0 },
            gain: CompanionGain::CommittedLoss {
                recipient: RecipientRef::Controller,
            },
        },
    })
}

pub(super) fn lower_optional_entrant_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    source: &Map<String, Value>,
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::instruction_path::InstructionBranch;
    let ability = require_ability(ctx)?;
    if ctx.schema_version < 6
        || !is_event_zone(ctx, "permanent.enter", "battlefield")
        || str_field(map, "op") != Some("damage")
        || str_field(map, "target") != Some("$target.0")
        || json!({"event":"permanent.enter","kind":"event_damage_source","schema_version":1})
            .as_object()
            != Some(source)
        || ability.effects.as_slice()
            != [json!({
                "op":"offer_optional_effect","player":"$controller","effects":[map]
            })]
        || !ctx.instruction_path().is_some_and(|path| {
            path.root() == 0
                && matches!(path.children(), [child]
                if child.slot == 0 && child.branch == InstructionBranch::Optional)
        })
        || !has_all_caps(
            ctx,
            &[
                "effect.choice.optional_fixed",
                "damage.amount.positive",
                "damage.result.multitype_permanent",
                "damage.result.player_life",
                "damage.source.event_object_current_or_lki",
                "damage.source.stack_current_or_lki",
                "target.revalidate_resolution",
                "trigger.effect.fixed_event",
                "trigger.event.normalized_zone_change",
            ],
        )
        || ability.event_condition.as_ref()
            != Some(&json!({"all":[
                {"field":"controller","op":"eq","value":"$source.controller"},
                {"field":"subtypes","op":"contains_any","value":["beast"]}
            ]}))
    {
        return Err(err(
            "optional damage requires the exact controlled Beast entrant and one opponent-or-planeswalker target",
        ));
    }
    Ok(Operation::DamageFromOccurrence {
        target: 0,
        amount: AmountExpr::Fixed(
            i32::try_from(req_positive_u32(map, "amount")?)
                .map_err(|_| err("entrant damage exceeds i32"))?,
        ),
    })
}

pub(super) fn lower_treasure_paid_cast_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    require_exact_keys(map, &["op", "source", "amount"])?;
    if ctx.schema_version < 6
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || ability.effects.as_slice() != [Value::Object(map.clone())]
        || str_field(map, "source") != Some("$source")
        || ability.event_condition.as_ref()
            != Some(&json!({"all":[
                {"field":"controller","op":"eq","value":"$source.controller"},
                {"field":"cast_paid_with_treasure_mana","op":"truthy","value":true}
            ]}))
        || !has_all_caps(
            ctx,
            &[
                "permanent.class.fixed_lifecycle",
                "quantity_expression.cast_spell_mana_value",
                "quantity_expression.scalar_effect_amount",
                "trigger.condition.cast_paid_with_treasure_mana",
            ],
        )
        || map["amount"]
            != json!({"kind":"scalar_effect_amount","origin":"committed_cast_spell_mana_value",
            "schema_version":8,"coefficient":1,"binding_id":null,"history_fact":null,"characteristic":"mana_value"})
    {
        return Err(err(
            "opponent damage needs the controller's committed Treasure-paid spell mana value",
        ));
    }
    Ok(Operation::DamageBatch {
        batch: DamageBatch {
            amount: AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue),
            recipients: vec![RecipientRef::Opponents],
        },
    })
}

pub(super) fn lower_upkeep_treasure_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::{CardType, quantity::AmountArithmetic};
    let ability = require_ability(ctx)?;
    require_exact_keys(map, &["op", "source", "target", "amount"])?;
    if ctx.schema_version < 6
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || ability.effects.as_slice() != [Value::Object(map.clone())]
        || str_field(map, "op") != Some("damage")
        || str_field(map, "source") != Some("$source")
        || str_field(map, "target") != Some("$controller")
        || ability.event_condition.as_ref()
            != Some(&json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"step","op":"eq","value":"upkeep"}
            ]}))
        || !has_all_caps(
            ctx,
            &[
                "damage.amount.positive",
                "damage.result.player_life",
                "damage.source.stack_current_or_lki",
                "trigger.effect.fixed_event",
            ],
        )
    {
        return Err(err(
            "Treasure count damage requires an untargeted controller upkeep trigger",
        ));
    }
    let amount = crate::lowering::quantities::lower_amount(&map["amount"], ctx.schema_version)?;
    if !matches!(&amount, AmountExpr::Adjusted { expr, arithmetic: AmountArithmetic {
        multiplier: 2, offset: 0, divisor: None, rounding: None,
    }} if matches!(expr.as_ref(), AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }
        if quantity.domain == QueryDomain::Battlefield && quantity.reduction == QueryReduction::Count
            && quantity.predicate == ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Artifact], subtypes_all: vec!["treasure".into()],
                ..Default::default()
            }))
    {
        return Err(err(
            "upkeep damage needs twice the live controlled Treasure count",
        ));
    }
    Ok(Operation::DamageToAmount {
        amount,
        recipient: RecipientRef::Controller,
    })
}

pub(super) fn lower_cycling_opponent_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    require_exact_keys(map, &["op", "source", "amount"])?;
    if ctx.schema_version < 6
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || ability.effects.as_slice() != [Value::Object(map.clone())]
        || str_field(map, "op") != Some("damage_each_opponent")
        || str_field(map, "source") != Some("$source")
        || ability.event_condition.as_ref()
            != Some(&json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"card","op":"ne","value":"$source.ref"}
            ]}))
        || !has_all_caps(
            ctx,
            &[
                "damage.amount.positive",
                "damage.result.player_life",
                "damage.source.stack_current_or_lki",
                "trigger.event.normalized_public_action",
            ],
        )
    {
        return Err(err(
            "opponent damage requires another card cycled by the source controller",
        ));
    }
    Ok(Operation::DamageBatch {
        batch: DamageBatch {
            amount: AmountExpr::Fixed(
                i32::try_from(req_positive_u32(map, "amount")?)
                    .map_err(|_| err("cycled damage exceeds i32"))?,
            ),
            recipients: vec![RecipientRef::Opponents],
        },
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    #[test]
    fn opponents_gain_only_from_the_sources_received_damage() {
        let node = json!({"delta":{"binding_id":null,"characteristic":null,"coefficient":1,"history_fact":null,"kind":"scalar_effect_amount","origin":"committed_event_amount","schema_version":1},"op":"life","public_life_gain_version":1,"scope":"controller_opponents"});
        let mut ability = AbilityIR {
            event: "damage.received".into(),
            active_zone: "battlefield".into(),
            effects: vec![node.clone()],
            capability_dependencies: json!([
                "life.change.effect",
                "life.gain.fixed_public_scope",
                "quantity_expression.declared_effect_amount",
                "quantity_expression.scalar_effect_amount",
                "trigger.effect.fixed_event",
                "trigger.event.normalized_damage",
                "trigger.event.normalized_received_damage",
                "trigger.placement.apnap"
            ])
            .as_array()
            .unwrap()
            .iter()
            .map(|cap| cap.as_str().unwrap().into())
            .collect(),
            event_condition: Some(json!({"field":"target","op":"eq","value":"$source.ref"})),
            ..Default::default()
        };
        let record = CardRecord::default();
        let program = CardProgram::default();
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ability);

        let map = node.as_object().unwrap();
        assert!(matches!(
            lower_received_damage_opponent_gain(&ctx, map, &[]).unwrap(),
            Operation::GainLifeAmount {
                amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
                recipient: RecipientRef::Opponents
            }
        ));
        ability.event_condition.as_mut().unwrap()["field"] = json!("source");
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ability);
        assert!(lower_received_damage_opponent_gain(&ctx, map, &[]).is_err());
    }

    #[test]
    fn cast_entry_half_drain_loses_the_announced_opponents_rounded_half() {
        let node = json!({"amount":{"divisor":2,"kind":"half_quantity","rounding":"up","schema_version":1},"half_life_drain":{"schema_version":1},"op":"lose_life","player":"$target.0"});
        let mut ability = AbilityIR {
            event: "permanent.enter.self".into(),
            active_zone: "battlefield".into(),
            effects: vec![node.clone()],
            capability_dependencies: json!([
                "life.change.effect",
                "life.loss.half_current_player",
                "target.revalidate_resolution",
                "trigger.condition.source_entry_cast",
                "trigger.effect.fixed_event",
                "trigger.event.normalized_zone_change",
                "trigger.placement.apnap"
            ])
            .as_array()
            .unwrap()
            .iter()
            .map(|cap| cap.as_str().unwrap().into())
            .collect(),
            event_condition: Some(
                json!({"field":"source_entry_cast_by_controller","op":"eq","value":true}),
            ),
            ..Default::default()
        };
        let record = CardRecord::default();
        let program = CardProgram::default();
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ability);

        let map = node.as_object().unwrap();
        assert!(matches!(
            lower_cast_entry_half_drain(&ctx, map, &[TargetRequirement::OpponentPlayer]).unwrap(),
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::FractionOfSubject {
                        divisor: 2,
                        rounding: RoundingMode::Up
                    },
                    losers: RecipientRef::AnnouncedTarget { slot: 0 },
                    gain: CompanionGain::CommittedLoss {
                        recipient: RecipientRef::Controller
                    },
                }
            }
        ));
        assert!(lower_cast_entry_half_drain(&ctx, map, &[TargetRequirement::Player]).is_err());
        ability.event_condition = None;
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ability);
        assert!(
            lower_cast_entry_half_drain(&ctx, map, &[TargetRequirement::OpponentPlayer]).is_err()
        );
    }

    #[test]
    fn opponent_damage_reads_the_treasure_paid_spell_amount_and_other_cycling_only() {
        {
            let node = json!({"amount":{"binding_id":null,"characteristic":"mana_value","coefficient":1,"history_fact":null,"kind":"scalar_effect_amount","origin":"committed_cast_spell_mana_value","schema_version":8},"op":"damage_each_opponent","source":"$source"});
            let mut ability = AbilityIR {
                event: "spell.cast".into(),
                active_zone: "battlefield".into(),
                effects: vec![node.clone()],
                capability_dependencies: json!([
                    "permanent.class.fixed_lifecycle",
                    "quantity_expression.cast_spell_mana_value",
                    "quantity_expression.scalar_effect_amount",
                    "trigger.condition.cast_paid_with_treasure_mana"
                ])
                .as_array()
                .unwrap()
                .iter()
                .map(|cap| cap.as_str().unwrap().into())
                .collect(),
                event_condition: Some(
                    json!({"all":[{"field":"controller","op":"eq","value":"$source.controller"},{"field":"cast_paid_with_treasure_mana","op":"truthy","value":true}]}),
                ),
                ..Default::default()
            };
            let record = CardRecord::default();
            let program = CardProgram::default();
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(&ability);

            let map = node.as_object().unwrap();
            let Operation::DamageBatch { batch } =
                lower_treasure_paid_cast_damage(&ctx, map, &[]).unwrap()
            else {
                panic!("missing committed cast damage");
            };
            assert_eq!(
                batch.amount,
                AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue)
            );
            assert_eq!(batch.recipients, [RecipientRef::Opponents]);
            ability.event_condition.as_mut().unwrap()["all"][1]["value"] = json!(false);
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(&ability);
            assert!(lower_treasure_paid_cast_damage(&ctx, map, &[]).is_err());
        }
        {
            let node = json!({"amount":1,"op":"damage_each_opponent","source":"$source"});
            let mut ability = AbilityIR {
                event: "card.cycled".into(),
                active_zone: "battlefield".into(),
                effects: vec![node.clone()],
                capability_dependencies: json!([
                    "damage.amount.positive",
                    "damage.result.player_life",
                    "damage.source.stack_current_or_lki",
                    "trigger.effect.fixed_event",
                    "trigger.event.normalized_public_action",
                    "trigger.placement.apnap"
                ])
                .as_array()
                .unwrap()
                .iter()
                .map(|cap| cap.as_str().unwrap().into())
                .collect(),
                event_condition: Some(
                    json!({"all":[{"field":"player","op":"eq","value":"$source.controller"},{"field":"card","op":"ne","value":"$source.ref"}]}),
                ),
                ..Default::default()
            };
            let record = CardRecord::default();
            let program = CardProgram::default();
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(&ability);

            let map = node.as_object().unwrap();
            let Operation::DamageBatch { batch } =
                lower_cycling_opponent_damage(&ctx, map, &[]).unwrap()
            else {
                panic!("missing cycling damage");
            };
            assert_eq!(batch.amount, AmountExpr::Fixed(1));
            assert_eq!(batch.recipients, [RecipientRef::Opponents]);
            ability.event_condition.as_mut().unwrap()["all"][1]["op"] = json!("eq");
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(&ability);
            assert!(lower_cycling_opponent_damage(&ctx, map, &[]).is_err());
        }
    }

    #[test]
    fn controller_upkeep_damage_counts_only_controlled_treasures() {
        let node = json!({"amount":{"coefficient":2,"kind":"public_query_effect_amount","quantity":{"counter_name":null,"exclude_attached_object":false,"exclude_source":false,"query":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,"subtypes_all":["treasure"],"supertypes_all":[],"tapped":null,"token":null,"types_all":["artifact"],"types_any":[],"zones":["battlefield"]},"schema_version":1,"scope":"controller_zone"},"schema_version":1},"op":"damage","source":"$source","target":"$controller"});
        let mut ability = AbilityIR {
            event: "step.begin".into(),
            active_zone: "battlefield".into(),
            effects: vec![node.clone()],
            capability_dependencies: json!([
                "damage.amount.positive",
                "damage.result.player_life",
                "damage.source.stack_current_or_lki",
                "quantity_expression.public_query_effect_amount",
                "trigger.effect.fixed_event",
                "trigger.placement.apnap"
            ])
            .as_array()
            .unwrap()
            .iter()
            .map(|cap| cap.as_str().unwrap().into())
            .collect(),
            event_condition: Some(
                json!({"all":[{"field":"player","op":"eq","value":"$source.controller"},{"field":"step","op":"eq","value":"upkeep"}]}),
            ),
            ..Default::default()
        };
        let record = CardRecord::default();
        let program = CardProgram::default();
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ability);

        let map = node.as_object().unwrap();
        assert!(matches!(
            super::super::lower_damage(&ctx, map, &[], &mut Vec::new()).unwrap(),
            Operation::DamageToAmount {
                recipient: RecipientRef::Controller,
                ..
            }
        ));
        ability.event_condition.as_mut().unwrap()["all"][1]["value"] = json!("end");
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ability);
        assert!(super::super::lower_damage(&ctx, map, &[], &mut Vec::new()).is_err());
    }

    #[test]
    fn selected_player_gain_distinguishes_fixed_and_live_maximum_amounts() {
        let group = TargetGroup::new(
            _np_rules_native::game::artifacts::action_targets::TargetGroupId(0),
            TargetRequirement::Player,
            TargetCount::AnyNumber { minimum: 0 },
        );
        {
            let node = json!({"delta":6,"op":"life","players":"$targets"});
            let mut ability = AbilityIR {
                event: "resolve".into(),
                active_zone: "stack".into(),
                effects: vec![node.clone()],
                capability_dependencies: json!([
                    "life.change.effect",
                    "resolution.target_set.selected_player_results",
                    "target.cardinality.any_number",
                    "target.revalidate_resolution"
                ])
                .as_array()
                .unwrap()
                .iter()
                .map(|cap| cap.as_str().unwrap().into())
                .collect(),

                ..Default::default()
            };
            let record = CardRecord::default();
            let program = CardProgram::default();
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(&ability);

            assert!(matches!(
                lower_selected_player_gain(&ctx, &node, &[], std::slice::from_ref(&group)).unwrap(),
                Operation::GainLifeAmount {
                    amount: AmountExpr::Fixed(6),
                    recipient: RecipientRef::AnnouncedPlayerSet { group: 0 }
                }
            ));
            ability.effects[0]["players"] = json!("all");
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(&ability);
            assert!(
                lower_selected_player_gain(
                    &ctx,
                    &ability.effects[0],
                    &[],
                    std::slice::from_ref(&group)
                )
                .is_err()
            );
        }
        {
            let node = json!({"delta":{"coefficient":1,"kind":"public_query_effect_amount","quantity":{"counter_name":null,"exclude_attached_object":false,"exclude_source":false,"mana_colors":[],"multiplier":1,"offset":0,"query":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["battlefield"]},"reduction":"maximum_mana_value","schema_version":2,"scope":"controller_zone"},"schema_version":1},"op":"life","players":"$targets"});
            let mut ability = AbilityIR {
                event: "resolve".into(),
                active_zone: "stack".into(),
                effects: vec![node.clone()],
                capability_dependencies: json!([
                    "life.change.effect",
                    "quantity_expression.public_query_effect_amount",
                    "resolution.target_set.selected_player_results",
                    "target.cardinality.any_number",
                    "target.revalidate_resolution"
                ])
                .as_array()
                .unwrap()
                .iter()
                .map(|cap| cap.as_str().unwrap().into())
                .collect(),

                ..Default::default()
            };
            let record = CardRecord::default();
            let program = CardProgram::default();
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(&ability);

            assert!(
                matches!(lower_selected_player_gain(&ctx,&node,&[],std::slice::from_ref(&group)).unwrap(),
                Operation::GainLifeAmount { amount: AmountExpr::PublicQuery { quantity, .. },
                    recipient: RecipientRef::AnnouncedPlayerSet { group: 0 } }
                if quantity.reduction == QueryReduction::MaximumManaValue)
            );
            let mut minimum = group.clone();
            minimum.count = TargetCount::Fixed(1);
            assert!(lower_selected_player_gain(&ctx, &node, &[], &[minimum]).is_err());
        }
    }
}

fn attacking_creature_drain_node() -> Value {
    json!({"op":"foul_tongue_shriek_attacking_drain", "player":"$controller", "version":1})
}

/// Recover the declared opponent required by the closed opcode and printed clause.
pub(in crate::lowering) fn attacking_creature_drain_target(ctx: &LoweringContext<'_>) -> bool {
    ctx.schema_version >= 6 && is_spell_source(ctx)
        && ctx.face.is_some_and(|face| face.oracle_text.lines().any(|line|
            line == "Target opponent loses 1 life for each attacking creature you control. You gain that much life."))
        && ctx.current_ability.is_some_and(|ability| ability.target_schema.is_none()
            && ability.modes.is_empty() && ability.effects == [attacking_creature_drain_node()]
            && ability.has_capability("spell.drain.attacking_creatures_you_control"))
}

/// Snapshot the controller's current attacking creatures for both parts of the drain.
pub(in crate::lowering::instructions) fn lower_attacking_creature_drain(
    ctx: &crate::lowering::context::LoweringContext<'_>,
    map: &serde_json::Map<String, serde_json::Value>,
    targets: &[_np_rules_native::game::artifacts::TargetRequirement],
    _derivatives: &mut Vec<_np_rules_native::game::artifacts::TokenDefinition>,
) -> crate::lowering::context::LoweringResult<_np_rules_native::game::artifacts::Operation> {
    use _np_rules_native::game::artifacts::{
        CardType, ObjectPredicate, Operation, RecipientRef, TargetRequirement,
        object_predicate::{CombatStateFilter, ControllerRelation},
        quantity::{AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction},
        recipient::{CompanionGain, LifeBatch},
    };
    let expected = attacking_creature_drain_node();
    if ctx.schema_version < 6 || !crate::lowering::context::is_spell_source(ctx)
        || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || targets != [TargetRequirement::OpponentPlayer]
        || !ctx.has_capability("spell.drain.attacking_creatures_you_control")
        || !ctx.current_ability.is_some_and(|ability| ability.effects == [expected.clone()])
        || expected.as_object() != Some(map)
    {
        return Err(crate::lowering::context::err("attacking creature drain requires its sole opponent target"));
    }
    let amount = AmountExpr::PublicQuery {
        quantity: QueryQuantity {
            domain: QueryDomain::Battlefield, reduction: QueryReduction::Count,
            predicate: ObjectPredicate {
                zones: vec![_np_rules_native::game::state::Zone::Battlefield],
                types_all: vec![CardType::Creature], controller: ControllerRelation::ContextController,
                combat_state: Some(CombatStateFilter::Attacking), ..Default::default()
            },
        },
        read: ObjectRead::Current,
    };
    Ok(Operation::LifeBatch { batch: LifeBatch {
        amount: amount.clone(),
        losers: RecipientRef::AnnouncedTarget { slot: 0 },
        gain: CompanionGain::Simultaneous { amount, recipient: RecipientRef::Controller },
    } })
}
