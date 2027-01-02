//! Subtype-based attacks recognized from the actual battlefield departure.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use super::arrivals::{condition_opt, flatten_all};
use np_lowering_input::context::{LoweringError, LoweringResult};
use np_lowering_input::input::AbilityIR;
use np_card_program::artifacts::{AbilityKind, TriggerEvent};
use np_card_program::event_spec::{Cardinality, SourceRoster, Subscription, Timing};
use serde_json::json;

pub(super) fn lower(schema_version: u16, ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if schema_version != 6 || ability.event != "permanent.graveyard" || ability.active_zone != "battlefield"
        || ability.target_schema.is_some() || !ability.modes.is_empty()
        || ability.trigger_limit.as_ref().is_some_and(|limit| !limit.is_null())
        || ability.has_coverage("one_or_more_event_batch")
        || !ability.has_capability("trigger.event.normalized_zone_change")
        || !ability.has_capability("trigger.placement.apnap")
    {
        return Ok(None);
    }
    let Some(atoms) = condition_opt(ability).and_then(flatten_all) else { return Ok(None); };
    if atoms.len() != 4 || ![
        json!({"field":"permanent_state_version","op":"eq","value":1}),
        json!({"field":"permanent_state_attacking","op":"eq","value":true}),
        json!({"field":"owner","op":"eq","value":"$source.controller"}),
    ].iter().all(|expected| atoms.contains(&expected)) {
        return Ok(None);
    }
    let Some(values) = atoms.iter().find_map(|atom| {
        let value = atom.get("value")?;
        (atom.as_object().is_some_and(|object| object.len() == 3)
            && atom["field"] == "subtypes" && atom["op"] == "contains_any")
            .then(|| value.as_array()).flatten()
    }) else { return Ok(None); };
    let Some(mut subtypes) = values.iter().map(|value|
        value.as_str().map(str::to_ascii_lowercase)).collect::<Option<Vec<_>>>()
    else { return Ok(None); };
    subtypes.sort();
    let subscription = Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::OwnedAttackingSubtypeDeath { subtypes },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: None,
    };
    subscription.validate().map_err(|error| LoweringError::native(error.to_string()))?;
    Ok(Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }))
}
