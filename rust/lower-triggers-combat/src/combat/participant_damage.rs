//! Per-creature damage on an actual attack or block declaration.

use np_lowering_input::context::{LoweringError, LoweringResult, exact_keys, exact_u32};
use np_lowering_input::input::AbilityIR;
use np_card_program::artifacts::{CardType, ObjectPredicate, TriggerEvent};
use np_card_program::event_spec::{
    AttackSubject, BlockSubject, Cardinality, SourceRoster, Subscription, Timing,
};
use np_game_types::object::Zone;
use serde_json::{Map, Value, json};

pub fn combat_participant_damage_amount(map: &Map<String, Value>) -> LoweringResult<u32> {
    if !exact_keys(map, &["amount", "op", "source", "target"])
        || map["op"].as_str() != Some("damage")
        || map["source"].as_str() != Some("$source")
        || map["target"].as_str() != Some("$event.permanent_object")
    {
        return Err(LoweringError::native(
            "combat participant damage requires the exact event object",
        ));
    }
    let amount = exact_u32(&map["amount"], "combat participant damage amount")?;
    if amount == 0 {
        return Err(LoweringError::native(
            "combat participant damage amount must be positive",
        ));
    }
    Ok(amount)
}

pub fn lower_combat_participant_trigger(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<TriggerEvent>> {
    let expected = json!({"event_subscriptions": [
        {"event": "creature.attacks", "condition": null},
        {"event": "creature.blocks", "condition": null},
    ]});
    let single = ability.event_condition.as_ref().is_none_or(Value::is_null)
        && !ability.has_coverage(np_lower_triggers_core::COVERAGE_MULTI_EVENT);
    let paired = ability.event_condition.as_ref() == Some(&expected)
        && ability.has_coverage(np_lower_triggers_core::COVERAGE_MULTI_EVENT)
        && ability.has_capability("trigger.subscription.fixed_multi_event");
    if schema_version < 6
        || ability.event != "creature.attacks"
        || ability.active_zone != "battlefield"
        || !(single || paired)
        || !ability.handlers.is_empty()
        || !ability.modes.is_empty()
        || ability.cost_schema.is_some()
        || ability.target_schema.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
        || ability.has_coverage(np_lower_triggers_core::COVERAGE_BATCH)
        || ability.has_coverage(np_lower_triggers_core::COVERAGE_INTERVENING)
        || ![
            "damage.amount.positive",
            "damage.effect.fixed_referenced_recipient",
            "damage.result.multitype_permanent",
            "damage.source.stack_current_or_lki",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        ]
        .iter()
        .all(|cap| ability.has_capability(cap))
    {
        return Ok(None);
    }
    let [effect] = ability.effects.as_slice() else {
        return Ok(None);
    };
    let Some(effect) = effect.as_object() else {
        return Ok(None);
    };
    combat_participant_damage_amount(effect)?;
    let member = |timing| Subscription {
        source: SourceRoster::Battlefield,
        timing,
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: None,
    };
    let attack = member(Timing::Attack {
        subject: AttackSubject::QualifiedBatch {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            controller_only: false,
        },
    });
    let event = if paired {
        TriggerEvent::Subscriptions(vec![attack, member(Timing::Block { subject: BlockSubject::Any })])
    } else {
        TriggerEvent::Subscription(attack)
    };
    if !event.is_closed() {
        return Err(LoweringError::native(
            "combat participant subscriptions are not closed",
        ));
    }
    Ok(Some(event))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn single_combat_participant_damage_rejects_qualified_or_batched_attack_sources() {
        let mut ability = AbilityIR {
            event: "creature.attacks".into(), active_zone: "battlefield".into(),
            effects: vec![json!({"op":"damage","source":"$source","target":"$event.permanent_object","amount":1})],
            capability_dependencies: [
                "damage.amount.positive", "damage.effect.fixed_referenced_recipient",
                "damage.result.multitype_permanent", "damage.source.stack_current_or_lki",
                "trigger.effect.fixed_event", "trigger.event.normalized_public_action", "trigger.placement.apnap",
            ].map(str::to_owned).to_vec(),
            ..AbilityIR::default()
        };
        assert!(matches!(lower_combat_participant_trigger(6, &ability).unwrap(),
            Some(TriggerEvent::Subscription(sub)) if sub.cardinality == Cardinality::EachMember));
        ability.event_condition = Some(json!({"field":"controller","op":"eq","value":"$source.controller"}));
        assert!(lower_combat_participant_trigger(6, &ability).unwrap().is_none());
        ability.event_condition = None;
        ability.coverage = vec![np_lower_triggers_core::COVERAGE_BATCH.into()];
        assert!(lower_combat_participant_trigger(6, &ability).unwrap().is_none());
    }

    #[test]
    fn combat_participant_damage_requires_exact_attack_and_block_receivers() {
        let mut ability = AbilityIR {
            event: "creature.attacks".into(),
            active_zone: "battlefield".into(),
            event_condition: Some(json!({"event_subscriptions": [
                {"event": "creature.attacks", "condition": null},
                {"event": "creature.blocks", "condition": null},
            ]})),
            effects: vec![json!({"op": "damage", "source": "$source",
                "target": "$event.permanent_object", "amount": 2})],
            coverage: vec![np_lower_triggers_core::COVERAGE_MULTI_EVENT.into()],
            capability_dependencies: [
                "damage.amount.positive",
                "damage.effect.fixed_referenced_recipient",
                "damage.result.multitype_permanent",
                "damage.source.stack_current_or_lki",
                "trigger.effect.fixed_event",
                "trigger.event.normalized_public_action",
                "trigger.placement.apnap",
                "trigger.subscription.fixed_multi_event",
            ]
            .into_iter()
            .map(str::to_owned)
            .collect(),
            ..AbilityIR::default()
        };
        let event = lower_combat_participant_trigger(6, &ability)
            .unwrap()
            .unwrap();
        assert!(matches!(event.subscriptions(), [attack, block]
            if matches!(attack.timing, Timing::Attack { .. })
            && matches!(block.timing, Timing::Block { subject: BlockSubject::Any })));
        let mut wrong = ability.clone();
        wrong.effects[0]["target"] = json!("$source");
        assert!(lower_combat_participant_trigger(6, &wrong).is_err());
        ability.event_condition.as_mut().unwrap()["event_subscriptions"][1]["event"] =
            json!("creature.becomes_blocked");
        assert!(
            lower_combat_participant_trigger(6, &ability)
                .unwrap()
                .is_none()
        );
    }
}
