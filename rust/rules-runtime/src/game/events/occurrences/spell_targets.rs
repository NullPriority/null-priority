//! Source observers of the targets of a spell announcement.

use super::{
    EventError, EventId, EventKind, TriggerContext, event_kind, publish_timing_subscribers,
};
use crate::game::artifacts::Catalog;
use crate::game::events::{
    BecameTargetSubject, Cardinality, SourceRoster, StackKindFilter, Subscription, Timing, Trigger,
};
use crate::game::scheduler::{self, StackKind};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::Target;

fn source_observes(subscription: &Subscription, controller: SeatId, caster: SeatId) -> bool {
    subscription.source == SourceRoster::Battlefield
        && subscription.cardinality == Cardinality::EachMember
        && subscription.limit.is_none()
        && subscription.intervening.is_none()
        && matches!(&subscription.timing, Timing::BecameTarget {
            subject: BecameTargetSubject::Source, stack_controller, stack_kinds,
            first_time_each_turn: false,
        } if stack_kinds.contains(&StackKindFilter::Spell) && stack_controller.matches(controller, caster))
}

pub(super) fn publish(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
) -> Result<(), EventError> {
    if catalog.schema_version() < 6 || !super::super::has_event_time(state) {
        return Ok(());
    }
    let (caster, targets) = match event_kind(state, event) {
        Some(EventKind::TargetsAnnounced {
            actor, permanents, ..
        }) => (
            *actor,
            permanents
                .iter()
                .map(|row| (row.object, row.controller))
                .collect::<Vec<_>>(),
        ),
        Some(EventKind::SpellCast {
            seat,
            source,
            ability,
            targets,
            ..
        }) => {
            if !scheduler::stack(state).last().is_some_and(|entry| {
                entry.object.kind == StackKind::Spell
                    && entry.object.controller == *seat
                    && entry.object.source == Some(*source)
                    && entry.object.program.ability.as_ref() == Some(ability)
                    && entry.object.targets == *targets
            }) {
                return Ok(());
            }
            let mut seen = std::collections::BTreeSet::new();
            let members = targets
                .iter()
                .filter_map(|target| match *target {
                    Target::Object { object } if seen.insert(object) => state
                        .object(object)
                        .ok()
                        .filter(|card| card.zone == Zone::Battlefield && !card.phased_out)
                        .map(|card| (object, card.controller)),
                    _ => None,
                })
                .collect();
            (*seat, members)
        }
        _ => return Ok(()),
    };
    if targets.is_empty() {
        return Ok(());
    }
    publish_timing_subscribers(
        state,
        catalog,
        event,
        &[Zone::Battlefield],
        |sub, observer| {
            Ok((targets.contains(&(observer.source, observer.controller))
                && source_observes(sub, observer.controller, caster))
            .then_some(TriggerContext::None))
        },
    )
}

pub(super) fn matches_receipt(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    subscription: &Subscription,
    source: ObjectRef,
) -> bool {
    if catalog.schema_version() < 6 {
        return false;
    }
    let (caster, matches_target) = match event_kind(state, trigger.cause) {
        Some(EventKind::TargetsAnnounced {
            actor, permanents, ..
        }) => (
            *actor,
            permanents
                .iter()
                .any(|row| row.object == source && row.controller == trigger.controller),
        ),
        Some(EventKind::SpellCast { seat, targets, .. })
            if !state
                .rules_profile()
                .action_modes()
                .announces_targets_before_payment() =>
        {
            // The discovery stores the controller at the observation boundary.
            // Rebuild the role from the first subsequent zone/control receipt when present.
            let actual = super::super::history::crime_object_at(state, trigger.cause, source);
            (
                *seat,
                targets.contains(&Target::Object { object: source })
                    && actual.is_none_or(|role| role == (Zone::Battlefield, trigger.controller)),
            )
        }
        _ => return false,
    };
    matches_target && source_observes(subscription, trigger.controller, caster)
}
