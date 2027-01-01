//! Strict committed token-creation trigger shapes.

use _np_rules_native::game::artifacts::trigger::PlayerRelation;
use _np_rules_native::game::artifacts::{AbilityKind, TriggerEvent};
use _np_rules_native::game::events::{
    Cardinality, SourceRoster, SubjectRelation, Subscription, Timing,
};
use serde_json::json;

use super::super::common::{
    all_exact, battlefield_predicate, build_subscription, condition_opt, conjuncts, non_null_opt,
};
use crate::lowering::{context::LoweringResult, input::AbilityIR};

pub(in crate::lowering::triggers) fn lower(
    v: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if v < 6
        || ability.active_zone != "battlefield"
        || !ability.has_capability("trigger.event.token_creation")
        || non_null_opt(&ability.trigger_limit).is_some()
        || non_null_opt(&ability.cost_schema).is_some()
        || ability.destination.is_some()
        || !ability.modes.is_empty()
        || !ability.handlers.is_empty()
        || ability.effects.is_empty()
    {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    let owner = json!({"field":"owner","op":"eq","value":"$source.controller"});
    if ability.event == "token.created" && condition == &owner {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::TokensCreated {
                creatures_only: false,
                first_this_turn: false,
            },
            false,
            None,
            None,
        )
        .map(Some);
    }
    if ability.event == "token.created"
        && ability.has_capability("trigger.subscription.fixed_multi_event")
        && condition
            == &json!({"event_subscriptions":[
                {"event":"token.created","condition":owner},
                {"event":"permanent.sacrificed","condition":{"all":[
                    {"field":"previous_controller","op":"eq","value":"$source.controller"},
                    {"field":"token","op":"truthy","value":true}
                ]}}
            ]})
    {
        let sub = |timing| Subscription {
            source: SourceRoster::Battlefield,
            timing,
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        let event = TriggerEvent::Subscriptions(vec![
            sub(Timing::TokensCreated {
                creatures_only: false,
                first_this_turn: false,
            }),
            sub(Timing::Sacrificed {
                subject: SubjectRelation::Any,
                predicate: battlefield_predicate(),
                previous_controller: PlayerRelation::Controller,
                token: Some(true),
                during_own_turn: false,
            }),
        ]);
        return Ok(event
            .is_closed()
            .then_some(AbilityKind::Triggered { event }));
    }
    if ability.event != "tokens.created" {
        return Ok(None);
    }
    let creator = json!({"field":"creator","op":"eq","value":"$source.controller"});
    let clauses = conjuncts(Some(condition));
    let creatures_only = all_exact(
        &clauses,
        &[
            creator.clone(),
            json!({"field":"creature_quantity","op":"gte","value":1}),
        ],
    );
    let first_this_turn = all_exact(
        &clauses,
        &[
            creator,
            json!({"field":"quantity","op":"gte","value":1}),
            json!({"field":"first_creation_this_turn","op":"eq","value":true}),
        ],
    );
    if !creatures_only && !first_this_turn {
        return Ok(None);
    }
    build_subscription(
        SourceRoster::Battlefield,
        Timing::TokensCreated {
            creatures_only,
            first_this_turn,
        },
        true,
        None,
        None,
    )
    .map(Some)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn token_creation_lowering_keeps_a_source_relative_batch_and_refuses_extra_membership() {
        let mut ability = AbilityIR {
            event: "tokens.created".into(),
            active_zone: "battlefield".into(),
            event_condition: Some(json!({"all":[
                {"field":"creator","op":"eq","value":"$source.controller"},
                {"field":"creature_quantity","op":"gte","value":1}
            ]})),
            effects: vec![json!({"op":"draw","count":1,"player":"$controller","private":true})],
            capability_dependencies: vec!["trigger.event.token_creation".into()],
            ..Default::default()
        };
        assert!(matches!(
            lower(6, &ability).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::TokensCreated {
                        creatures_only: true,
                        first_this_turn: false
                    },
                    cardinality: Cardinality::OneOrMore,
                    ..
                })
            })
        ));
        assert!(lower(5, &ability).unwrap().is_none());
        ability.event_condition.as_mut().unwrap()["all"][1]["value"] = json!(2);
        assert!(lower(6, &ability).unwrap().is_none());
    }
}
