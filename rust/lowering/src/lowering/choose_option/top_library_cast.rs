//! Source-bound resolving top-library look and reveal shapes.

use crate::lowering::{
    context::{LoweringContext, LoweringResult, err},
    input::AbilityIR,
};
use _np_rules_native::game::artifacts::{Operation, TargetRequirement, instruction::TopLibraryCast};
use serde_json::{Value, json};

pub(crate) fn plan(ability: &AbilityIR) -> Option<TopLibraryCast> {
    let [effect] = ability.effects.as_slice() else { return None };
    if ability.target_schema.is_some()
        || !ability.modes.is_empty() || ability.requires_arbiter
        || ability.trigger_limit.is_some() || ability.destination.is_some()
    {
        return None;
    }
    let controller = json!({"field":"controller","op":"eq","value":"$source.controller"});
    let caps = |required: &[&str]| required.iter().all(|capability| ability.has_capability(capability));
    match (ability.event.as_str(), ability.active_zone.as_str()) {
        ("spell.cast", "stack")
            if *effect == json!({"op":"choose_objects","player":"$controller",
                "cast_snapshot":"$context.ripple_cast_snapshot","ripple":{"count":4,"schema_version":1}})
                && ability.cost_schema.is_none() && ability.handlers.is_empty()
                && ability.event_condition.as_ref() == Some(&json!({"all":[controller,
                    {"field":"card","op":"eq","value":"$source.ref"}]}))
                && caps(&["keyword.ripple.fixed_count","trigger.effect.fixed_event",
                    "trigger.event.normalized_spell_cast","trigger.placement.apnap"])
            => Some(TopLibraryCast::RevealFourSharedName),
        ("spell.cast", "battlefield")
            if *effect == json!({"op":"choose_objects","player":"$controller",
                "cast_snapshot":"$context.hand_cast_reveal_snapshot","revealed_library_cast_by_mana_value":1})
                && ability.cost_schema.is_none() && ability.handlers.is_empty()
                && ability.event_condition.as_ref() == Some(&json!({"all":[controller,
                    {"field":"from","op":"eq","value":"hand"}]}))
                && caps(&["library.reveal.cast_one_at_committed_mana_value","trigger.effect.fixed_event",
                    "trigger.event.normalized_spell_cast","trigger.placement.apnap"])
            => Some(TopLibraryCast::RevealAtHandCastManaValue),
        ("activate", "battlefield")
            if *effect == json!({"op":"exile_until_nonland_then_cast","player":"$controller","schema_version":1})
                && ability.event_condition.is_none() && ability.cost_schema.is_some()
                && caps(&["library.exile_until_nonland.cast_without_mana"])
                && (ability.has_capability("activation.selected_tap.fixed")
                    || ability.has_capability("activation.selected_zone_change.fixed"))
            => Some(TopLibraryCast::ExileOwnUntilNonland),
        ("spell.cast", "battlefield")
            if *effect == json!({"op":"exile_until_nonland_then_cast","player":"$controller","schema_version":1})
                && ability.cost_schema.is_none() && ability.handlers.is_empty()
                && ability.event_condition.as_ref() == Some(&json!({"all":[controller,
                    {"field":"caster_spell_number","op":"eq","value":2}]}))
                && caps(&["library.exile_until_nonland.cast_without_mana","trigger.effect.fixed_event",
                    "trigger.event.normalized_spell_cast","trigger.placement.apnap"])
            => Some(TopLibraryCast::ExileOwnUntilNonland),
        ("spell.cast", "battlefield")
            if *effect == json!({"op":"exile_fixed_library_tops_and_cast","player":"$controller",
                "schema_version":1,"scope":"cast_event_library","supplier":"$context.player","decline":null})
                && ability.cost_schema.is_none() && ability.handlers.is_empty()
                && ability.event_condition.as_ref() == Some(&json!({"all":[
                    {"field":"controller","op":"ne","value":"$source.controller"},
                    {"field":"caster_spell_number","op":"eq","value":1}]}))
                && caps(&["zone.exile.fixed_top_resolving_cast","trigger.effect.fixed_event",
                    "trigger.event.normalized_spell_cast","trigger.placement.apnap"])
            => Some(TopLibraryCast::ExileFirstOpposingCasterTop),
        ("creature.attacks", "battlefield")
            if *effect == json!({"op":"exile_fixed_library_tops_and_cast","player":"$controller",
                "schema_version":1,"scope":"each_library","supplier":null,"decline":null})
                && ability.cost_schema.is_none() && ability.handlers.is_empty()
                && ability.event_condition.as_ref() == Some(&json!({"field":"card","op":"eq","value":"$source.ref"}))
                && caps(&["zone.exile.fixed_top_resolving_cast","trigger.effect.fixed_event",
                    "trigger.event.normalized_self_attack","trigger.placement.apnap"])
            => Some(TopLibraryCast::ExileEachTop),
        ("permanent.enter.self", "battlefield")
            if *effect == json!({"op":"exile_fixed_library_tops_and_cast","player":"$controller",
                "schema_version":1,"scope":"each_library_nonland_resolving_casts"})
                && ability.cost_schema.is_none() && ability.event_condition.is_none() && ability.handlers.is_empty()
                && caps(&["library.exile.each_nonland_resolving_casts","zone.exile.fixed_top_resolving_cast",
                    "trigger.event.normalized_zone_change","trigger.placement.apnap"])
            => Some(TopLibraryCast::ExileEachUntilNonland),
        ("step.begin", "battlefield")
            if *effect == json!({"op":"exile_fixed_library_tops_and_cast","player":"$controller",
                "schema_version":1,"scope":"each_library_nonland_opponent_election"})
                && ability.cost_schema.is_none() && ability.handlers.is_empty()
                && ability.event_condition.as_ref() == Some(&json!({"all":[
                    {"field":"player","op":"eq","value":"$source.controller"},
                    {"field":"step","op":"eq","value":"upkeep"}]}))
                && caps(&["library.exile.each_nonland_opponent_election","zone.exile.fixed_top_resolving_cast",
                    "trigger.effect.fixed_event","trigger.placement.apnap"])
            => Some(TopLibraryCast::ExileEachUntilNonlandWithElection),
        ("activate", "battlefield")
            if *effect == json!({"op":"choose_objects","player":"$controller",
                "revealed_library_cast_by_mana_value":3})
                && ability.event_condition.is_none()
                && ability.cost_schema.as_ref().is_some_and(|cost|
                    cost["energy_payment"] == 6 && cost["tap_source"] == true)
                && caps(&["activation.energy.fixed_payment","library.look.energy_activation_cast_one"])
            => Some(TopLibraryCast::LookSixAfterEnergy),
        _ => None,
    }
}

pub(crate) fn lower(ctx: &LoweringContext<'_>, effect: &Value, targets: &[TargetRequirement])
    -> LoweringResult<Option<Operation>>
{
    let Some(ability) = ctx.current_ability else { return Ok(None) };
    let Some(plan) = plan(ability) else { return Ok(None) };
    if ctx.schema_version != 6 || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0) || !targets.is_empty()
        || ability.effects.as_slice() != std::slice::from_ref(effect)
    {
        return Err(err("Resolving library cast requires its exact nonmodal source"));
    }
    Ok(Some(Operation::CastFromTopLibrary { plan }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_library_exile_requires_exact_entry_and_scan_scope() {
        let effect = json!({"op":"exile_fixed_library_tops_and_cast","player":"$controller",
            "schema_version":1,"scope":"each_library_nonland_resolving_casts"});
        let exact = AbilityIR {
            event: "permanent.enter.self".into(), active_zone: "battlefield".into(),
            effects: vec![effect], capability_dependencies: [
                "library.exile.each_nonland_resolving_casts", "zone.exile.fixed_top_resolving_cast",
                "trigger.event.normalized_zone_change", "trigger.placement.apnap",
            ].map(str::to_owned).to_vec(),
            ..Default::default()
        };
        assert_eq!(plan(&exact), Some(TopLibraryCast::ExileEachUntilNonland));
        let mut wrong = exact.clone();
        wrong.effects[0]["scope"] = json!("each_library");
        assert_eq!(plan(&wrong), None);
        let mut wrong = exact;
        wrong.event = "permanent.enter".into();
        assert_eq!(plan(&wrong), None);
    }

    #[test]
    fn shared_name_library_window_requires_fixed_count_and_exact_self_cast_binding() {
        let node = json!({"op":"choose_objects","player":"$controller",
            "cast_snapshot":"$context.ripple_cast_snapshot","ripple":{"count":4,"schema_version":1}});
        let exact = AbilityIR {
            event: "spell.cast".into(), active_zone: "stack".into(), effects: vec![node],
            event_condition: Some(json!({"all":[
                {"field":"controller","op":"eq","value":"$source.controller"},
                {"field":"card","op":"eq","value":"$source.ref"},
            ]})),
            capability_dependencies: ["keyword.ripple.fixed_count", "trigger.effect.fixed_event",
                "trigger.event.normalized_spell_cast", "trigger.placement.apnap"].map(str::to_owned).to_vec(),
            ..Default::default()
        };
        assert_eq!(plan(&exact), Some(TopLibraryCast::RevealFourSharedName));
        let mut wrong_count = exact.clone();
        wrong_count.effects[0]["ripple"]["count"] = json!(5);
        assert_eq!(plan(&wrong_count), None);
        let mut wrong_source = exact;
        wrong_source.event_condition.as_mut().unwrap()["all"][1]["value"] = json!("$event.spell");
        assert_eq!(plan(&wrong_source), None);
    }
}
