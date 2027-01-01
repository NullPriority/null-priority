//! Exact controlled tapped permanent and tapped land arrival subscriptions.
use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult};
use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::{
    AbilityKind, CardType, ControllerRelation, ObjectPredicate, TriggerEvent,
};
use _np_rules_native::game::events::{
    Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
};
use _np_rules_native::game::state::Zone;
use serde_json::{Value, json};

pub(super) fn lower(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "permanent.enter"
        || !ability.has_capability("trigger.event.tapped_entry_untap")
    {
        return Ok(None);
    }
    let invalid = || {
        LoweringError::native(
            "tapped entrant trigger must bind one of the exact controller arrival shapes",
        )
    };
    let mut clauses = vec![
        json!({"field":"controller","op":"eq","value":"$source.controller"}),
        json!({"field":"entered_tapped","op":"eq","value":true}),
    ];
    let land_only = ability.has_capability("trigger.entry.tapped_land_tap_state_modes");
    let untap = json!({"op":"untap","card":"$event.entry_object"});
    let valid_body = if land_only {
        clauses.push(json!({"field":"types","op":"contains_any","value":["land"]}));
        let schema = ability.target_schema.as_ref().ok_or_else(invalid)?;
        let modes = schema["modes"].as_object().ok_or_else(invalid)?;
        schema["mode_count"].as_u64() == Some(1)
            && schema["min_modes"].as_u64() == Some(1)
            && schema["max_modes"].as_u64() == Some(1)
            && ability.effects.is_empty()
            && modes.len() == 2
            && modes
                .get("mode_1")
                .and_then(|first| first["effects"].as_array())
                .is_some_and(|effects| effects == &[untap.clone()])
            && modes
                .get("mode_2")
                .and_then(|second| second["effects"].as_array())
                .is_some_and(|effects| effects == &[json!({"op":"tap","card":"$target.0"})])
            && modes
                .get("mode_2")
                .and_then(|second| second["groups"].as_array())
                .is_some_and(|groups| {
                    matches!(groups.as_slice(), [target] if *target == json!({
                        "categories":["permanent"],"controller_relation":"opponent","count":1,
                        "id":"mode_2_target_1","types_none":["land"],"zones":["battlefield"]
                    }))
                })
    } else {
        ability.target_schema.is_none() && ability.effects == [untap]
    };
    let terms = ability
        .event_condition
        .as_ref()
        .and_then(|value| value["all"].as_array())
        .ok_or_else(invalid)?;
    if ctx.schema_version != 6
        || ability.active_zone != "battlefield"
        || !ability.handlers.is_empty()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
        || (!land_only && !ability.modes.is_empty())
        || !valid_body
        || terms.len() != clauses.len()
        || !clauses.iter().all(|clause| terms.contains(clause))
        || ![
            "resolution.event_object.fixed_entry_permanent_result",
            "trigger.event.normalized_zone_change",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
            "permanent.untap.effect",
        ]
        .iter()
        .all(|cap| ability.has_capability(cap))
    {
        return Err(invalid());
    }
    let event = TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        cardinality: Cardinality::EachMember,
        timing: Timing::Zone {
            transition: ZoneTiming::Enter,
            subject: SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                tapped: Some(true),
                types_all: if land_only {
                    vec![CardType::Land]
                } else {
                    vec![]
                },
                ..Default::default()
            },
            token: None,
            mana_value_at_most: None,
            equipped: None,
        },
        limit: None,
        intervening: None,
    });
    Ok(Some(AbilityKind::Triggered { event }))
}
