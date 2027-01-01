//! A single resolving body observes both its source's entry and its own declared attack.

use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::{ObjectPredicate, TriggerEvent};
use _np_rules_native::game::events::{
    AttackSubject, Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
};
use _np_rules_native::game::state::Zone;
use serde_json::json;

pub(super) fn lower(schema_version: u16, ability: &AbilityIR) -> Option<TriggerEvent> {
    let source = super::super::common::source_object_clause();
    if schema_version < 6
        || ability.event != "permanent.enter"
        || ability.active_zone != "battlefield"
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
        || !ability.handlers.is_empty()
        || !ability.modes.is_empty()
        || !ability.has_coverage(super::super::COVERAGE_MULTI_EVENT)
        || ability.has_coverage(super::super::COVERAGE_BATCH)
        || ability.has_coverage(super::super::COVERAGE_INTERVENING)
        || ![
            "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action",
            "trigger.event.normalized_zone_change",
            "trigger.subscription.fixed_multi_event",
        ]
        .iter()
        .all(|cap| ability.has_capability(cap))
        || ability.event_condition.as_ref()
            != Some(&json!({"event_subscriptions":[
                {"event":"permanent.enter","condition":source},
                {"event":"creature.attacks","condition":source}
            ]}))
    {
        return None;
    }
    let sub = |timing| Subscription {
        source: SourceRoster::Battlefield,
        timing,
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: None,
    };
    let event = TriggerEvent::Subscriptions(vec![
        sub(Timing::Zone {
            transition: ZoneTiming::Enter,
            subject: SubjectRelation::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
            token: None,
            mana_value_at_most: None,
            equipped: None,
        }),
        sub(Timing::Attack {
            subject: AttackSubject::Source,
        }),
    ]);
    event.is_closed().then_some(event)
}
