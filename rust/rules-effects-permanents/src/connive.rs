//! Connive runtime helpers (CR 701.47).
//!
//! Reuses `events::prepare_draw_one` / `events::commit_draw_one`,
//! `events::prepare_zone_with_options` / `events::commit_zone_change`, and
//! `events::prepare_resolved_counters` / `events::commit_counters_with_catalog`.

#![allow(dead_code)]

#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::{cause, effect_error, invalid_state};
use crate::host::{CounterDirection, EffectsPermanentsHost, ResolvedCounterLeg};
use np_card_program::artifacts::{CardType, CounterKind};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::{
    EventId, LibraryActionKind, TriggerContext, ZoneOptions, ZoneProposal,
};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::Error;

fn event_at(state: &State, id: EventId) -> Option<&np_rules_state_data::events::Event> {
    let journal = &state.events.journal;
    let idx = journal.binary_search_by_key(&id, |event| event.id).ok()?;
    journal.get(idx)
}

pub fn equipped_subject(
    state: &State,
    entry: &StackEntry,
) -> Result<(ObjectRef, u32), Error> {
    let TriggerContext::Damage { event } = entry.trigger_context else {
        return Err(invalid_state("Equipped connive requires a damage occurrence"));
    };
    if !entry
        .trigger_occurrence
        .is_some_and(|occurrence| occurrence.cause == event)
    {
        return Err(invalid_state(
            "Equipped connive lost the committed damage receipt",
        ));
    }
    let Some(np_rules_state_data::events::EventKind::Damage {
        source,
        target: np_rules_state_data::events::DamageTarget::Player(_),
        combat: true,
        dealt,
        equipment,
        ..
    }) = event_at(state, event).map(|row| &row.kind)
    else {
        return Err(invalid_state(
            "Equipped connive requires committed player combat damage",
        ));
    };
    let wearer = source
        .object
        .ok_or_else(|| invalid_state("Equipped damage lacks its wearer"))?;
    if *dealt == 0
        || !equipment.iter().any(|observer| {
            Some(observer.equipment) == entry.object.source
                && observer.wearer == wearer
                && observer.controller == entry.object.controller
        })
    {
        return Err(invalid_state(
            "Equipped connive lost the original attachment observer",
        ));
    }
    Ok((wearer, *dealt))
}

/// Publish once after all draw, discard, and counter legs of one connive.
pub fn publish(
    host: &dyn EffectsPermanentsHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    subject: ObjectRef,
    actor: SeatId,
) -> Result<(), Error> {
    let creature = host
        .current_characteristics(state, catalog, subject)?
        .is_some_and(|facts| facts.has_type(CardType::Creature));
    host.publish_library_result(
        state,
        catalog,
        actor,
        actor,
        LibraryActionKind::Connive { subject, creature },
        cause(entry),
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(())
}

/// Result of resolving one connive N instruction (CR 701.47a–b).
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct ConniveResult {
    /// Cards actually drawn (may be fewer than `N` if library emptied or draw was replaced).
    pub(crate) drawn: Vec<ObjectRef>,
    /// Cards actually discarded to the graveyard.
    pub(crate) discarded: Vec<ObjectRef>,
    /// Number of discarded cards that were nonland cards.
    pub(crate) nonland_discarded: u32,
    /// Number of `+1/+1` counters placed on the conniving permanent.
    pub(crate) counters_placed: u32,
}

fn is_land_card(state: &State, catalog: &Catalog, object: ObjectRef) -> bool {
    state
        .object(object)
        .ok()
        .and_then(|card| catalog.card(&card.definition))
        .is_some_and(|def| def.has_type(CardType::Land))
}

fn draw_one_card(
    host: &dyn EffectsPermanentsHost,
    state: &mut State,
    catalog: &Catalog,
    _entry: &StackEntry,
    controller: SeatId,
) -> Result<Option<ObjectRef>, Error> {
    let before = state.objects_in(controller, Zone::Hand).len();
    if !host.draw_and_publish(state, catalog, controller)? {
        return Ok(None);
    }
    let after = state.objects_in(controller, Zone::Hand);
    Ok((after.len() > before)
        .then(|| after.last().copied())
        .flatten()
        .and_then(|id| state.card(id).map(|c| c.reference())))
}

fn discard_one_card(
    host: &dyn EffectsPermanentsHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    controller: SeatId,
    card: ObjectRef,
) -> Result<bool, Error> {
    let mut proposal = crate::compat::zone_proposal_for_object(state, card, Zone::Graveyard, None)
        .map_err(|error| effect_error(entry, error))?;
    proposal.discard_actor = Some(controller);
    if proposal.origin != Zone::Hand || proposal.owner != controller {
        return Err(invalid_state(
            "connive discard must originate in the conniving controller's hand",
        ));
    }
    let op_cause = cause(entry);
    let arrivals = host
        .commit_zone_change_proposals(
            state,
            catalog,
            vec![proposal],
            ZoneOptions {
                cause: op_cause,
                ..ZoneOptions::default()
            },
        )
        .map_err(|error| effect_error(entry, error))?;
    if !arrivals.is_empty() {
        host.publish_effect_discard(state, catalog, controller, controller, &arrivals, cause(entry))
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(!arrivals.is_empty())
}

fn place_connive_counters(
    host: &dyn EffectsPermanentsHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    permanent: ObjectRef,
    _controller: SeatId,
    amount: u32,
) -> Result<u32, Error> {
    if amount == 0 {
        return Ok(0);
    }
    let still_live = state
        .object(permanent)
        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out);
    if !still_live {
        return Ok(0);
    }
    let receipts = host
        .commit_resolved_counters(
            state,
            catalog,
            vec![ResolvedCounterLeg {
                object: permanent,
                counter: CounterKind::PlusOnePlusOne,
                direction: CounterDirection::Place,
                amount,
                cause: cause(entry),
            }],
        )
        .map_err(|error| effect_error(entry, error))?;
    Ok(receipts
        .iter()
        .map(|receipt| receipt.update.after.saturating_sub(receipt.update.before))
        .sum())
}

/// Execute connive `count` (CR 701.47a–b).
pub fn execute_connive<F>(
    host: &dyn EffectsPermanentsHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    permanent: ObjectRef,
    controller: SeatId,
    count: u32,
    mut choose_discard: F,
) -> Result<ConniveResult, Error>
where
    F: FnMut(&State, SeatId, usize) -> Option<ObjectRef>,
{
    let mut result = ConniveResult::default();
    if count == 0 {
        return Ok(result);
    }
    for _ in 0..count {
        if let Some(drawn) = draw_one_card(host, state, catalog, entry, controller)? {
            result.drawn.push(drawn);
        }
    }
    for discard_index in 0..(count as usize) {
        let Some(chosen) = choose_discard(state, controller, discard_index) else {
            break;
        };
        let was_nonland = !is_land_card(state, catalog, chosen);
        if discard_one_card(host, state, catalog, entry, controller, chosen)? {
            result.discarded.push(chosen);
            if was_nonland {
                result.nonland_discarded = result.nonland_discarded.saturating_add(1);
            }
        }
    }
    result.counters_placed = place_connive_counters(
        host,
        state,
        catalog,
        entry,
        permanent,
        controller,
        result.nonland_discarded,
    )?;
    Ok(result)
}

/// Convenience wrapper for single connive (CR 701.47a).
pub fn execute_connive_one<F>(
    host: &dyn EffectsPermanentsHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    permanent: ObjectRef,
    controller: SeatId,
    mut choose_discard: F,
) -> Result<ConniveResult, Error>
where
    F: FnMut(&State, SeatId) -> Option<ObjectRef>,
{
    execute_connive(host, state, catalog, entry, permanent, controller, 1, |s, c, _| {
        choose_discard(s, c)
    })
}
