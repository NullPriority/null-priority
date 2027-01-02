//! Opening-hand exile and redraw is a separate reply within the current mulligan decision.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::{SchedulerEvent, Step, invalid_state, opening};
use crate::game::artifacts::{AbilityKind, CardLayout, Catalog};
use crate::game::events::{self, Event, EventId, EventKind, OpeningDrawReason, ZoneProposal};
use crate::host::{DepartureDemand, SchedulerFlowsHost, ZoneProgress};
use np_card_program::permission_spec::action_permission_rules::ActionPermissionRule;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, Selection, Target};
use std::collections::{BTreeMap, BTreeSet};

pub const SLOT: &str = "opening_hand_exile_redraw";

fn authorizes(state: &State, catalog: &Catalog, source: ObjectRef) -> bool {
    state
        .card(source.id)
        .and_then(|card| catalog.card(&card.definition))
        .is_some_and(|definition| {
            definition.layout == CardLayout::Single
                && definition.abilities.iter().any(|ability| {
                    matches!(
                        ability.kind,
                        AbilityKind::ActionPermissionRule {
                            rule: ActionPermissionRule::OpeningHandExileRedraw
                        }
                    )
                })
        })
}

pub fn offer_slot(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<Option<ChoiceSlot>, Error> {
    if catalog.schema_version() < 6
        || !events::has_event_time(state)
        || state.scheduler.turn.step != Step::Opening
        || state.scheduler.opening.remaining.first() != Some(&actor)
        || opening::mulligan_penalty(state, actor)? >= state.config().opening_hand_size
    {
        return Ok(None);
    }
    let options: Vec<_> = state
        .objects_in(actor, Zone::Hand)
        .iter()
        .filter_map(|id| state.card(*id))
        .filter(|card| {
            card.owner == actor
                && !card.face_down
                && card.physical.is_some()
                && authorizes(state, catalog, card.reference())
        })
        .map(|card| ChoiceValue::Target {
            target: Target::Object {
                object: card.reference(),
            },
        })
        .collect();
    Ok((!options.is_empty()).then_some(ChoiceSlot {
        id: SLOT.into(),
        min: 1,
        max: 1,
        options,
    }))
}

pub fn commit(
    host: &dyn SchedulerFlowsHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    selection: &Selection,
) -> Result<(), Error> {
    let chosen = host.objects_for(selection, SLOT)?;
    let [source] = chosen.as_slice() else {
        return Err(invalid_state("redraw requires its single hand source"));
    };
    let source = *source;
    if !offer_slot(state, catalog, actor)?.is_some_and(|slot| {
        slot.options.contains(&ChoiceValue::Target {
            target: Target::Object { object: source },
        })
    }) {
        return Err(invalid_state(
            "opening redraw source is no longer authorized",
        ));
    }
    let hand = state
        .objects_in(actor, Zone::Hand)
        .iter()
        .map(|id| {
            let card = state
                .card(*id)
                .ok_or_else(|| invalid_state("opening redraw lost a hand card"))?;
            Ok(ZoneProposal::for_object(
                state,
                card.reference(),
                Zone::Exile,
                None,
            )?)
        })
        .collect::<Result<Vec<_>, Error>>()?;
    let demands = hand
        .iter()
        .map(|proposal| (proposal.object, DepartureDemand::default()))
        .collect::<BTreeMap<_, _>>();
    let draw_count = hand.len().min(state.objects_in(actor, Zone::Library).len());
    let ZoneProgress::Complete(draft) = host.prepare_zone_change(state, catalog, hand.clone())?
    else {
        return Err(invalid_state(
            "opening redraw movement requires a pending replacement",
        ));
    };
    let arrivals = host.commit_zone_change_with_demands(state, catalog, draft, demands)?;
    if arrivals.len() != hand.len()
        || arrivals.iter().zip(&hand).any(|(arrival, proposal)| {
            arrival.previous != proposal.object || arrival.destination != Zone::Exile
        })
    {
        return Err(invalid_state(
            "opening redraw changed its complete hand exile",
        ));
    }
    let actual_source = arrivals
        .iter()
        .find(|arrival| arrival.previous == source)
        .ok_or_else(|| invalid_state("opening redraw omitted its source"))?
        .object;
    let round = state.scheduler.opening.number;
    let event = host.emit_event(
        state,
        EventKind::Scheduler(SchedulerEvent::OpeningHandExileRedraw {
            seat: actor,
            round,
            source: actual_source,
            members: arrivals.iter().map(|arrival| arrival.event).collect(),
            draw_count,
        }),
    )?;
    host.draw_opening(
        catalog,
        state,
        actor,
        draw_count,
        OpeningDrawReason::HandExileRedraw(event),
    )
}

fn valid_member(
    state: &State,
    action: &Event,
    owner: SeatId,
    movement: EventId,
) -> Option<ObjectRef> {
    let row = events::event_at(state, movement)?;
    let EventKind::ZoneChanged {
        from: None,
        origin: Zone::Hand,
        to: Some(exile),
        destination: Zone::Exile,
        ..
    } = row.kind
    else {
        return None;
    };
    let hand = ObjectRef {
        incarnation: exile.incarnation.checked_sub(1)?,
        ..exile
    };
    let receipt = events::departure(state, hand)?;
    (movement < action.id
        && events::event_time(state, movement) == events::event_time(state, action.id)
        && receipt.event == movement
        && receipt.arrival == exile
        && receipt.before.owner == owner
        && receipt.before.origin == Zone::Hand
        && receipt.destination == Zone::Exile)
        .then_some(exile)
}

pub fn validate_history(state: &State, catalog: &Catalog) -> Result<(), Error> {
    let invalid = || invalid_state("opening redraw differs from its committed hand and draws");
    let mut used = BTreeSet::new();
    for action in events::journal(state) {
        let EventKind::Scheduler(SchedulerEvent::OpeningHandExileRedraw {
            seat,
            source,
            members,
            draw_count,
            ..
        }) = &action.kind
        else {
            continue;
        };
        if catalog.schema_version() < 6
            || members.is_empty()
            || *draw_count > members.len()
            || !events::event_time(state, action.id)
                .is_some_and(|time| time.step == Step::Opening && time.turn_sequence == 0)
            || members.windows(2).any(|pair| pair[0] >= pair[1])
        {
            return Err(invalid());
        }
        let time = events::event_time(state, action.id).ok_or_else(invalid)?;
        let same_reply_exiles = events::journal(state)
            .iter()
            .filter(|row| row.id < action.id && events::event_time(state, row.id) == Some(time))
            .filter_map(|row| valid_member(state, action, *seat, row.id).map(|_| row.id));
        if !same_reply_exiles.eq(members.iter().copied()) {
            return Err(invalid());
        }
        let mut found_source = false;
        for &movement in members {
            let arrival = valid_member(state, action, *seat, movement).ok_or_else(invalid)?;
            if !used.insert(movement) {
                return Err(invalid());
            }
            found_source |= arrival == *source && authorizes(state, catalog, arrival);
        }
        if !found_source
            || events::events_after(state, action.id)
                .iter()
                .filter(|event| {
                    event.cause == Some(action.id)
                        && matches!(
                            event.kind,
                            EventKind::ZoneChanged {
                                origin: Zone::Library,
                                destination: Zone::Hand,
                                ..
                            }
                        )
                })
                .count()
                != *draw_count
        {
            return Err(invalid());
        }
    }
    Ok(())
}
