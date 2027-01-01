//! Exact life-cycle and combat occurrence bindings for player counters.

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use _np_rules_native::game::artifacts::{
    Operation, RecipientRef, TargetRequirement,
    quantity::{AmountExpr, EffectiveStat, ObjectRead},
};
use _np_rules_native::game::state::PlayerCounterName;
use serde_json::{Map, Value, json};

pub(super) fn lower(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    let target = map.get("target").unwrap_or(&Value::Null);
    let death_rad = map.contains_key("source_death_power_rad");
    let combat_poison = map.contains_key("controlled_deathtouch_combat_poison_version");
    let sacrifice_poison = target.as_str() == Some("$context.previous_controller");
    let tap_poison =
        target.get("kind").and_then(Value::as_str) == Some("occurrence_controller_information");
    if !(death_rad || combat_poison || sacrifice_poison || tap_poison) {
        return Ok(None);
    }
    let invalid = || err("player counters lost their exact checked occurrence");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    if ctx.schema_version < 6
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || ability.active_zone != "battlefield"
        || !matches!(ability.effects.as_slice(), [sole] if sole.as_object() == Some(map))
        || !ability.has_capability("counter.producer.fixed_player_effect")
    {
        return Err(invalid());
    }
    let (event, authority, condition, expected, operation) = if death_rad {
        (
            "creature.dies.self",
            "counter.producer.source_death_power_rad",
            Value::Null,
            json!({"op":"place_player_counters","source":"$source","counter":"rad",
                "subjects":"each-opponent","rad_producer_version":1,"source_death_power_rad":1,
                "amount":{"kind":"scalar_effect_amount","origin":"source_characteristic","characteristic":"power",
                    "coefficient":1,"schema_version":1,"history_fact":null,"binding_id":null}}),
            Operation::PlacePlayerCountersAmount {
                recipient: RecipientRef::Opponents,
                counter: PlayerCounterName::rad(),
                amount: AmountExpr::SourceStat {
                    characteristic: EffectiveStat::Power,
                    read: ObjectRead::CurrentOrDeparture,
                },
            },
        )
    } else {
        let mut expected = json!({"op":"place_player_counters","source":"$source","counter":"poison",
            "subjects":"target","target":target,"amount":2});
        let (event, authority, condition, recipient, amount) = if combat_poison {
            expected["target"] = json!("$context.target");
            expected["controlled_deathtouch_combat_poison_version"] = json!(1);
            (
                "damage.dealt",
                "counter.producer.controlled_deathtouch_combat_poison",
                json!({"all":[
                    {"field":"source_controller","op":"eq","value":"$source.controller"},
                    {"field":"source_types","op":"contains_any","value":["creature"]},
                    {"field":"source_keywords","op":"contains_any","value":["deathtouch"]},
                    {"field":"source_zone","op":"eq","value":"battlefield"},
                    {"field":"combat","op":"eq","value":true},
                    {"field":"target_kind","op":"eq","value":"player"}
                ]}),
                RecipientRef::ContextPlayer,
                2,
            )
        } else if sacrifice_poison {
            (
                "permanent.sacrificed",
                "counter.producer.opponent_noncreature_token_sacrifice_poison",
                json!({"all":[
                    {"field":"previous_controller","op":"ne","value":"$source.controller"},
                    {"field":"token","op":"truthy","value":true},
                    {"not":{"field":"types","op":"contains_any","value":["creature"]}}
                ]}),
                RecipientRef::ContextPlayer,
                2,
            )
        } else {
            expected["amount"] = json!(1);
            expected["target"] =
                json!({"kind":"occurrence_controller_information","schema_version":1});
            (
                "permanent.tap",
                "resolution.event_object.fixed_result",
                json!({"field":"source_attachment_target_ref","op":"eq","value":"$context.card"}),
                RecipientRef::OccurrenceController,
                1,
            )
        };
        (
            event,
            authority,
            condition,
            expected,
            Operation::PlacePlayerCounters {
                recipient,
                counter: PlayerCounterName::poison(),
                amount,
            },
        )
    };
    if ability.event != event
        || !ability.has_capability(authority)
        || ability.event_condition.as_ref().unwrap_or(&Value::Null) != &condition
        || expected.as_object() != Some(map)
    {
        return Err(invalid());
    }
    Ok(Some(operation))
}

/// The target is selected when the cycling trigger is placed, then reused by
/// the two leaves at resolution. Admit no new unrestricted cycling payloads.
pub(super) fn is_cycling_counter_modifier_pair(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    group: &_np_rules_native::game::artifacts::action_targets::TargetGroup,
) -> bool {
    use _np_rules_native::game::artifacts::action_targets::TargetCount;
    let Some(ability) = ctx.current_ability else {
        return false;
    };
    let [first, following] = ability.effects.as_slice() else {
        return false;
    };
    ability.event == "card.cycled.self"
        && ability.active_zone == "hand"
        && ability.event_condition.as_ref().is_none_or(Value::is_null)
        && ctx.current_instruction_index == Some(0)
        && !ctx.has_instruction_children()
        && group.id.0 == 0
        && matches!(
            group.count,
            TargetCount::UpTo(1)
                | TargetCount::Range {
                    minimum: 0,
                    maximum: 1
                }
        )
        && group.requirement.is_battlefield_object()
        && [
            "counter.producer.fixed_permanent_target_set_effect",
            "continuous.resolution.fixed_target_characteristic_set",
            "resolution.target_set.ordered_results",
            "trigger.event.normalized_public_action",
        ]
        .into_iter()
        .all(|cap| ability.has_capability(cap))
        && first.as_object() == Some(map)
        && *first
            == json!({"op":"place_counters_on_targets","amount":2,"cards":"$targets",
            "counter":"+1/+1","source":"$source","schema_version":2,"maximum_targets":1})
        && *following
            == json!({"op":"apply_source_characteristics_until_end_of_turn","cards":"$targets",
            "keywords":["Trample","Indestructible"],"power":0,"toughness":0,"schema_version":6,"maximum_targets":1})
}

pub(super) fn lower_qualified_attacker_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let invalid = || err("qualified attacker counters require the sole declaration cohort");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    let expected = json!({
        "op":"place_counters_on_set","source":"$source","counter":"+1/+1","amount":1,
        "declared_attack_counter_members":"$event.declared_attack_counter_members",
        "set":{"kind":"declared_attack_group","schema_version":1}
    });
    if ctx.schema_version < 6
        || ability.event != "creature.attacks"
        || ability.active_zone != "battlefield"
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || expected.as_object() != Some(map)
        || ability.effects.as_slice() != [expected]
        || !ability.has_capability("counter.producer.declared_attack_group")
        || !ability.has_capability("trigger.event.qualified_attack_batch")
    {
        return Err(invalid());
    }
    // Native admission binds the already lowered qualified trigger predicate.
    Ok(Operation::CounterQualifiedAttackers)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    fn with_slot<T>(
        event: &str,
        zone: &str,
        condition: Option<Value>,
        effects: Vec<Value>,
        caps: &[&str],
        check: impl FnOnce(&LoweringContext<'_>) -> T,
    ) -> T {
        let record = CardRecord::default();
        let program = CardProgram {
            abilities: vec![AbilityIR {
                active_zone: zone.into(),
                event: event.into(),
                effects,
                event_condition: condition,
                capability_dependencies: caps.iter().map(|cap| cap.to_string()).collect(),
                ..AbilityIR::default()
            }],
            ..CardProgram::default()
        };
        let ability = &program.abilities[0];
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(ability);
        check(&ctx.for_instruction(0))
    }

    #[test]
    fn event_player_counters_require_the_authored_occurrence_and_subject() {
        let node = json!({"op":"place_player_counters","counter":"poison","amount":1,"source":"$source",
            "subjects":"target","target":{"kind":"occurrence_controller_information","schema_version":1}});
        let condition =
            json!({"field":"source_attachment_target_ref","op":"eq","value":"$context.card"});
        let caps = [
            "counter.producer.fixed_player_effect",
            "resolution.event_object.fixed_result",
        ];
        let run = |event, cond| {
            with_slot(
                event,
                "battlefield",
                cond,
                vec![node.clone()],
                &caps,
                |ctx| lower(ctx, node.as_object().unwrap(), &[]),
            )
        };
        assert!(matches!(
            run("permanent.tap", Some(condition.clone())).unwrap(),
            Some(Operation::PlacePlayerCounters {
                recipient: RecipientRef::OccurrenceController,
                amount: 1,
                ..
            })
        ));
        assert!(run("permanent.untap", Some(condition)).is_err());
        assert!(run("permanent.tap", None).is_err());

        let death = json!({"op":"place_player_counters","source":"$source","counter":"rad",
            "subjects":"each-opponent","rad_producer_version":1,"source_death_power_rad":1,
            "amount":{"kind":"scalar_effect_amount","origin":"source_characteristic","characteristic":"power",
                "coefficient":1,"schema_version":1,"history_fact":null,"binding_id":null}});
        let caps = [
            "counter.producer.fixed_player_effect",
            "counter.producer.source_death_power_rad",
        ];
        with_slot(
            "creature.dies.self",
            "battlefield",
            None,
            vec![death.clone()],
            &caps,
            |ctx| {
                assert!(matches!(
                    lower(ctx, death.as_object().unwrap(), &[]).unwrap(),
                    Some(Operation::PlacePlayerCountersAmount {
                        recipient: RecipientRef::Opponents,
                        amount: AmountExpr::SourceStat {
                            characteristic: EffectiveStat::Power,
                            read: ObjectRead::CurrentOrDeparture
                        },
                        ..
                    })
                ));
                assert!(
                    lower(
                        ctx,
                        death.as_object().unwrap(),
                        &[TargetRequirement::Player]
                    )
                    .is_err()
                );
            },
        );
    }

    #[test]
    fn cycling_counter_bundle_reuses_one_optional_group() {
        use _np_rules_native::game::artifacts::action_targets::{
            TargetCount, TargetGroup, TargetGroupId,
        };
        let first = json!({"op":"place_counters_on_targets","amount":2,"cards":"$targets",
            "counter":"+1/+1","source":"$source","schema_version":2,"maximum_targets":1});
        let second = json!({"op":"apply_source_characteristics_until_end_of_turn","cards":"$targets",
            "keywords":["Trample","Indestructible"],"power":0,"toughness":0,"schema_version":6,"maximum_targets":1});
        let group = TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Creature,
            TargetCount::up_to(1),
        );
        let caps = [
            "counter.producer.fixed_permanent_target_set_effect",
            "continuous.resolution.fixed_target_characteristic_set",
            "resolution.target_set.ordered_results",
            "trigger.event.normalized_public_action",
        ];
        with_slot(
            "card.cycled.self",
            "hand",
            None,
            vec![first.clone(), second.clone()],
            &caps,
            |ctx| {
                assert!(is_cycling_counter_modifier_pair(
                    ctx,
                    first.as_object().unwrap(),
                    &group
                ));
                assert!(!is_cycling_counter_modifier_pair(
                    &ctx.for_instruction(1),
                    first.as_object().unwrap(),
                    &group
                ));
                let wrong = TargetGroup::new(
                    TargetGroupId(0),
                    TargetRequirement::Creature,
                    TargetCount::Fixed(1),
                );
                assert!(!is_cycling_counter_modifier_pair(
                    ctx,
                    first.as_object().unwrap(),
                    &wrong
                ));
            },
        );
    }

    #[test]
    fn qualified_attacker_counter_clause_binds_the_declared_members() {
        let node = json!({"op":"place_counters_on_set","source":"$source","counter":"+1/+1","amount":1,
            "declared_attack_counter_members":"$event.declared_attack_counter_members",
            "set":{"kind":"declared_attack_group","schema_version":1}});
        let caps = [
            "counter.producer.declared_attack_group",
            "trigger.event.qualified_attack_batch",
        ];
        with_slot(
            "creature.attacks",
            "battlefield",
            None,
            vec![node.clone()],
            &caps,
            |ctx| {
                assert_eq!(
                    lower_qualified_attacker_counters(ctx, node.as_object().unwrap(), &[]).unwrap(),
                    Operation::CounterQualifiedAttackers
                );
                let mut wrong = node.clone();
                wrong["set"]["kind"] = json!("current_battlefield");
                assert!(
                    lower_qualified_attacker_counters(ctx, wrong.as_object().unwrap(), &[])
                        .is_err()
                );
            },
        );
    }
}
