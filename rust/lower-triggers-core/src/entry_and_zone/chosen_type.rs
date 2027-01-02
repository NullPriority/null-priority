//! Lower exact per-member subscriptions bound to an as-entered designation.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use np_lowering_input::context::{LoweringError, LoweringResult};
use np_lowering_input::input::AbilityIR;
use np_card_program::artifacts::trigger::TriggerEvent;
use np_card_program::event_spec::{
    AttackSubject, Cardinality, ChosenTypeEntryRecipient, SourceRoster, Subscription, Timing,
};
use serde_json::{Value, json};

fn exact_atoms(condition: &Value, expected: &[Value]) -> bool {
    condition.as_object().is_some_and(|map| map.len() == 1
        && map.get("all").and_then(Value::as_array).is_some_and(|items|
            items.len() == expected.len() && expected.iter().all(|atom| items.contains(atom))))
}

fn entry(condition: &Value) -> Option<ChosenTypeEntryRecipient> {
    use ChosenTypeEntryRecipient::*;
    let mut atoms = vec![
        json!({"field":"source_annotation.chosen_creature_type","op":"in","value":"$context.subtypes"}),
        json!({"field":"controller","op":"eq","value":"$source.controller"}),
    ];
    if exact_atoms(condition, &atoms) { return Some(Permanent); }
    atoms.push(json!({"field":"types","op":"contains_any","value":["creature"]}));
    if exact_atoms(condition, &atoms) { return Some(Creature); }
    atoms.push(json!({"field":"card","op":"ne","value":"$source.ref"}));
    exact_atoms(condition, &atoms).then_some(AnotherCreature)
}

pub(super) fn lower(
    ability: &AbilityIR, source: SourceRoster, condition: &Value,
) -> LoweringResult<Option<TriggerEvent>> {
    if source != SourceRoster::Battlefield || ability.target_schema.is_some()
        || ability.trigger_limit.as_ref().is_some_and(|limit| !limit.is_null())
        || ability.has_coverage("one_or_more_event_batch")
        || !ability.has_capability("trigger.event.normalized_zone_change")
        || !ability.has_capability("trigger.placement.apnap")
        || !ability.modes.is_empty()
    {
        return Ok(None);
    }
    let subscription = |timing| Subscription {
        source, timing, cardinality: Cardinality::EachMember, limit: None, intervening: None,
    };
    if let Some(recipient) = entry(condition) {
        let value = subscription(Timing::ChosenTypeEntry { recipient });
        value.validate().map_err(|error| LoweringError::native(error.to_string()))?;
        return Ok(Some(TriggerEvent::Subscription(value)));
    }
    let Some([on_entry, on_attack]) = condition.get("event_subscriptions")
        .and_then(Value::as_array).map(Vec::as_slice)
    else { return Ok(None); };
    if condition.as_object().is_none_or(|map| map.len() != 1)
        || on_entry.as_object().is_none_or(|map| map.len() != 2)
        || on_attack.as_object().is_none_or(|map| map.len() != 2)
        || on_entry["event"] != "permanent.enter" || on_attack["event"] != "creature.attacks"
        || entry(&on_entry["condition"]) != Some(ChosenTypeEntryRecipient::Creature)
        || !ability.has_capability("trigger.event.qualified_attack_singular")
        || !ability.has_capability("trigger.subscription.fixed_multi_event")
        || !exact_atoms(&on_attack["condition"], &[
            json!({"field":"source_annotation.chosen_creature_type","op":"in","value":"$context.attacker_characteristics_subtypes"}),
            json!({"field":"attacker_characteristics_types","op":"contains_any","value":["creature"]}),
            json!({"field":"controller","op":"eq","value":"$source.controller"}),
            json!({"field":"attacker_characteristics_version","op":"eq","value":1}),
        ])
    {
        return Ok(None);
    }
    let event = TriggerEvent::Subscriptions(vec![
        subscription(Timing::ChosenTypeEntry { recipient: ChosenTypeEntryRecipient::Creature }),
        subscription(Timing::Attack { subject: AttackSubject::ControlledChosenType }),
    ]);
    if !event.is_closed() { return Ok(None); }
    Ok(Some(event))
}
