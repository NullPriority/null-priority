//! Closed damage and life effects whose recipients are selected as a set.
use np_card_program::artifacts::action_targets::{
    TargetCount, TargetGroup, TargetRequirement,
};
use np_card_program::artifacts::quantity::{
    AmountExpr, BoundAmountRef, ObjectRead, QueryDomain, QueryReduction, RoundingMode,
};
use np_card_program::artifacts::recipient::{CompanionGain, DamageBatch, LifeBatch};
use np_card_program::artifacts::{
    ControllerRelation, ObjectPredicate, Operation, RecipientRef,
};
use np_game_types::object::Zone;
use serde_json::{Map, Value, json};

use np_lower_inst_helpers::helpers::{
    has_all_caps, is_event_zone, lower_life_amount, req_positive_u32, require_ability,
    require_exact_keys,
};
use np_lowering_input::context::{
    LoweringContext, LoweringResult, as_u16, err, is_spell_source, str_field,
};

pub fn lower_received_damage_opponent_gain(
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

pub fn lower_selected_player_gain(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    groups: &[TargetGroup],
    hooks: &crate::DamageLifeHooks,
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
    let amount = lower_life_amount(ctx, &map["delta"], &hooks.helpers)?;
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

pub fn lower_cast_entry_half_drain(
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

pub fn lower_optional_entrant_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    source: &Map<String, Value>,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::instruction_path::InstructionBranch;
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

pub fn lower_treasure_paid_cast_damage(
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

pub fn lower_upkeep_treasure_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::{CardType, quantity::AmountArithmetic};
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
    let amount = np_lower_queries::quantities::lower_amount(&map["amount"], ctx.schema_version)?;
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

pub fn lower_cycling_opponent_damage(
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
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};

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
            crate::lower_damage(&ctx, map, &[], &mut Vec::new(), &crate::noop_hooks()).unwrap(),
            Operation::DamageToAmount {
                recipient: RecipientRef::Controller,
                ..
            }
        ));
        ability.event_condition.as_mut().unwrap()["all"][1]["value"] = json!("end");
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ability);
        assert!(crate::lower_damage(&ctx, map, &[], &mut Vec::new(), &crate::noop_hooks()).is_err());
    }

    #[test]
    fn selected_player_gain_distinguishes_fixed_and_live_maximum_amounts() {
        let group = TargetGroup::new(
            np_card_program::artifacts::action_targets::TargetGroupId(0),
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
                lower_selected_player_gain(&ctx, &node, &[], std::slice::from_ref(&group), &crate::noop_hooks()).unwrap(),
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
                , &crate::noop_hooks())
                .is_err()
            );
        }
        {
            let node = json!({"delta":{"coefficient":1,"kind":"public_query_effect_amount","quantity":{"counter_name":null,"exclude_attached_object":false,"exclude_source":false,"mana_colors":[],"multiplier":1,"offset":0,"query":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["battlefield"]},"reduction":"maximum_mana_value","schema_version":2,"scope":"controller_zone"},"schema_version":1},"op":"life","players":"$targets"});
            let ability = AbilityIR {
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
                matches!(lower_selected_player_gain(&ctx,&node,&[],std::slice::from_ref(&group), &crate::noop_hooks()).unwrap(),
                Operation::GainLifeAmount { amount: AmountExpr::PublicQuery { quantity, .. },
                    recipient: RecipientRef::AnnouncedPlayerSet { group: 0 } }
                if quantity.reduction == QueryReduction::MaximumManaValue)
            );
            let mut minimum = group.clone();
            minimum.count = TargetCount::Fixed(1);
            assert!(lower_selected_player_gain(&ctx, &node, &[], &[minimum], &crate::noop_hooks()).is_err());
        }
    }
}

fn attacking_creature_drain_node() -> Value {
    json!({"op":"foul_tongue_shriek_attacking_drain", "player":"$controller", "version":1})
}

/// Recover the declared opponent required by the closed opcode and printed clause.
pub fn attacking_creature_drain_target(ctx: &LoweringContext<'_>) -> bool {
    ctx.schema_version >= 6 && is_spell_source(ctx)
        && ctx.face.is_some_and(|face| face.oracle_text.lines().any(|line|
            line == "Target opponent loses 1 life for each attacking creature you control. You gain that much life."))
        && ctx.current_ability.is_some_and(|ability| ability.target_schema.is_none()
            && ability.modes.is_empty() && ability.effects == [attacking_creature_drain_node()]
            && ability.has_capability("spell.drain.attacking_creatures_you_control"))
}

/// Snapshot the controller's current attacking creatures for both parts of the drain.
pub fn lower_attacking_creature_drain(
    ctx: &np_lowering_input::context::LoweringContext<'_>,
    map: &serde_json::Map<String, serde_json::Value>,
    targets: &[np_card_program::artifacts::TargetRequirement],
    _derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
) -> np_lowering_input::context::LoweringResult<np_card_program::artifacts::Operation> {
    use np_card_program::artifacts::{
        CardType, ObjectPredicate, Operation, RecipientRef, TargetRequirement,
        object_predicate::{CombatStateFilter, ControllerRelation},
        quantity::{AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction},
        recipient::{CompanionGain, LifeBatch},
    };
    let expected = attacking_creature_drain_node();
    if ctx.schema_version < 6 || !np_lowering_input::context::is_spell_source(ctx)
        || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || targets != [TargetRequirement::OpponentPlayer]
        || !ctx.has_capability("spell.drain.attacking_creatures_you_control")
        || !ctx.current_ability.is_some_and(|ability| ability.effects == [expected.clone()])
        || expected.as_object() != Some(map)
    {
        return Err(np_lowering_input::context::err("attacking creature drain requires its sole opponent target"));
    }
    let amount = AmountExpr::PublicQuery {
        quantity: QueryQuantity {
            domain: QueryDomain::Battlefield, reduction: QueryReduction::Count,
            predicate: ObjectPredicate {
                zones: vec![np_game_types::object::Zone::Battlefield],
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

/// Auras which mirror a committed combat hit may use the original attached
/// creature as dealer. The condition and the opponent exclusion are coupled.
pub fn is_exact_auras_dealer_repeat(
    ctx: &LoweringContext<'_>, ability: &np_lowering_input::input::AbilityIR, map: &Map<String, Value>,
) -> LoweringResult<bool> {
    use np_card_program::artifacts::DamageDealtFilter;
    use serde_json::json;
    if ability.event != "damage.dealt" || !map.contains_key("enchanted_combat_dealer") { return Ok(false); }
    let type_line = ctx.face.map_or(ctx.record.type_line.as_str(), |face| face.type_line.as_str());
    let (_, types, subtypes) = np_lowering_input::input::parse_type_line(type_line);
    if !types.iter().any(|kind| kind == "enchantment") || !subtypes.iter().any(|kind| kind == "aura")
        || !["attachment.reference.current_or_lki", "damage.result.enchanted_creature_combat_other_opponents",
            "quantity_expression.scalar_effect_amount", "trigger.event.normalized_damage"].into_iter()
            .all(|cap| ability.has_capability(cap))
        || json!({ "op":"damage_each_opponent", "enchanted_combat_dealer":true,
            "exclude_original_damaged_player":true,
            "source":{"event":"damage.dealt","kind":"event_damage_source","schema_version":1},
            "amount":{"binding_id":null,"characteristic":null,"coefficient":1,"history_fact":null,
                "kind":"scalar_effect_amount","origin":"committed_event_amount","schema_version":1}
        }).as_object() != Some(map)
    {
        return Err(err("attached creature damage must mirror its original combat hit to each other opponent"));
    }
    let Some(raw) = ability.event_condition.as_ref() else { return Err(err("missing attached combat condition")); };
    if np_lower_triggers::combat::damage::lower_damage_dealt_condition(raw)? != DamageDealtFilter::attached_creature_hits_opponent() {
        return Err(err("attached combat copy requires the exact creature and opponent filter"));
    }
    Ok(true)
}


pub fn lower_equipped_tap_opponent_damage(
    ctx: &LoweringContext<'_>, ability: &np_lowering_input::input::AbilityIR, map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    let type_line = ctx.face.map_or(ctx.record.type_line.as_str(), |face| face.type_line.as_str());
    let (_, types, subtypes) = np_lowering_input::input::parse_type_line(type_line);
    let Some(amount) = np_lower_triggers::tap_mana::equipped_tap_damage_amount(ability)
        .filter(|_| ability.effects[0].as_object() == Some(map) && types.iter().any(|kind| kind == "artifact")
            && subtypes.iter().any(|kind| kind == "equipment")) else {
        return Err(err("tap opponent damage requires a checked equipped-creature occurrence"));
    };
    Ok(Operation::TappedCreatureDamageEachOpponent { amount })
}


#[cfg(test)]
#[test]
fn attached_damage_results_require_the_pinned_dealer_and_opponent_scope() {
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
    for (type_line, event, condition, effect, caps) in [
        ("Artifact — Equipment", "permanent.tap",
            json!({"field":"source_attachment_target_ref","op":"eq","value":"$context.card"}),
            json!({"amount":1,"op":"damage_each_opponent","source":{"event":"permanent.tap","kind":"event_damage_source","schema_version":1}}),
            ["damage.amount.positive","damage.result.player_life","damage.source.event_object_current_or_lki","damage.source.stack_current_or_lki","trigger.effect.fixed_event","trigger.event.normalized_public_action","trigger.placement.apnap"].map(str::to_owned).to_vec()),
        ("Enchantment — Aura", "damage.dealt",
            json!({"all":[{"field":"source_attachment_target_ref","op":"eq","value":"$context.source"},{"field":"source_zone","op":"eq","value":"battlefield"},{"field":"source_types","op":"contains_any","value":["creature"]},{"field":"combat","op":"eq","value":true},{"field":"target_kind","op":"eq","value":"player"},{"field":"target","op":"ne","value":"$source.controller"}]}),
            json!({"amount":{"binding_id":null,"characteristic":null,"coefficient":1,"history_fact":null,"kind":"scalar_effect_amount","origin":"committed_event_amount","schema_version":1},"enchanted_combat_dealer":true,"exclude_original_damaged_player":true,"op":"damage_each_opponent","source":{"event":"damage.dealt","kind":"event_damage_source","schema_version":1}}),
            ["attachment.reference.current_or_lki","damage.amount.positive","damage.result.enchanted_creature_combat_other_opponents","damage.result.player_life","damage.source.event_object_current_or_lki","damage.source.stack_current_or_lki","quantity_expression.scalar_effect_amount","trigger.effect.fixed_event","trigger.event.normalized_damage","trigger.placement.apnap"].map(str::to_owned).to_vec()),
    ] {
        let record = CardRecord { type_line: type_line.into(), ..Default::default() };
        let program = CardProgram::default();
        let mut ability = AbilityIR { event: event.into(), active_zone: "battlefield".into(),
            event_condition: Some(condition), effects: vec![effect], capability_dependencies: caps,
            ..Default::default() };
        let lower = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(ability);
            super::lower_damage_batch(&ctx, ability.effects[0].as_object().unwrap(), &[], &mut vec![], &crate::noop_hooks())
        };
        assert_eq!(lower(&ability).unwrap(), if event == "permanent.tap" {
            Operation::TappedCreatureDamageEachOpponent { amount: 1 }
        } else { Operation::RepeatCombatDamageToOtherOpponents });
        if event == "permanent.tap" {
            ability.event_condition.as_mut().unwrap()["value"] = json!("$source.ref");
        } else { ability.effects[0]["exclude_original_damaged_player"] = json!(false); }
        assert!(lower(&ability).is_err());
    }
}


pub fn is_exact_chosen_source_controller_reflection(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> bool {
    use np_lowering_input::context::is_spell_source;
    ctx.schema_version >= 6 && is_spell_source(ctx) && targets.is_empty()
        && ctx.current_mode.is_none() && !ctx.has_instruction_children()
        && ctx.current_ability.is_some_and(|ability| ability.effects.len() == 1
            && ability.effects[0].as_object() == Some(map) && ability.target_schema.is_none())
        && has_all_caps(ctx, &["damage.prevention.aftermath.damage", "damage.prevention.persistent_amount"])
        && map.len() == 4 && map["op"] == "choose_damage_source"
        && map["source_predicate"] == json!({"colors_all":[],"colors_any":[],"controller":null,
            "exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],
            "known_to_actor":true,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,
            "token":null,"types_all":[],"types_any":[],"zones":["battlefield","command","exile","graveyard","stack"]})
        && map["shield"] == json!({ "op":"create_damage_prevention_shield", "source":"$source",
            "duration":"until_end_of_turn","mode":"next_instance","subject":"$controller",
            "aftermath":[{"fixed_amount":0,"kind":"deal_damage","per_prevented":1,"recipient":null,
                "recipient_kind":"prevented_source_controller","source":"$source"}]
        })
}


#[cfg(test)]
#[test]
#[ignore = "requires choose_option::damage_source::parse_choose_damage_source_v6 hook"]
fn chosen_source_reflection_requires_the_exact_controller_aftermath() {
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
    let record = CardRecord { type_line: "Instant".into(), ..Default::default() };
    let program = CardProgram::default();
    let mut ability = AbilityIR { event: "resolve".into(), active_zone: "stack".into(),
        effects: vec![json!({"op":"choose_damage_source","prompt":"Choose the source whose damage will be prevented.","shield":{"aftermath":[{"fixed_amount":0,"kind":"deal_damage","per_prevented":1,"recipient":null,"recipient_kind":"prevented_source_controller","source":"$source"}],"duration":"until_end_of_turn","mode":"next_instance","op":"create_damage_prevention_shield","source":"$source","subject":"$controller"},"source_predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":true,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["battlefield","command","exile","graveyard","stack"]}})],
        capability_dependencies: ["damage.prevention.aftermath.damage","damage.prevention.persistent_amount"].map(str::to_owned).to_vec(),
        ..Default::default() };
    let lower = |ability: &AbilityIR| {
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(ability);
        super::lower_choose_damage_source(&ctx, ability.effects[0].as_object().unwrap(), &[], &mut vec![], &crate::noop_hooks())
    };
    assert!(matches!(lower(&ability).unwrap(), Operation::ChooseDamageSource {
        outcome: np_card_program::artifacts::instruction::ChooseDamageSourceOutcome::ReflectNextToSourceController, ..
    }));
    ability.effects[0]["shield"]["aftermath"][0]["per_prevented"] = json!(2);
    assert!(lower(&ability).is_err());
}


pub fn lower_life_fraction_damage(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !targets.is_empty() || !is_event_zone(ctx, "activate", "battlefield")
        || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || !ctx.current_ability.is_some_and(|ability| ability.target_schema.is_none()
            && ability.effects.len() == 1 && ability.effects[0].as_object() == Some(map))
        || !has_all_caps(ctx, &["damage.batch.per_player_current_life_fraction", "damage.batch.fixed_set",
            "quantity_expression.current_player_value", "damage.source.stack_current_or_lki", "damage.result.player_life"])
        || json!({ "op":"damage_fixed_set", "source":"$source", "groups":[{"kind":"players","relation":"all"}],
            "amount":{"kind":"per_player_current_life_damage_amount","relation":"all","schema_version":1,
                "fraction":{"divisor":2,"rounding":"down","kind":"half_quantity","schema_version":1}}
        }).as_object() != Some(map)
    {
        return Err(err("per-player damage needs exactly half of each player's current life, rounded down"));
    }
    Ok(Operation::DamageEachPlayerHalfLife)
}

pub fn lower_excess_power_and_trample(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_lowering_input::context::is_spell_source;
    let amount = req_positive_u32(map, "amount")?;
    if ctx.schema_version < 6 || !is_spell_source(ctx) || !np_lower_targets::targets::is_creature_target_list(targets)
        || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || !ctx.current_ability.is_some_and(|ability| ability.effects.len() == 1 && ability.effects[0].as_object() == Some(map))
        || !has_all_caps(ctx, &["damage.result.committed_excess_power_and_trample", "combat.damage.assignment.trample",
            "continuous.resolution.fixed_characteristics_until_end_of_turn", "target.revalidate_resolution"])
        || json!({"op":"damage","source":"$source","target":"$target.0","amount":amount,
            "committed_excess_power_and_trample_version":1}).as_object() != Some(map)
    {
        return Err(err("excess power and trample needs one announced creature"));
    }
    Ok(Operation::TargetedDamageWithExcessPowerAndTrample { amount, target: 0 })
}


#[cfg(test)]
#[test]
fn half_life_damage_refuses_a_shared_amount_or_opponent_only_recipient() {
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
    let record = CardRecord { type_line: "Creature".into(), ..Default::default() };
    let program = CardProgram::default();
    let mut ability = AbilityIR { event: "activate".into(), active_zone: "battlefield".into(),
        effects: vec![json!({"amount":{"fraction":{"divisor":2,"kind":"half_quantity","rounding":"down","schema_version":1},"kind":"per_player_current_life_damage_amount","relation":"all","schema_version":1},"groups":[{"kind":"players","relation":"all"}],"op":"damage_fixed_set","source":"$source"})],
        capability_dependencies: ["damage.amount.positive","damage.batch.fixed_set","damage.batch.per_player_current_life_fraction","damage.result.player_life","damage.source.stack_current_or_lki","quantity_expression.current_player_value"].map(str::to_owned).to_vec(),
        ..Default::default() };
    let lower = |ability: &AbilityIR| {
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(ability);
        lower_life_fraction_damage(&ctx, ability.effects[0].as_object().unwrap(), &[])
    };
    assert_eq!(lower(&ability).unwrap(), Operation::DamageEachPlayerHalfLife);
    ability.effects[0]["amount"]["relation"] = json!("opponents");
    assert!(lower(&ability).is_err());
}


#[cfg(test)]
#[test]
fn excess_damage_requires_its_single_creature_and_exact_result_marker() {
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
    let record = CardRecord { type_line: "Instant".into(), ..Default::default() };
    let program = CardProgram::default();
    let mut ability = AbilityIR { event: "resolve".into(), active_zone: "stack".into(),
        effects: vec![json!({"amount":5,"committed_excess_power_and_trample_version":1,"op":"damage","source":"$source","target":"$target.0"})],
        capability_dependencies: ["combat.damage.assignment.trample","continuous.resolution.fixed_characteristics_until_end_of_turn","damage.amount.positive","damage.result.committed_excess_power_and_trample","damage.result.multitype_permanent","damage.source.stack_current_or_lki","target.revalidate_resolution"].map(str::to_owned).to_vec(),
        ..Default::default() };
    let lower = |ability: &AbilityIR| {
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(ability);
        lower_excess_power_and_trample(&ctx, ability.effects[0].as_object().unwrap(), &[TargetRequirement::Creature])
    };
    assert_eq!(lower(&ability).unwrap(), Operation::TargetedDamageWithExcessPowerAndTrample { amount:5, target:0 });
    ability.effects[0]["committed_excess_power_and_trample_version"] = json!(2);
    assert!(lower(&ability).is_err());
}
