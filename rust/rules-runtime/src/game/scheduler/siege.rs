//! The intrinsic Siege trigger resolves one exact exile and may cast its reverse spell.

use super::child_cast::{self, ChildAuthority, ChildRequest};
use super::execution::{Work, finish_resolution};
use super::{
    NativeDecisionReceipt, PendingKind, SchedulerEvent, StackEntry, StackKind, choices, entry,
    invalid_state, stack,
};
use crate::game::actions;
use crate::game::artifacts::Catalog;
use crate::game::effects::siege_defeat;
use crate::game::events::{
    self, DepartureDemand, EventId, EventKind, TriggerContext, ZoneContinuation, ZoneOptions,
    ZoneProgress, ZoneProposal,
};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{Action, ChoiceSlot, ChoiceValue, Error, Offer, OfferId, Selection};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

const DECLINE: &str = "siege_decline";

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum Decision {
    Exile {
        parent: StackId,
        zone: ZoneContinuation,
    },
    Cast {
        parent: StackId,
        source: ObjectRef,
        arrival: EventId,
    },
}

pub(super) fn is_entry(catalog: &Catalog, entry: &StackEntry) -> bool {
    entry.object.kind == StackKind::TriggeredAbility
        && catalog
            .card(&entry.object.program.card)
            .is_some_and(|card| {
                siege_defeat::back_spell(card).is_some()
                    && siege_defeat::defeat_program(card).is_some_and(|ability| {
                        entry.object.program.ability.as_ref() == Some(&ability.id)
                    })
            })
}

fn options(announcement: EventId) -> ZoneOptions {
    ZoneOptions {
        cause: Some(announcement),
        ..ZoneOptions::default()
    }
}

fn exile_proposal(state: &State, source: ObjectRef) -> Result<ZoneProposal, Error> {
    let owner = state.object(source)?.owner;
    Ok(ZoneProposal::for_object(
        state,
        source,
        Zone::Exile,
        Some(owner),
    )?)
}

fn checked_parent(state: &State, catalog: &Catalog, id: StackId) -> Result<StackEntry, Error> {
    stack(state)
        .last()
        .filter(|entry| {
            entry.id == id
                && entry.targets_checked
                && is_entry(catalog, entry)
                && entry.instruction == 0
        })
        .cloned()
        .ok_or_else(|| invalid_state("Siege decision lost its resolving trigger"))
}

fn source_and_announcement(entry: &StackEntry) -> Result<(ObjectRef, EventId), Error> {
    entry
        .object
        .source
        .zip(entry.public_announcement)
        .ok_or_else(|| invalid_state("Siege trigger has no exact source and announcement"))
}

pub(super) fn resolve(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Work, Error> {
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("Siege trigger lost its exact source"))?;
    if !state
        .object(source)
        .is_ok_and(|battle| battle.zone == Zone::Battlefield && !battle.phased_out)
    {
        return finish_resolution(catalog, state, entry, true);
    }
    let (_, announcement) = source_and_announcement(entry)?;
    if !entry.object.targets.is_empty()
        || entry.instruction != 0
        || checked_trigger(
            state,
            catalog,
            announcement,
            entry.id,
            entry.object.controller,
        ) != Some(source)
    {
        return Err(invalid_state(
            "Siege defeat trigger changed its bound removal",
        ));
    }
    let proposal = exile_proposal(state, source)?;
    let progress =
        events::prepare_zone_with_options(state, catalog, vec![proposal], options(announcement))?;
    let mut checked = entry.clone();
    checked.targets_checked = true;
    *state
        .scheduler
        .stack
        .last_mut()
        .ok_or_else(|| invalid_state("Siege trigger disappeared"))? = checked.clone();
    complete_exile(state, catalog, &checked, progress)
}

fn complete_exile(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    progress: ZoneProgress,
) -> Result<Work, Error> {
    let (source, _) = source_and_announcement(entry)?;
    let draft = match progress {
        ZoneProgress::Complete(draft) => draft,
        ZoneProgress::Awaiting(zone) => {
            return Ok(Work::Issue(
                zone.choice().actor,
                PendingKind::SiegeDefeat(Box::new(Decision::Exile {
                    parent: entry.id,
                    zone,
                })),
            ));
        }
    };
    let arrivals = events::commit_zone_change_with_demands(
        state,
        catalog,
        draft,
        BTreeMap::from([(source, DepartureDemand::default())]),
    )?;
    let Some(arrival) = arrivals
        .iter()
        .find(|row| row.previous == source && row.destination == Zone::Exile)
    else {
        return finish_resolution(catalog, state, entry, true);
    };
    if arrival.departure.physical.is_none() {
        return finish_resolution(catalog, state, entry, true);
    }
    let child = request(arrival.object, arrival.event);
    let actor = entry.object.controller;
    if child_cast::declare(state, catalog, entry, child)?.is_none() {
        return finish_resolution(catalog, state, entry, true);
    }
    Ok(Work::Issue(
        actor,
        PendingKind::SiegeDefeat(Box::new(Decision::Cast {
            parent: entry.id,
            source: arrival.object,
            arrival: arrival.event,
        })),
    ))
}

fn request(source: ObjectRef, arrival: EventId) -> ChildRequest {
    ChildRequest {
        source,
        origin: Zone::Exile,
        limit: u32::MAX,
        authority: ChildAuthority::SiegeDefeat { arrival },
    }
}

pub(super) fn offers(
    state: &State,
    catalog: &Catalog,
    decision: &Decision,
    actor: SeatId,
) -> Result<Vec<Offer>, Error> {
    match decision {
        Decision::Exile { parent, zone } => {
            let entry = checked_parent(state, catalog, *parent)?;
            let (source, announcement) = source_and_announcement(&entry)?;
            if zone.choice().actor != actor
                || zone.options() != &options(announcement)
                || zone.proposals() != [exile_proposal(state, source)?].as_slice()
            {
                return Err(invalid_state(
                    "Siege exile decision changed its actor or source",
                ));
            }
            events::validate_zone_continuation(state, catalog, zone)?;
            Ok(vec![Offer {
                id: OfferId(0),
                action: Action::Choose,
                choices: vec![entry::zone_choice_slot(zone.choice())?],
            }])
        }
        Decision::Cast {
            parent,
            source,
            arrival,
        } => {
            let entry = checked_parent(state, catalog, *parent)?;
            let mut child =
                child_cast::declare(state, catalog, &entry, request(*source, *arrival))?
                    .filter(|child| child.actor == actor)
                    .ok_or_else(|| invalid_state("Siege no longer offers its exact reverse spell"))?
                    .offer;
            child.id = OfferId(1);
            Ok(vec![
                Offer {
                    id: OfferId(0),
                    action: Action::Choose,
                    choices: vec![ChoiceSlot {
                        id: DECLINE.into(),
                        min: 1,
                        max: 1,
                        options: vec![ChoiceValue::Option {
                            id: "decline".into(),
                        }],
                    }],
                },
                child,
            ])
        }
    }
}

pub(super) fn payment_quote(
    state: &State,
    catalog: &Catalog,
    decision: &Decision,
    actor: SeatId,
    prefix: &Selection,
) -> Result<actions::PaymentQuote, Error> {
    offers(state, catalog, decision, actor)?;
    let Decision::Cast {
        parent,
        source,
        arrival,
    } = *decision
    else {
        return Err(invalid_state("Siege exile has no cast price"));
    };
    let entry = checked_parent(state, catalog, parent)?;
    child_cast::quote_declared(state, catalog, &entry, request(source, arrival), prefix)
}

pub(super) fn respond(
    state: &mut State,
    catalog: &Catalog,
    decision: Decision,
    offer: &Offer,
    selection: &Selection,
    grant: &NativeDecisionReceipt,
) -> Result<Work, Error> {
    offers(state, catalog, &decision, grant.actor())?;
    match decision {
        Decision::Exile { parent, zone } => {
            let entry = checked_parent(state, catalog, parent)?;
            let selected = entry::decode_zone_choice(zone.choice(), selection)?;
            let progress = events::resume_zone_change(state, catalog, zone, selected)?;
            complete_exile(state, catalog, &entry, progress)
        }
        Decision::Cast {
            parent,
            source,
            arrival,
        } => {
            let entry = checked_parent(state, catalog, parent)?;
            match &offer.action {
                Action::Choose if choices::exact_option_id(selection, DECLINE)? == "decline" => {}
                Action::Cast { source: chosen, .. } if *chosen == source => {
                    child_cast::cast_declared(
                        state,
                        catalog,
                        &entry,
                        request(source, arrival),
                        selection,
                        grant,
                    )?;
                    if !child_cast::accepted(state, &entry, grant) {
                        return Err(invalid_state(
                            "Siege reverse spell lost its accepted decision",
                        ));
                    }
                }
                _ => return Err(invalid_state("Siege choice changed its authority")),
            }
            finish_resolution(catalog, state, &entry, true)
        }
    }
}

fn checked_trigger(
    state: &State,
    catalog: &Catalog,
    announcement: EventId,
    parent: StackId,
    actor: SeatId,
) -> Option<ObjectRef> {
    let row = events::event_at(state, announcement)?;
    let EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack,
        controller,
        disclosure: Some(info),
    }) = &row.kind
    else {
        return None;
    };
    let cause = row.cause?;
    let card = catalog.card(&info.program.card)?;
    siege_defeat::back_spell(card)?;
    if *stack != parent
        || *controller != actor
        || info.program.ability.as_ref() != Some(&siege_defeat::defeat_program(card)?.id)
    {
        return None;
    }
    let mut triggers = events::events_after(state, cause)
        .iter()
        .take_while(|row| row.id < announcement)
        .filter_map(|row| match &row.kind {
            EventKind::TriggerDiscovered { occurrence }
                if row.cause == Some(cause)
                    && occurrence.source == Some(info.source)
                    && occurrence.controller == actor
                    && occurrence.card == info.program.card
                    && info.program.ability.as_ref() == Some(&occurrence.ability)
                    && occurrence.context
                        == (TriggerContext::CounterRemoved {
                            event: cause,
                            subject: info.source,
                        }) =>
            {
                Some(occurrence)
            }
            _ => None,
        });
    let occurrence = triggers.next()?;
    (triggers.next().is_none()
        && events::validate_trigger_receipt(state, catalog, occurrence).is_ok())
    .then_some(info.source)
}

/// The announcement supplies the caster even after control changes. The departure receipt
/// and its cause bind that caster's permission to the single object actually exiled.
pub(crate) fn valid_cast_parent(
    state: &State,
    catalog: &Catalog,
    announcement: EventId,
    parent: StackId,
    actor: SeatId,
    source: ObjectRef,
    arrival: EventId,
) -> bool {
    let Some(battle) = checked_trigger(state, catalog, announcement, parent, actor) else {
        return false;
    };
    arrival > announcement
        && events::event_at(state, arrival).is_some_and(|row| {
            row.cause == Some(announcement) && matches!(&row.kind,
                EventKind::ZoneChanged { origin: Zone::Battlefield, destination: Zone::Exile, to: Some(to), .. }
                    if *to == source)
        })
        && events::departure(state, battle).is_some_and(|departure| {
            departure.event == arrival && departure.arrival == source
                && departure.destination == Zone::Exile && departure.before.object == battle
                && departure.before.origin == Zone::Battlefield && departure.before.physical.is_some()
        })
}
