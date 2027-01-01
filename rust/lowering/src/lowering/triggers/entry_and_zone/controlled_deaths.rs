//! Exact lookback filters for other-controlled deaths.

use super::super::common::{
    all_exact, battlefield_predicate, build_subscription, condition_opt, conjuncts, non_null_opt,
};
use super::super::{COVERAGE_BATCH, COVERAGE_INTERVENING, COVERAGE_MULTI_EVENT};
use crate::lowering::{context::LoweringResult, input::AbilityIR};
use _np_rules_native::game::artifacts::{
    AbilityKind, CardType, ControllerRelation, ObjectPredicate,
};
use _np_rules_native::game::events::{SourceRoster, SubjectRelation, Timing, ZoneTiming};
use serde_json::json;

pub(super) fn lower(v: u16, ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if v < 6
        || ability.event != "permanent.graveyard"
        || ability.active_zone != "battlefield"
        || non_null_opt(&ability.trigger_limit).is_some()
        || non_null_opt(&ability.cost_schema).is_some()
        || ability.destination.is_some()
        || !ability.modes.is_empty()
        || !ability.handlers.is_empty()
        || ability.has_coverage(COVERAGE_BATCH)
        || ability.has_coverage(COVERAGE_INTERVENING)
        || ability.has_coverage(COVERAGE_MULTI_EVENT)
        || !ability.has_capability("trigger.effect.fixed_event")
    {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    let controller = |field| json!({"field":field,"op":"eq","value":"$source.controller"});
    let identity =
        |op| json!({"field":"card_object_identity","op":op,"value":"$source.logical_object_id"});
    let creature = json!({"field":"types","op":"contains_any","value":["creature"]});
    let physical = json!({"field":"token","op":"eq","value":false});
    let multicolored = json!({"field":"colors","op":"count_gte","value":2});

    let controlled = ObjectPredicate {
        controller: ControllerRelation::ContextController,
        types_all: vec![CardType::Creature],
        ..battlefield_predicate()
    };
    let clauses = conjuncts(Some(condition));
    let (subject, predicate, token) = if all_exact(
        &clauses,
        &[
            controller("previous_controller"),
            creature.clone(),
            physical.clone(),
            identity("ne"),
        ],
    ) {
        (SubjectRelation::Other, controlled, Some(false))
    } else if all_exact(
        &clauses,
        &[
            controller("previous_controller"),
            creature.clone(),
            multicolored,
            identity("ne"),
        ],
    ) {
        (
            SubjectRelation::Other,
            ObjectPredicate {
                minimum_color_count: Some(2),
                ..controlled
            },
            None,
        )
    } else {
        return Ok(None);
    };
    build_subscription(
        SourceRoster::Battlefield,
        Timing::Zone {
            transition: ZoneTiming::PutIntoGraveyard,
            subject,
            predicate,
            token,
            mana_value_at_most: None,
            equipped: None,
        },
        false,
        None,
        None,
    )
    .map(Some)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn other_controlled_deaths_separate_nontoken_and_multicolor_filters() {
        for (qualifier, expected_token, expected_colors) in [
            (
                json!({"field":"token","op":"eq","value":false}),
                Some(false),
                None,
            ),
            (
                json!({"field":"colors","op":"count_gte","value":2}),
                None,
                Some(2),
            ),
        ] {
            let mut ability = AbilityIR {
                event: "permanent.graveyard".into(),
                active_zone: "battlefield".into(),
                capability_dependencies: vec!["trigger.effect.fixed_event".into()],
                event_condition: Some(json!({"all":[
                    {"field":"types","op":"contains_any","value":["creature"]},
                    {"field":"previous_controller","op":"eq","value":"$source.controller"},
                    qualifier,
                    {"field":"card_object_identity","op":"ne","value":"$source.logical_object_id"}
                ]})),
                ..Default::default()
            };
            let Some(AbilityKind::Triggered { event }) = lower(6, &ability).unwrap() else {
                panic!("expected a lookback subscription");
            };
            assert!(event.is_observed_death_owner_hand());
            assert!(matches!(&event.subscriptions()[0].timing, Timing::Zone {
                subject: SubjectRelation::Other, token, predicate, ..
            } if *token == expected_token && predicate.minimum_color_count == expected_colors));
            ability.event_condition.as_mut().unwrap()["all"][1]["field"] = json!("owner");
            assert!(lower(6, &ability).unwrap().is_none());
        }
    }
}
