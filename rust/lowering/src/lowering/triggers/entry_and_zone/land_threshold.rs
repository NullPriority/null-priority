//! A land arrival condition compares the other lands to the entering incarnation.

use _np_rules_native::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
use _np_rules_native::game::artifacts::{
    AbilityKind, CardType, ControllerRelation, ObjectPredicate,
};
use _np_rules_native::game::events::{
    InterveningCondition, SourceRoster, SubjectRelation, Timing, ZoneTiming,
};
use _np_rules_native::game::state::Zone;
use serde_json::Value;

use super::super::common::{
    build_subscription, condition_opt, conjuncts, controller_clause, is_atom, non_null_opt,
};
use super::super::intervening::{
    QUERY_CONDITION_KEYS, fixed_public_condition, parse_battlefield_count_intervening,
};
use super::super::{
    COVERAGE_BATCH, COVERAGE_INTERVENING, COVERAGE_MULTI_EVENT, COVERAGE_PUBLIC_STATE_INTERVENING,
};
use crate::lowering::{context::LoweringResult, input::AbilityIR};

pub(super) fn lower(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if schema_version < 6
        || ability.event != "permanent.enter"
        || ability.active_zone != "battlefield"
        || non_null_opt(&ability.trigger_limit).is_some()
        || !ability.has_coverage(COVERAGE_INTERVENING)
        || !ability.has_coverage(COVERAGE_PUBLIC_STATE_INTERVENING)
        || ability.has_coverage(COVERAGE_BATCH)
        || ability.has_coverage(COVERAGE_MULTI_EVENT)
    {
        return Ok(None);
    }

    // The producer's exclude_source in this exact nested arrival clause identifies the entrant.
    let Some(Value::Object(condition)) = condition_opt(ability) else {
        return Ok(None);
    };
    let Some([entrant, guard]) = condition
        .get("all")
        .and_then(Value::as_array)
        .map(Vec::as_slice)
    else {
        return Ok(None);
    };
    if condition.len() != 1 {
        return Ok(None);
    }
    let clauses = conjuncts(Some(entrant));
    let [controller, subtype_clause] = clauses.as_slice() else {
        return Ok(None);
    };
    if **controller != controller_clause() {
        return Ok(None);
    }
    let Some([subtype]) = is_atom(subtype_clause, "subtypes", "contains_any")
        .and_then(Value::as_array)
        .map(Vec::as_slice)
    else {
        return Ok(None);
    };
    let Some(subtype) = subtype.as_str() else {
        return Ok(None);
    };
    let Some(raw) = fixed_public_condition(guard, QUERY_CONDITION_KEYS) else {
        return Ok(None);
    };
    if !raw["counter_name"].is_null() {
        return Ok(None);
    }
    let Some(InterveningCondition::BattlefieldCountAtLeast { quantity, minimum }) =
        parse_battlefield_count_intervening(schema_version, raw)?
    else {
        return Ok(None);
    };

    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all: vec![CardType::Land],
        subtypes_all: vec![subtype.into()],
        ..ObjectPredicate::default()
    };
    if quantity
        != (QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                exclude_source: true,
                ..predicate.clone()
            },
            reduction: QueryReduction::Count,
        })
        || minimum == 0
    {
        return Ok(None);
    }

    build_subscription(
        SourceRoster::Battlefield,
        Timing::Zone {
            transition: ZoneTiming::Enter,
            subject: SubjectRelation::Any,
            predicate,
            token: None,
            mana_value_at_most: None,
            equipped: None,
        },
        false,
        None,
        Some(InterveningCondition::OtherEnteredLandSubtypeCount {
            subtype: subtype.into(),
            minimum,
        }),
    )
    .map(Some)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn other_land_threshold_requires_the_entrants_exact_subtype() {
        let mut ability = AbilityIR {
            event: "permanent.enter".into(),
            active_zone: "battlefield".into(),
            coverage: vec![
                COVERAGE_INTERVENING.into(),
                COVERAGE_PUBLIC_STATE_INTERVENING.into(),
            ],
            event_condition: Some(json!({"all":[
                {"all":[controller_clause(), {"field":"subtypes","op":"contains_any","value":["forest"]}]},
                {"field":"fixed_public_state_condition","op":"truthy","value":true,"condition":{
                    "kind":"query_count_at_least","amount":5,"counter_name":null,"predicate":null,
                    "quantity":{"schema_version":1,"scope":"controller_zone","counter_name":null,
                        "exclude_source":true,"exclude_attached_object":false,
                        "query":{"zones":["battlefield"],"types_all":["land"],"subtypes_all":["forest"]}},
                    "schema_version":2
                }}
            ]})),
            ..AbilityIR::default()
        };
        assert!(matches!(lower(6, &ability).unwrap(),
            Some(AbilityKind::Triggered { event: _np_rules_native::game::artifacts::TriggerEvent::Subscription(
                _np_rules_native::game::events::Subscription {
                    intervening: Some(InterveningCondition::OtherEnteredLandSubtypeCount { subtype, minimum: 5 }), ..
                }
            ) }) if subtype == "forest"));
        assert!(lower(5, &ability).unwrap().is_none());
        ability.event_condition.as_mut().unwrap()["all"][1]["condition"]["quantity"]["query"]["subtypes_all"] =
            json!(["mountain"]);
        assert!(lower(6, &ability).unwrap().is_none());
    }
}
