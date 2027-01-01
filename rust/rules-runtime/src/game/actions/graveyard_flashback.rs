//! The cast authority granted by a resolving flashback effect. A grant names an
//! exact graveyard incarnation and an actual resolving ability, and lasts this turn.

use crate::game::artifacts::instruction::CastPermissionGrant;
use crate::game::artifacts::{CardType, Catalog, Operation};
use crate::game::events::{self, EventId, EventKind};
use crate::game::scheduler::{SchedulerEvent, StackEntry};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::Error;

pub(in crate::game) fn publish(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: Option<ObjectRef>,
) -> Result<bool, Error> {
    let actor = entry.object.controller;
    let ability = entry
        .object
        .program
        .ability
        .as_deref()
        .ok_or_else(|| super::reject("Flashback grant lacks its resolving ability"))?;
    let placement = events::journal(state)
        .iter()
        .rev()
        .find(|row| matching_placement(state, row, entry.id, actor, ability))
        .ok_or_else(|| super::reject("Flashback grant lacks its actual stack placement"))?
        .id;

    let mut cards = Vec::new();
    let candidates = match target {
        Some(object) => vec![object],
        None => state
            .objects_in(actor, Zone::Graveyard)
            .iter()
            .filter_map(|&id| state.card(id).map(|card| card.reference()))
            .collect(),
    };
    for object in candidates {
        let Ok(card) = state.object(object) else {
            continue;
        };
        if card.zone != Zone::Graveyard
            || card.owner != actor
            || card.face_down
            || !card.kind.is_card()
        {
            continue;
        }
        let Some(facts) = crate::game::layers::current_characteristics(state, catalog, object)?
        else {
            continue;
        };
        if facts.has_type(CardType::Instant) || facts.has_type(CardType::Sorcery) {
            cards.push(object);
        }
    }
    if cards.is_empty() {
        return Ok(false);
    }
    events::emit_caused(
        state,
        placement,
        EventKind::GraveyardFlashbackGranted {
            actor,
            source: entry.id,
            ability: ability.to_owned(),
            cards,
        },
    )?;
    Ok(true)
}

fn matching_placement(
    state: &State,
    event: &events::Event,
    source: StackId,
    actor: SeatId,
    ability: &str,
) -> bool {
    let EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack,
        controller,
        disclosure,
    }) = &event.kind
    else {
        return false;
    };
    if *stack != source || *controller != actor {
        return false;
    }
    disclosure.as_ref().map_or_else(
        || {
            event
                .cause
                .and_then(|cause| events::event_at(state, cause))
                .is_some_and(|row| {
                    matches!(&row.kind, EventKind::TriggerDiscovered { occurrence }
                if occurrence.ability == ability && occurrence.controller == actor)
                })
        },
        |public| public.program.ability.as_deref() == Some(ability),
    )
}

fn cleanup_cut(state: &State, turn: u64, before: Option<EventId>) -> Option<EventId> {
    events::journal(state).iter().rev().find(|row| before.is_none_or(|cut| row.id < cut)
        && matches!(row.kind, EventKind::GraveyardFlashbackExpired { turn: actual } if actual == turn))
        .map(|row| row.id)
}

pub(in crate::game) fn expire(state: &mut State) -> Result<(), Error> {
    let turn = state.turn_sequence();
    let cut = cleanup_cut(state, turn, None);
    if events::journal(state).iter().rev().any(|row| {
        matches!(row.kind, EventKind::GraveyardFlashbackGranted { .. })
            && cut.is_none_or(|cut| cut < row.id)
            && events::event_time(state, row.id).is_some_and(|stamp| stamp.turn_sequence == turn)
    }) {
        events::emit(state, EventKind::GraveyardFlashbackExpired { turn })?;
    }
    Ok(())
}

pub(super) fn has_grant(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    object: ObjectRef,
    before: Option<EventId>,
) -> bool {
    let turn = if let Some(boundary) = before {
        let Some(time) = events::event_time(state, boundary) else {
            return false;
        };
        time.turn_sequence
    } else {
        state.turn_sequence()
    };
    let cleanup = cleanup_cut(state, turn, before);
    turn > 0 && events::journal(state).iter().rev().any(|row| {
        let EventKind::GraveyardFlashbackGranted { actor: owner, source, ability, cards } = &row.kind else {
            return false;
        };
        let Some(placement) = row.cause.and_then(|cause| events::event_at(state, cause)) else {
            return false;
        };
        *owner == actor && before.is_none_or(|cut| row.id < cut) && placement.id < row.id
            && cleanup.is_none_or(|cut| cut < row.id)
            && events::event_time(state, row.id).is_some_and(|stamp| stamp.turn_sequence == turn)
            && matching_placement(state, placement, *source, actor, ability)
            && cards.contains(&object)
            && catalog.ability(ability).is_some_and(|program| matches!(program.instructions.as_slice(), [
                Operation::GrantCastPermission { grant: CastPermissionGrant::GrantOwnGraveyardFlashback { target } }
            ] if target.is_none() || cards.len() == 1))
    })
}

pub(in crate::game) fn validate_history(
    state: &State,
    catalog: &Catalog,
) -> Result<(), events::EventError> {
    use std::collections::BTreeSet;
    let mut sources = BTreeSet::new();
    for row in events::journal(state) {
        match &row.kind {
            EventKind::GraveyardFlashbackGranted {
                actor,
                source,
                ability,
                cards,
            } => {
                state.player(*actor)?;
                let invalid = || {
                    events::EventError::Invalid(
                        "graveyard flashback journal lost its source or objects",
                    )
                };
                let placement = row
                    .cause
                    .and_then(|cause| events::event_at(state, cause))
                    .ok_or_else(invalid)?;
                let mut unique = BTreeSet::new();
                if cards.is_empty() || !sources.insert(*source)
                    || !cards.iter().all(|&card| unique.insert(card) && state.recognized_incarnation(card))
                    || placement.id >= row.id || !matching_placement(state, placement, *source, *actor, ability)
                    || !catalog.ability(ability).is_some_and(|program| {
                        matches!(program.instructions.as_slice(), [
                            Operation::GrantCastPermission { grant: CastPermissionGrant::GrantOwnGraveyardFlashback { target } }
                        ] if target.is_none() || cards.len() == 1)
                    })
                {
                    return Err(invalid());
                }
            }
            EventKind::GraveyardFlashbackExpired { turn } => {
                if !events::event_time(state, row.id).is_some_and(|stamp| {
                    stamp.turn_sequence == *turn
                        && stamp.step == crate::game::scheduler::Step::Cleanup
                }) {
                    return Err(events::EventError::Invalid(
                        "graveyard flashback expiration is outside cleanup",
                    ));
                }
            }
            _ => {}
        }
    }
    Ok(())
}
