//! Source observers of the targets of a spell announcement.

use crate::ext_prelude::*;
use crate::history::{crime_object_at, event_kind_at};
use crate::subscriptions::{
    BecameTargetSubject, Cardinality, SourceRoster, StackKindFilter, Subscription, Timing,
};
use crate::{Catalog, EventError, EventId, EventKind, ObjectRef, SeatId, State, Trigger, Zone};
use np_rules_state_data::scheduler::StackKind;
use np_rules_state_data::wire::Target;

pub fn source_observes(subscription: &Subscription, controller: SeatId, caster: SeatId) -> bool {
    subscription.source == SourceRoster::Battlefield
        && subscription.cardinality == Cardinality::EachMember
        && subscription.limit.is_none()
        && subscription.intervening.is_none()
        && matches!(&subscription.timing, Timing::BecameTarget {
            subject: BecameTargetSubject::Source, stack_controller, stack_kinds,
            first_time_each_turn: false,
        } if stack_kinds.contains(&StackKindFilter::Spell) && stack_controller.matches(controller, caster))
}

pub fn spell_target_candidates(
    state: &State,
    catalog: &Catalog,
    event: EventId,
) -> Option<(SeatId, Vec<(ObjectRef, SeatId)>)> {
    if catalog.schema_version() < 6 || !crate::has_event_time(state) {
        return None;
    }
    let (caster, targets) = match event_kind_at(state, event) {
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
            if !state.scheduler.stack.last().is_some_and(|entry| {
                entry.object.kind == StackKind::Spell
                    && entry.object.controller == *seat
                    && entry.object.source == Some(*source)
                    && entry.object.program.ability.as_ref() == Some(ability)
                    && entry.object.targets == *targets
            }) {
                return None;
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
        _ => return None,
    };
    (!targets.is_empty()).then_some((caster, targets))
}

pub fn matches_receipt(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    subscription: &Subscription,
    source: ObjectRef,
) -> bool {
    if catalog.schema_version() < 6 {
        return false;
    }
    let (caster, matches_target) = match event_kind_at(state, trigger.cause) {
        Some(EventKind::TargetsAnnounced {
            actor, permanents, ..
        }) => (
            *actor,
            permanents
                .iter()
                .any(|row| row.object == source && row.controller == trigger.controller),
        ),
        Some(EventKind::SpellCast { seat, targets, .. })
            if !matches!(
                state.rules_profile().action_modes().target_announcements,
                np_rules_state_data::actions::rules::AnnouncementTiming::BeforePayment
            ) =>
        {
            // The discovery stores the controller at the observation boundary.
            // Rebuild the role from the first subsequent zone/control receipt when present.
            let actual = crime_object_at(state, trigger.cause, source);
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
